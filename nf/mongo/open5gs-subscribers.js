// Provisioning of the 5G subscribers of one operator in Open5GS (database "open5gs", collection "subscribers"),
// as entered from the WebUI: UE1..UE<UE_COUNT> and the subscribers roaming in other networks (ABROAD) with the keys
// of the operator and two PDU sessions:
//   internet: IPv4, 5QI 9, ARP 8, AMBR 1 Gbps (configured but not opened by the UEs of the lab)
//   ims     : IPv4, 5QI 5, ARP 1, AMBR DL/UL 3850/1530 Kbps, static address UE<n>_IPV4_IMS
// Capability/Vulnerability = Disabled (Open5GS 5GC encoding: 1 = Disabled, 2 = Enabled).
// The ims session carries the PCC rules of the dedicated QoS flows that the P-CSCF requests over N5:
//   5QI 1 voice (GBR, ARP 2, 128/128 Kbps), 5QI 2 video (GBR, ARP 4, 512/512 Kbps).
// The values come from /etc/lab.env (lab/shared/env/<op>.env). Idempotent: an existing IMSI is replaced.
//
// Manual use (in the mongo device of the operator):
//   set -a; . /etc/lab.env; set +a; mongosh open5gs /mnt/mongo/open5gs-subscribers.js

const env = process.env;

// AMBR units of the WebUI: 0=bps 1=Kbps 2=Mbps 3=Gbps 4=Tbps
const UNIT_KBPS = 1;
const UNIT_GBPS = 3;

function br(dl, ul, unit) {
  return { downlink: { value: NumberInt(dl), unit: NumberInt(unit) },
           uplink: { value: NumberInt(ul), unit: NumberInt(unit) } };
}

// PCC rule: capability/vulnerability 2 = Enabled, 1 = Disabled
function pccRule(qi, arpLevel, preempt, gbrKbps, vulnerability = preempt) {
  const qos = {
    index: NumberInt(qi),
    arp: {
      priority_level: NumberInt(arpLevel),
      pre_emption_capability: NumberInt(preempt),
      pre_emption_vulnerability: NumberInt(vulnerability),
    },
  };
  if (gbrKbps) {
    qos.mbr = br(gbrKbps, gbrKbps, UNIT_KBPS);
    qos.gbr = br(gbrKbps, gbrKbps, UNIT_KBPS);
  }
  return { flow: [], qos: qos };
}

function session(name, qi, arpLevel, dl, ul, unit, ueIpv4, pccRules) {
  const s = {
    name: name,
    type: NumberInt(1), // PDU type: 1=IPv4 (Table 5.1), 2=IPv6, 3=IPv4v6
    qos: {
      index: NumberInt(qi),
      arp: {
        priority_level: NumberInt(arpLevel),
        pre_emption_capability: NumberInt(1),
        pre_emption_vulnerability: NumberInt(1),
      },
    },
    ambr: {
      downlink: { value: NumberInt(dl), unit: NumberInt(unit) },
      uplink: { value: NumberInt(ul), unit: NumberInt(unit) },
    },
    pcc_rule: pccRules || [],
  };
  // static IP assigned by the SMF to the UE ("UE IPv4 Address" field of the WebUI)
  if (ueIpv4) s.ue = { ipv4: ueIpv4 };
  // 5G roaming: the session of a roamer is served by the visited network (local breakout)
  s.lbo_roaming_allowed = true;
  return s;
}

function subscriber(p) {
  const imsi = env[p + '_IMSI'];
  return {
    schema_version: NumberInt(1),
    imsi: imsi,
    msisdn: [env[p + '_MSISDN']],
    imeisv: [],
    mme_host: [],
    mme_realm: [],
    purge_flag: [],
    security: {
      k: env[p + '_KI'],
      op: null,
      opc: env[p + '_OPC'],
      amf: env[p + '_AMF'],
      sqn: Long(0),
    },
    ambr: {
      downlink: { value: NumberInt(1), unit: NumberInt(UNIT_GBPS) },
      uplink: { value: NumberInt(1), unit: NumberInt(UNIT_GBPS) },
    },
    slice: [{
      sst: NumberInt(1),
      default_indicator: true,
      session: [
        session('internet', 9, 8, 1, 1, UNIT_GBPS, env[p + '_IPV4_INTERNET']),
        session('ims', 5, 1, 3850, 1530, UNIT_KBPS, env[p + '_IPV4_IMS'], [
          pccRule(1, 2, 2, 128),
          pccRule(2, 4, 2, 512),
        ]),
      ],
    }],
    access_restriction_data: NumberInt(32),
    subscriber_status: NumberInt(0),
    operator_determined_barring: NumberInt(0),
    network_access_mode: NumberInt(0),
    subscribed_rau_tau_timer: NumberInt(12),
    __v: NumberInt(0),
  };
}

// the UEs of the operator (UE<n>) and its subscribers roaming in other networks (UE<n> for n in ABROAD): these are
// authenticated by this operator through the SEPPs, and their sessions are served by the visited network (local
// breakout, lbo_roaming_allowed)
const subs = [];
for (let i = 1; i <= Number(env.UE_COUNT || 0); i++) subs.push('UE' + i);
for (const n of (env.ABROAD || '').split(' ').filter(Boolean)) subs.push('UE' + n);
for (const p of subs) {
  const doc = subscriber(p);
  if (!doc.imsi) continue;
  // a roamer with a home-routed session: its sessions anchored in this network (H-SMF)
  if (env[p + '_LBO'] === '0')
    for (const sl of doc.slice) for (const s of sl.session) s.lbo_roaming_allowed = false;
  db.subscribers.replaceOne({ imsi: doc.imsi }, doc, { upsert: true });
  print(`[open5gs] subscriber ${doc.imsi} (MSISDN ${doc.msisdn[0]}) provisioned`);
}
