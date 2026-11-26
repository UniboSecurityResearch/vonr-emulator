# IMS signalling

[Documentation](README.md) › IMS signalling

How the sessions cross the IMS cores of the lab, the source of the flows of the dataset.

## Registration

A UE attaches to the 5G core of its operator (UERANSIM, Open5GS) and opens the `ims` PDU session, whose address is
static. Its IMS client (`ue-agent`, [`py/nf/ue_agent.py`](../py/nf/ue_agent.py)) registers with
IMS-AKA: an initial REGISTER without credentials, the 401 of the S-CSCF with the AKAv1-MD5 challenge (vectors of
PyHSS), the second REGISTER with the response computed with Milenage from the keys of the USIM. The UEs register
without sec-agree: the IPsec SAs of the Gm interface do not change the signalling of the core.

The S-CSCF downloads the profile with the iFCs from the HSS (SAR) and sends a third-party REGISTER to the MTAS.

## Sessions

The clients follow GSMA IR.92: AMR-WB and AMR, preconditions (RFC 3312) with the reliable 183 (RFC 3262) and the
UPDATE (RFC 3311), 100rel otherwise, hold and resume with re-INVITE, DTMF in INFO, session refresh with UPDATE. The
setup of a call says whether its caller offers the preconditions, only the reliable provisional responses (a 180
acknowledged with PRACK) or neither, as in networks that do not use them.

An originating session crosses:

1. the **P-CSCF**, which asserts the identity of the user, generates the IMS charging identifier
   (`P-Charging-Vector`, kept by every node of the session) and anchors the media in RTPEngine;
2. the **S-CSCF** of the caller, which first authenticates the INVITE of a subscriber with a SIP digest password
   (the clients whose requests are not integrity protected by IPsec; two subscribers of every operator): a 407 with a
   `Proxy-Authenticate` challenge, the ACK, then the INVITE again with its `Proxy-Authorization`, as in 29% of the
   calls from a P-CSCF of the SIP-Classifier corpus. Then its **iFCs**, by priority: the BCCAS (members of a group only), the ASLI, the MTAS.
   An AS that answers 408 or 5xx, or does not answer, is skipped with DefaultHandling SESSION_CONTINUED; the
   application servers are routing B2BUAs that send the session back to the S-CSCF with the Original Dialog Identifier
   and the `P-Served-User`;
3. the **number analysis** of the S-CSCF: a 5G subscriber of the operator goes to its **I-CSCF** (which finds the
   S-CSCF of the callee with a LIR), a circuit-switched subscriber to the **MSC**, a subscriber of another operator to
   its IMS domain (resolved to the **IBCF** of this operator), a PSTN number to the BGCF/MGCF (**GTW**);
4. on the terminating side, the S-CSCF of the callee with its iFCs (case 2 when the callee is not registered), then
   the P-CSCF of the callee. A session retargeted by the MTAS (communication diversion) is routed again from the
   number analysis.

The calls from the PSTN enter through the MGCF of the operator of the called number, which creates the IMS charging
identifier and sends the session to the I-CSCF; those of the CS subscribers start at the MSC.

## Between operators

The IBCFs are the only SIP border: a session towards another operator leaves through the IBCF of the originating
network, crosses `ipx` and enters through the IBCF of the terminating one, which sends it to its I-CSCF. The IBCFs hide
the topology of their network (THIG, TS 24.229 clause 5.10.4): the Via, Record-Route, Path and Service-Route entries of
their network become encrypted tokens towards the other operators.

## Roaming

The subscribers of the roaming table of [`topology.py`](../py/topology.py) (C in A and B, B in A) are UEs on the RAN
of the visited network with the USIM of their home operator. The visited AMF has them authenticated by their home
network (AUSF, UDM) through the **SEPPs** of the two operators, which meet on the inter-operator network (N32); the
NFs that another operator reaches have 3GPP names (`<nf>.5gc.mnc<MNC>.mcc<MCC>.3gppnetwork.org`). Their `ims` PDU
session is of one of two kinds:

