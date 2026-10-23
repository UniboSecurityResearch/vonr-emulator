"""SIP messages of pcap files (pure Python): link layers Ethernet, Linux cooked v1 and v2 (tcpdump -i any) and raw
IP, IPv4 with the reassembly of the fragments, UDP, TCP with the reassembly of the streams (in sequence order,
retransmitted segments once) and the framing of SIP over TCP by Content-Length (RFC 3261 clause 18.3).

    for t, src, dst, proto, data in sip_messages(["a.pcap", "b.pcap"]): ...   (in time order)
"""
import re
import socket
import struct

LINKTYPES = {1: "eth", 113: "sll", 276: "sll2", 101: "raw", 12: "raw", 228: "raw"}


def packets(path):
    """(time, link type, frame) of a pcap file (microsecond or nanosecond, either byte order)."""
    with open(path, "rb") as f:
        head = f.read(24)
        if len(head) < 24:
            return
        magic = head[:4]
        if magic in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1"):
            end = "<"
        elif magic in (b"\xa1\xb2\xc3\xd4", b"\xa1\xb2\x3c\x4d"):
            end = ">"
        else:
            raise ValueError(f"{path}: not a pcap file")
        nano = magic in (b"\x4d\x3c\xb2\xa1", b"\xa1\xb2\x3c\x4d")
        linktype = struct.unpack(end + "I", head[20:24])[0]
        while True:
            rec = f.read(16)
            if len(rec) < 16:
                return
            sec, frac, incl, _orig = struct.unpack(end + "IIII", rec)
            data = f.read(incl)
            if len(data) < incl:
                return
            yield sec + frac / (1e9 if nano else 1e6), linktype, data


def ip_payload(linktype, frame):
    """The IPv4 packet of a frame, or None."""
    kind = LINKTYPES.get(linktype)
    if kind == "eth":
        off, proto = 14, struct.unpack("!H", frame[12:14])[0]
        while proto == 0x8100 and len(frame) >= off + 4:
            proto = struct.unpack("!H", frame[off + 2:off + 4])[0]
            off += 4
    elif kind == "sll":
        off, proto = 16, struct.unpack("!H", frame[14:16])[0]
    elif kind == "sll2":
        off, proto = 20, struct.unpack("!H", frame[0:2])[0]
    elif kind == "raw":
        off, proto = 0, 0x0800 if frame[:1] and frame[0] >> 4 == 4 else 0
    else:
        return None
    return frame[off:] if proto == 0x0800 else None


class Reassembler:
    def __init__(self):
        self.frags = {}              # (src, dst, id, proto) -> {offset: data}, total length
        self.streams = {}            # (src, sport, dst, dport) -> [(seq, time, data)]

    def ip(self, t, pkt):
        """(time, src, dst, protocol, payload) of a complete IPv4 packet, or None while fragments are missing."""
        if len(pkt) < 20 or pkt[0] >> 4 != 4:
            return None
        ihl = (pkt[0] & 0x0F) * 4
        total = struct.unpack("!H", pkt[2:4])[0]
        ident = struct.unpack("!H", pkt[4:6])[0]
        flags_off = struct.unpack("!H", pkt[6:8])[0]
        more, off = bool(flags_off & 0x2000), (flags_off & 0x1FFF) * 8
        proto = pkt[9]
        src, dst = socket.inet_ntoa(pkt[12:16]), socket.inet_ntoa(pkt[16:20])
        body = pkt[ihl:total]
        if not more and off == 0:
            return t, src, dst, proto, body
        key = (src, dst, ident, proto)
        entry = self.frags.setdefault(key, {"parts": {}, "total": None, "t": t})
        entry["parts"][off] = body
        if not more:
            entry["total"] = off + len(body)
        if entry["total"] is None:
            return None
        data, pos = b"", 0
        for o in sorted(entry["parts"]):
            if o > pos:
                return None          # a hole: wait for the missing fragment
            data += entry["parts"][o][pos - o:]
            pos = max(pos, o + len(entry["parts"][o]))
        if pos < entry["total"]:
            return None
        del self.frags[key]
        return entry["t"], src, dst, proto, data


def split_sip(buf):
    """Complete SIP messages at the start of a TCP stream and the rest of the buffer."""
    out = []
    while True:
        buf = buf.lstrip(b"\r\n")
        end = buf.find(b"\r\n\r\n")
        if end < 0:
            return out, buf
        m = re.search(rb"(?im)^(?:content-length|l)[ \t]*:[ \t]*(\d+)", buf[:end])
        total = end + 4 + (int(m.group(1)) if m else 0)
        if len(buf) < total:
            return out, buf
        out.append(buf[:total])
        buf = buf[total:]


def sip_messages(paths):
    """SIP messages of the pcap files, in time order: (time, src, dst, "udp"|"tcp", bytes)."""
    out = []
    for path in paths:
        r = Reassembler()
        try:
            for t, lt, frame in packets(path):
                pkt = ip_payload(lt, frame)
                if pkt is None:
                    continue
                full = r.ip(t, pkt)
                if not full:
                    continue
                t, src, dst, proto, body = full
                if proto == 17 and len(body) >= 8:
                    payload = body[8:]
                    if payload.strip():
                        out.append((t, src, dst, "udp", payload))
                elif proto == 6 and len(body) >= 20:
                    sport, dport, seq = struct.unpack("!HHI", body[:8])
                    doff = (body[12] >> 4) * 4
                    data = body[doff:]
                    if data:
                        r.streams.setdefault((src, sport, dst, dport), []).append((seq, t, data))
        except (ValueError, struct.error):
            continue
        for (src, _sport, dst, _dport), segs in r.streams.items():
            segs.sort(key=lambda x: x[0])
            buf, seen, start_t, nxt = b"", set(), None, None
            for seq, t, data in segs:
                if seq in seen:
                    continue
                seen.add(seq)
                if nxt is not None and seq < nxt:
                    data = data[nxt - seq:]          # overlap with what is already there
                    if not data:
                        continue
                if start_t is None or not buf.strip(b"\r\n"):
                    start_t = t
                buf += data
                nxt = (seq + len(data)) if nxt is None or seq >= nxt else nxt + len(data)
                msgs, buf = split_sip(buf)
                for m in msgs:
                    out.append((start_t, src, dst, "tcp", m))
                    start_t = t
    out.sort(key=lambda x: x[0])
    return out
