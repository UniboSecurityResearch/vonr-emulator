# Generator and dataset

[Documentation](README.md) › Generator and dataset

## A run

A run (`./vonr generate`, [options](usage.md#runs-of-the-generator)) is done by
[`scripts/generate.py`](../scripts/generate.py): it plans the calls, writes the plans of the user agents and the
configuration of the services and of the faults, starts the captures, publishes the run, applies the anomalies of
the network in their windows, waits for the last call and exports the dataset.

A line (a 5G, CS or PSTN subscriber) takes part in one call at a time; the services of a call (e.g. the forwarding of
the callee) are active only while its lines are reserved for it. A call with an anomaly draws the anomaly first, then
a variant, scope, group and setup that the anomaly can hit (a fault of the GTW needs a call towards the PSTN, a fault
of the IBCF a call between operators or of a roamer, a lost PRACK a call with reliable provisional responses...): the
anomalies of a run follow the weights of its profile. Only the anomalies that some variant of the profile allows are
drawn, and when the scopes and setups of the profile do not allow the anomaly on the variant drawn, any scope, group
and setup that allows it is taken.

## Variants

The catalogue is [`py/imslab/catalog.py`](../py/imslab/catalog.py). Every variant has a weight in
the uncalibrated profile and the expected final response of the caller:

| Group | Variants |
|---|---|
| Basic calls | `basic`, `callee-hangup` |
| Unsuccessful | `busy` (486), `decline` (603), `cancel-ringing` (487), `unavailable` (480) |
| Services | `cfu`, `cfb`, `cfnr`, `hold-resume`, `dtmf`, `session-refresh`, `oir`, `acr-rejected` (433), `baoc` (403), `baoc-announcement`, `baic` (603) |
| Other networks | `to-pstn`, `from-pstn`, `to-cs`, `from-cs`, `cs-to-pstn`, `pstn-to-cs`, `emergency`, `to-pstn-incomplete` (484: a fixed-line number with a digit missing, rejected by the PSTN through the MGCF) |
| Off-net behaviours | `to-pstn-` and `from-pstn-` followed by `busy`, `decline`, `cancel-ringing`, `unavailable`, `callee-hangup`: the same behaviours on the calls through the MGCF |
| Other service providers | `pstn-to-provider`, `pstn-to-provider-cancel` (487): transit from the PSTN through the SLEVOOSP of A or B; `provider-to-service`, `pstn-to-service`: towards a service number, through the SLEVOOSP and the LBIMP of its operator |
| Not in the default mix | `conference` |

Every call also has a **scope**, a **group** and a **setup**, drawn independently of the variant (with the weights of
the profile, which may give the calls with an anomaly weights of their own) and kept when the variant allows them:

| Dimension | Values |
|---|---|
| Scope | `local` (subscribers of one operator in its network, the PSTN, the other service provider), `inter` (subscribers of two operators, through the IBCFs), `roaming` (a 5G party in a visited network with local breakout: visited P-CSCF and ATCF, IBCFs), `roaming-hr` (a 5G party in a visited network with a home-routed session: the P-CSCF of its home network) |
| Group | `bcc` (a 5G party is a member of the group of the broadcast call control service: the BCCAS in the iFC chain), `none` |
| Setup | how the caller sets up the session: `precondition` (GSMA IR.92: 183, PRACK and UPDATE before the 180), `no-precondition` (reliable provisional responses, PRACK, without preconditions), `no-100rel` (neither) |

The same variant gives different flows when it crosses one, two or three networks, when the BCCAS is in its chain or
when the session is set up with or without preconditions.

## Anomalies

The anomalies follow the causes of anomalous signalling of the SIP-Classifier paper: malfunctions of IMS components,
misconfigurations of network functions, transient failures, issues of the lower layers. Every anomaly is a behaviour
of the network of the lab: the captures and the flows are never edited.

| Kind | Anomalies | How |
|---|---|---|
| Network functions (`faults.json`) | `mtas-500`, `mtas-503`, `mtas-no-answer`, `mtas-slow`, `mtas-lost-ack`, `mtas-lost-bye`, `asli-no-answer`, `asli-wrong-code`, `gtw-503`, `gtw-no-answer`, `msc-500`, `ibcf-403`, `ibcf-no-answer` | the Python network function answers with an error, does not answer, is slow or loses a message of the call |
| Lost state of a call | `mtas-forget`, `gtw-forget`, `ibcf-forget` | after forwarding the INVITE, the network function ignores every later message of that call (a software fault) |
| Release by the network | `mtas-release` | the MTAS ends an answered call with a BYE on both legs (credit exhausted, duration limit, failed refresh) |
| Process failures | `scscf-freeze`, `icscf-freeze`, `mtas-freeze`, `mtas-restart`, `gtw-restart`, `ibcf-restart` | the processes of the network function suspended for 8 s (SIGSTOP, SIGCONT: a hang, an overload), or killed and started again by the supervisor without their state |
| Links | `oneway-scscf-mtas`, `oneway-mtas-scscf`, `oneway-icscf-scscf`, `linkdown-scscf-mtas`, `linkdown-ipx`, `fragments-scscf`, `fragments-mtas` | for 8 s a network function drops what it receives from another one (one direction: asymmetric routing, a firewall), the two drop each other (a link down), or it drops the IP fragments (the SIP messages over UDP larger than the MTU, a classic firewall issue); tc ingress filters |
| Misconfiguration | `mtas-loop`, `dns-missing-peer` | an iFC loop (the MTAS sends the session back without the original dialog identifier, until Max-Forwards runs out); the DNS of the operator of the caller without the records of the domain of the operator of the callee |
| User equipment (plan) | `ue-no-ack`, `ue-no-prack`, `ue-wrong-rack`, `ue-no-update`, `ue-double-bye`, `ue-bye-before-ack`, `ue-malformed-sdp`, `ue-cancel-race`, `ue-no-bye-answer`, `ue-no-prack-answer`, `ue-radio-loss` | protocol faults of the terminals; `ue-radio-loss`: the UE leaves the coverage (no more media, no answer) and the P-CSCF releases the session when RTPEngine sees no media from it |
| Transport (netem) | `scscf-loss`, `icscf-delay`, `pcscf-loss`, `ibcf-loss` | loss or delay on the interfaces of the network function |
| Other service providers | `osp-denied`, `osp-no-answer`, `slevoosp-no-answer`, `lbimp-503` | the clearinghouse refuses the authorisation (403 of the SLEVOOSP: no agreement, no credit) or does not answer (503 of the SLEVOOSP after two attempts), the SLEVOOSP does not answer, the LBIMP has no service platform available (503) |

A fault of a network function applies only to the call it is meant for, within its time window: the network function
recognises the call by the numbers of the caller and of the callee (`imslab/faults.py`, `parties()`) in the initial
INVITE, which goes to the public identity of the callee or, for a roamer, to its registered contact (then the To
carries the number), and in every later message of the dialog, whatever its direction (the BYE of the callee has the
callee in From). The generator targets a network function that the call crosses on the side it hits: the MTAS and
the ASLI only on a side that their operator serves with the iFCs of a 5G subscriber (not the CS subscribers, not the
participants that a conference focus calls), with the session case of that side (originating or terminating); the
IBCFs only before a barring MTAS rejects the call; a lost ACK or BYE only on an answered call. The anomalies with a window (transport, process failures, links, DNS) act on
everything that crosses what they affect in that window, so the other calls hit by the window are marked as exposed
(`exposed:<anomaly>` in `dialogs.csv`). The generator applies and reverts the windows; overlapping windows on the same
network function or DNS zone apply once and end with the last one.

The RTP inactivity timer of the P-CSCF is the media watchdog of the RTPEngine device
([`py/nf/media_watchdog.py`](../py/nf/media_watchdog.py)): every second it asks RTPEngine for its calls and, when the
media from a UE of the network stopped for 6 s, ends the dialog at the P-CSCF through its management interface over
UDP; the P-CSCF sends a BYE to both sides.

## Dataset

`runs/<run>/` holds the plan (`plan.json`, `plan/<device>.json`), the events of the devices (`events/`), the
captures of the IMS network functions (`pcap/`, each message captured once, at its sender) and the dataset. While the
run is in progress it is in `lab/shared/runs/<run>/`, where the devices read their plans and write their captures and
events; at the end the generator moves it to `runs/`:

- `dataset/dataset.csv`: `Replaced Signalling Description,label`, the columns of the SIP-Classifier code;
- `dataset/dialogs.csv`: the same flows with their metadata (plan call, variant, operators of the caller and of the
  callee, roaming, scope, group and setup, whether the S-CSCF authenticated the INVITE of the caller (`challenged`),
  whether a party is a lawful interception target (`intercepted`: the ASLI stays in the session), anomaly and affected
  network function, faults applied, final and expected response, length, the time of every message from the first one
  in milliseconds (`times`), Call-IDs, IMS charging identifiers).

A flow is the sequence of the messages of one session between the network functions, in time order:
`<sending NF>,<receiving NF>,<message ID>[-<code>]` joined by `:`. The message identifiers are those of Table II of the
paper: the requests by method (`I` INVITE, `A` ACK, `B` BYE, `C` CANCEL, `P` PRACK, `U` UPDATE, `H` INFO, `F` REFER,
`N` NOTIFY, `E` SUBSCRIBE), the provisional responses 100, 180, 181, 182, 183 as `T`, `R`, `W`, `Q`, `S`, the other
responses as the identifier of their method followed by the code (`I-200`, `P-200`, `I-487`...). The legs of a session
(the B2BUAs change the Call-ID) are put together with the IMS charging identifier and the call maps of the application
servers.

**Retransmissions.** A network function that sends a message over UDP and gets no answer in time sends it again (RFC
3261 clause 17); over TCP the transport resends the lost segments and the SIP message appears once. The flows keep
these retransmissions as captured, unless the run uses a profile calibrated on a corpus without them
(`calibrated-sip-classifier`): then a flow keeps only the first copy of each message (same sender and receiver,
same transaction). Two messages of different transactions (two NOTIFYs, a BYE sent again after a 408) are not
retransmissions and stay. `dataset/export.json` records the choice; `export --retransmissions keep|drop` changes it.

### Labels

| `label` | Meaning |
|---|---|
| 0 valid | no anomaly concerns the call, and it ended as its variant expects |
| 1 anomalous | an anomaly concerns the call (applied fault, equipment fault, window of an anomaly of the network that the flow crosses) and is visible: the final response is not the expected one, or the flow is not one of the flows of the clean calls of the same variant between the same operators (of this run and of the earlier ones) |
| 2 unknown | a clean call that did not end as expected (something the generator did not inject happened to it); with `export.py --strict`, also an anomaly without a visible effect |

An anomaly without a visible effect (e.g. a delay that changes no message) gives a flow equal to a valid one: it is
labelled valid unless `--strict`.