| Scope | Session | IMS |
|---|---|---|
| `roaming` | **local breakout**: the SMF and the UPF of the visited network, an address of its UE pool; the visited PCF applies the policies of the roaming agreement | the P-CSCF and the ATCF of the visited network, then the IBCFs (IMS roaming with local breakout, GSMA IR.65) |
| `roaming-hr` | **home-routed**: the V-SMF of the visited network and the H-SMF of the home network, N9 between the two UPFs across the inter-operator network, an address of the home UE pool | the P-CSCF of the home network: the flows are those of a subscriber at home |

With local breakout the registration crosses the visited P-CSCF (`P-Visited-Network-ID`), the **ATCF** of the visited
network, the two IBCFs and the I-CSCF of the home network; the Path and the Service-Route keep the visited nodes in
their sessions:

![IMS roaming with the visited P-CSCF](img/roaming.svg)

```
originating   UE - P-CSCF(v) - ATCF(v) - IBCF(v) - IBCF(h) - S-CSCF(h) - ... towards the callee
terminating   ... - S-CSCF(h) - IBCF(h) - IBCF(v) - ATCF(v) - P-CSCF(v) - UE
emergency     UE - P-CSCF(v) - E-CSCF(v) - MGCF(v) - PSAP
```

UERANSIM selects only the home PLMN of a UE: a patch of this lab lets it select a visited one
([Images](images.md#the-nine-images)).

## Other service providers

Operators A and B are interconnected with another service provider through their **SLEVOOSP**, which authorises and
settles every call with the Open Settlement Protocol (ETSI TS 101 321) through a **clearinghouse** on the
inter-operator network. These calls have no served IMS user and no iFCs: the S-CSCF routes them by number, as a
transit function. As in the flows of the SIP-Classifier corpus that cross SLEVOOSP and LBIMP:

```
transit             PSTN - MGCF (GTW) - S-CSCF - SLEVOOSP - other provider
to a service number other provider - SLEVOOSP - S-CSCF - LBIMP - service platform
                    PSTN - MGCF (GTW) - S-CSCF - SLEVOOSP - S-CSCF - LBIMP - service platform
```

- **Authorisation.** Before a call leaves for another provider, the SLEVOOSP sends an AuthorisationRequest (calling
  and called number) to the clearinghouse, which answers with the destination of the number and a token signed for
  it; the token travels in the INVITE (`P-OSP-Auth-Token`). A call that is not authorised is rejected (403); without an
  answer of the clearinghouse after two attempts, 503. A call from the PSTN towards a service number is authorised in
  the same way, then goes back to the S-CSCF.
- **Incoming calls.** A call of the other provider must carry a valid token (signature of the clearinghouse, the
  called number, its validity), or the SLEVOOSP rejects it (403); the SLEVOOSP starts the IMS session (IMS charging
  identifier, asserted identity) and sends it to the S-CSCF.
- **Settlement.** At the end of every call the SLEVOOSP reports its usage (UsageIndication: its role, the duration).
- **Service numbers.** The **LBIMP** sends every call to the instance of the service platforms with the fewest calls
  among those that answer its OPTIONS probes (503 when none is available); the platform answers (180, 200) with a
  recorded message and ends the call.
- **Signalling.** The other provider answers with a 183 carrying its ringback tone as early media, acknowledged with
  PRACK, then 200; its own calls have no reliable provisional responses; neither side uses preconditions.

## Services

| Service | Where | Signalling |
|---|---|---|
| Communication diversion (CFU, CFB, CFNR, CFNRc) | MTAS of the callee | 181 towards the caller, History-Info, new leg towards the target |
| Outgoing and incoming barring, anonymous communication rejection | MTAS | 403, 603, 433 (an announcement of the MRF before the 403 when configured) |
| Identity restriction (OIR) | MTAS of the caller, P-CSCF of the callee | `Privacy: id`, no asserted identity towards the callee |
| Lawful interception | ASLI | 500 for the users that are not targets, a B2BUA for the targets |
| Broadcast call control of a group | BCCAS | a B2BUA within the group, 500 otherwise |
| Emergency | P-CSCF, E-CSCF | `urn:service:sos` towards the E-CSCF, then the PSAP through the MGCF |
| Ad hoc conference | BCCAS (focus, port 5070) | conference factory PSI, SUBSCRIBE `conference`, REFER, NOTIFY (not in the default mix) |
