# IMS signalling

[Documentation](README.md) › IMS signalling

How the sessions cross the IMS cores of the lab, the source of the flows of the dataset.

## Registration

A UE attaches to the 5G core of its operator (UERANSIM, Open5GS) and opens the `ims` PDU session, whose address is
static. Its IMS client (`ue-agent`, [`lab/shared/py/nf/ue_agent.py`](../lab/shared/py/nf/ue_agent.py)) registers with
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
2. the **S-CSCF** of the caller and its **iFCs**, by priority: the BCCAS (members of a group only), the ASLI, the MTAS.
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

The subscribers of the roaming table of [`topology.py`](../lab/shared/py/topology.py) (C in A and B, B in A) use the
RAN and the P-CSCF of the visited network: IMS roaming with local breakout of the `ims` DNN (GSMA IR.65). Their
registration crosses the visited P-CSCF (`P-Visited-Network-ID`), the **ATCF** of the visited network, the two IBCFs and
the I-CSCF of the home network; the Path and the Service-Route keep the visited nodes in their sessions:

![IMS roaming with the visited P-CSCF](img/roaming.svg)

```
originating   UE - P-CSCF(v) - ATCF(v) - IBCF(v) - IBCF(h) - S-CSCF(h) - ... towards the callee
terminating   ... - S-CSCF(h) - IBCF(h) - IBCF(v) - ATCF(v) - P-CSCF(v) - UE
emergency     UE - P-CSCF(v) - E-CSCF(v) - MGCF(v) - PSAP
```

In this version the 5G access of a roamer is a subscription of the visited network (device `<visited>_roam`): the
roaming of the 5G core (SEPP, N32, home-routed sessions) is the next step of the lab.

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
