"""SDP of the voice sessions of the lab (MMTel, GSMA IR.92): AMR-WB and AMR with telephone events, the
preconditions of RFC 3312 (segmented status type, the access network of each side), hold and resume.
"""
import random
import re

CODECS = {
    "AMR-WB": ("97", "a=rtpmap:97 AMR-WB/16000", "a=fmtp:97 mode-change-capability=2;max-red=0"),
    "AMR": ("98", "a=rtpmap:98 AMR/8000", "a=fmtp:98 mode-change-capability=2;max-red=0"),
    "PCMU": ("0", "a=rtpmap:0 PCMU/8000", None),
}
DTMF = ("100", "a=rtpmap:100 telephone-event/16000", "a=fmtp:100 0-15")


class Session:
    """The SDP state of one side of a call: origin, version, media address."""

    def __init__(self, ip, port, codecs=("AMR-WB", "AMR", "PCMU")):
        self.ip, self.port, self.codecs = ip, port, list(codecs)
        self.sid = random.randint(10 ** 9, 2 * 10 ** 9)
        self.version = self.sid
        self.direction = "sendrecv"
        self.name = "-"              # session name (s=): the plan call of the lab, as the UAs set it
        self.local_qos = "none"
        self.remote_qos = "none"

    def build(self, codecs=None, preconditions=True, direction=None, des_remote="optional"):
        self.version += 1
        codecs = codecs or self.codecs
        pts = [CODECS[c][0] for c in codecs] + [DTMF[0]]
        lines = ["v=0", f"o=- {self.sid} {self.version} IN IP4 {self.ip}", f"s={self.name}",
                 f"c=IN IP4 {self.ip}",
                 "b=AS:41", "t=0 0", f"m=audio {self.port} RTP/AVP {' '.join(pts)}", "b=AS:41"]
        for c in codecs:
            _, rtpmap, fmtp = CODECS[c]
            lines.append(rtpmap)
            if fmtp:
                lines.append(fmtp)
        lines += [DTMF[1], DTMF[2], "a=ptime:20", "a=maxptime:240"]
        if preconditions:
            lines += [f"a=curr:qos local {self.local_qos}", f"a=curr:qos remote {self.remote_qos}",
                      "a=des:qos mandatory local sendrecv", f"a=des:qos {des_remote} remote sendrecv"]
        lines.append(f"a={direction or self.direction}")
        return "\r\n".join(lines) + "\r\n"


def media(sdp):
    """(ip, port, [payload types], direction) of the first audio stream of an SDP."""
    if not sdp:
        return None
    c = re.search(r"(?m)^c=IN IP4 (\S+)", sdp)
    m = re.search(r"(?m)^m=audio (\d+) \S+ ([\d ]+)", sdp)
    if not c or not m:
        return None
    d = re.search(r"(?m)^a=(sendrecv|sendonly|recvonly|inactive)\s*$", sdp)
    return c.group(1), int(m.group(1)), m.group(2).split(), d.group(1) if d else "sendrecv"


def has_preconditions(sdp):
    return bool(sdp and re.search(r"(?m)^a=(curr|des):qos", sdp))


def codec_names(sdp):
    """Encoding names of the audio formats of an SDP, in order."""
    names = {}
    for pt, name in re.findall(r"(?m)^a=rtpmap:(\d+) ([\w-]+)/", sdp or ""):
        names[pt] = name.upper()
    m = media(sdp)
    static = {"0": "PCMU", "8": "PCMA"}
    return [names.get(pt, static.get(pt, pt)) for pt in (m[2] if m else [])]


def choose(offer, ours):
    """The first codec of the offer that we support (answer of RFC 3264), or None."""
    for name in codec_names(offer):
        if name in ours:
            return name
    return None
