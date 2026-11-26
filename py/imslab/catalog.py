"""Catalogue of the generator: the call variants (valid signalling) and the anomalies of the lab.

A variant says who calls whom and how the parties and the services behave; the generator turns it into the plan
entries of the caller and of the callee (imslab.ua) and into the MMTel services of the users (mtas.py). An anomaly
is a fault of a network function (imslab.faults), of a user equipment (ua_fault of the plan entries) or of the
transport (netem on the interfaces of a network function, applied by the generator for the window of the call).
The anomalies follow the causes of anomalous signalling of the SIP-Classifier paper: malfunctions of the IMS core
network components, misconfigurations of network functions, transient failures, issues of the lower layers.
"""

# expected final response of the caller per variant (200 when missing): a clean call that ends otherwise is
# labelled unknown (something the generator did not inject happened to it)
EXPECT = {"busy": 486, "decline": 603, "cancel-ringing": 487, "unavailable": 480, "acr-rejected": 433,
          "baoc": 403, "baoc-announcement": 403, "baic": 603}

# Variants. kind: caller kind -> callee kind ("ims" a 5G subscriber, "cs" a CS subscriber behind the MSC, "pstn" a
# fixed-line number, "psap" the emergency number, "conf" an ad hoc conference of the caller to which the focus invites
# a 5G subscriber, "provider" a subscriber of another service provider, "svc" a service number of an operator); xop: caller and callee can belong to different operators (the scope "inter"); callee/caller: the
# behaviour; svc: the MMTel services of the callee ("fwd" is replaced by a third party) or of the caller ("caller_svc")
VARIANTS = {
    "basic":            {"w": 18, "kind": ("ims", "ims"), "xop": True},
    "callee-hangup":    {"w": 5, "kind": ("ims", "ims"), "xop": True, "hangup": "callee"},
    "busy":             {"w": 5, "kind": ("ims", "ims"), "xop": True, "callee": {"answer": "busy"}},
    "decline":          {"w": 3, "kind": ("ims", "ims"), "xop": True, "callee": {"answer": "decline"}},
    "cancel-ringing":   {"w": 5, "kind": ("ims", "ims"), "xop": True, "callee": {"answer": "noanswer"},
                         "caller": {"cancel_after": (3, 8)}},
    "unavailable":      {"w": 2, "kind": ("ims", "ims"), "xop": True, "callee": {"answer": "unavailable"}},
    "cfu":              {"w": 3, "kind": ("ims", "ims"), "xop": True, "svc": {"cfu": "fwd"}},
    "cfb":              {"w": 3, "kind": ("ims", "ims"), "xop": True, "svc": {"cfb": "fwd"},
                         "callee": {"answer": "busy"}},
    "cfnr":             {"w": 3, "kind": ("ims", "ims"), "xop": True, "svc": {"cfnr": "fwd", "cfnr_timer": 4},
                         "callee": {"answer": "noanswer"}},
    "hold-resume":      {"w": 4, "kind": ("ims", "ims"), "xop": True, "caller": {"hold": (2, 4)}, "talk": (6, 9)},
    "dtmf":             {"w": 2, "kind": ("ims", "ims"), "xop": True, "caller": {"dtmf": 2}},
    "session-refresh":  {"w": 2, "kind": ("ims", "ims"), "xop": True, "caller": {"update": 2}},
    "oir":              {"w": 3, "kind": ("ims", "ims"), "xop": True, "caller": {"anonymous": True}},
    "acr-rejected":     {"w": 2, "kind": ("ims", "ims"), "xop": True, "caller": {"anonymous": True},
                         "svc": {"acr": True}},
    "baoc":             {"w": 2, "kind": ("ims", "ims"), "xop": True, "caller_svc": {"baoc": True}},
    "baoc-announcement": {"w": 1, "kind": ("ims", "ims"), "xop": False, "caller_svc": {"baoc": True, "announce": True}},
    "baic":             {"w": 2, "kind": ("ims", "ims"), "xop": True, "svc": {"baic": True}},
    "to-pstn":          {"w": 6, "kind": ("ims", "pstn"), "xop": False},
    # a fixed-line number dialled with a digit missing: the S-CSCF sends it to the BGCF, the PSTN rejects it (484
    # Address Incomplete through the MGCF)
    "to-pstn-incomplete": {"w": 1, "kind": ("ims", "pstn"), "xop": False, "dial": "incomplete"},
    "from-pstn":        {"w": 5, "kind": ("pstn", "ims"), "xop": False},
    "to-cs":            {"w": 4, "kind": ("ims", "cs"), "xop": True},
    "from-cs":          {"w": 4, "kind": ("cs", "ims"), "xop": False},
    "cs-to-pstn":       {"w": 1, "kind": ("cs", "pstn"), "xop": False},
    # rare in the operational traces: an emergency session now and then
    "emergency":        {"w": 1, "kind": ("ims", "psap"), "xop": False},
    # not in the default mix (w 0): ad hoc conferences with the focus of the BCCAS, only with --only conference
    "conference":       {"w": 0, "kind": ("ims", "conf"), "xop": True, "talk": (6, 9)},
    "pstn-to-cs":       {"w": 1, "kind": ("pstn", "cs"), "xop": False},
    # the interconnection with another service provider through the SLEVOOSP of an operator (authorisation and
    # settlement by the OSP clearinghouse): transit calls from the PSTN towards its subscribers (the ringback tone of
    # its network as early media), and the calls of its subscribers and of the PSTN towards the service numbers of the
    # operator (its service platforms behind the LBIMP: a recorded message that ends the call)
    "pstn-to-provider": {"w": 3, "kind": ("pstn", "provider"), "xop": False, "callee": {"early_media": True}},
    "pstn-to-provider-cancel": {"w": 1, "kind": ("pstn", "provider"), "xop": False,
                                "callee": {"early_media": True, "answer": "noanswer"},
                                "caller": {"cancel_after": (3, 8)}},
    "provider-to-service": {"w": 1, "kind": ("provider", "svc"), "xop": False, "hangup": "callee"},
    "pstn-to-service":  {"w": 1, "kind": ("pstn", "svc"), "xop": False, "hangup": "callee"},
}
EXPECT["pstn-to-provider-cancel"] = 487
EXPECT["to-pstn-incomplete"] = 484

# the behaviours of the parties also on the calls towards and from the PSTN, through the MGCF of the GTW: the off-net
# calls are a large part of the traffic of an operator
for _base in ("busy", "decline", "cancel-ringing", "unavailable", "callee-hangup"):
    for _kind, _name in ((("ims", "pstn"), "to-pstn"), (("pstn", "ims"), "from-pstn")):
        VARIANTS[f"{_name}-{_base}"] = dict(VARIANTS[_base], w=1, kind=_kind, xop=False)
        if _base in EXPECT:
            EXPECT[f"{_name}-{_base}"] = EXPECT[_base]

# Scope of a call: "local" (subscribers of one operator in its own network, or the PSTN), "inter" (subscribers of two
# operators), "roaming" (a 5G party in a visited network, local breakout: the P-CSCF and the ATCF of the visited
# network), "roaming-hr" (a 5G party in a visited network with a home-routed session: the P-CSCF of its home network). Group: "bcc" when a 5G party is a member of the group of
# the broadcast call control service (the BCCAS in its iFCs), "none" otherwise. Setup: how the caller sets up the
# session, "precondition" (GSMA IR.92: 183, PRACK, UPDATE before the 180), "no-precondition" (reliable provisional
# responses without preconditions), "no-100rel" (neither). The generator draws them for every call, independently of
# the variant, with these weights (uncalibrated profile) or those of a calibrated profile (which may give the calls
# with an anomaly weights of their own).
SCOPES = {"local": 5, "inter": 3, "roaming": 2, "roaming-hr": 1}
# share of the calls of a 5G caller in its home network whose INVITE the S-CSCF authenticates (a 407, then the INVITE
# again with the credentials): the caller is then a subscriber with a SIP digest password (topology digest_users)
CHALLENGED = 0.3
# share of the calls with a lawful interception target among their 5G parties: None in the uncalibrated profile (the
# targets of a run, generate --li-targets per operator, take part in the calls as any other line); a calibrated
# profile takes it from its corpus (the share of the flows through the ASLI in which the ASLI stays in the session)
INTERCEPTED = None
GROUPS = {"none": 4, "bcc": 1}
SETUPS = {"precondition": 6, "no-precondition": 3, "no-100rel": 1}
DIMENSIONS = {"scopes": SCOPES, "groups": GROUPS, "setups": SETUPS}
CALLER_SETUP = {"precondition": {}, "no-precondition": {"precondition": False},
                "no-100rel": {"precondition": False, "rel100": False}}


def realize(vname, scope, group, setup="precondition"):
    """The scope, group and setup that a call of the variant can have, given those drawn: "local" and "none" when the
    variant does not allow them (one operator party only, no 5G party, an emergency session without iFCs); the MGCF
    always supports the reliable provisional responses for the calls from the PSTN; the interconnection with another
    provider does not use the preconditions, and its calls have no reliable provisional responses."""
    kinds = ["ims" if k == "conf" else k for k in VARIANTS[vname]["kind"]]
    if setup == "no-100rel" and kinds[0] == "pstn":
        setup = "no-precondition"
    if "provider" in kinds or "svc" in kinds:
        setup = "no-100rel" if kinds[0] == "provider" else "no-precondition"
    ims = kinds.count("ims")
    if scope == "inter" and not (VARIANTS[vname].get("xop") and sum(k in ("ims", "cs") for k in kinds) == 2):
        scope = "local"
    if scope in ("roaming", "roaming-hr") and not ims:
        scope = "local"
    if group == "bcc" and (not ims or "psap" in kinds or (scope in ("roaming", "roaming-hr") and ims == 1)):
        group = "none"
    return scope, group, setup

# Anomalies, all of them behaviours of the network of the lab. where:
#   "nf"       a fault of a Python network function (faults.json: role of the device, type and parameters);
#   "ue"       a fault of the caller ("caller") or of the callee ("callee") equipment (ua_fault of the plan);
#   "net"      netem on the interfaces of a network function for the window of the call;
#   "process"  the processes of a network function suspended (freeze: seconds) or killed and started again
#              without their state (restart) during the call;
#   "link"     the packets that a network function receives from another one (src: its role) dropped for a window
#              (both: in the two directions; fragments: the IP fragments it receives, i.e. the SIP messages larger
#              than the MTU sent over UDP);
#   "config"   a misconfiguration for the window of the call (dns: the DNS of the operator of the caller does not
#              resolve the IMS domain of the operator of the callee).
# role: the network function the call must cross (by its variant) for the anomaly to make sense; callee: the kind of
# callee it needs; xop_only: calls between operators or of a roaming party; inter_only: calls between subscribers of
# two operators; needs: the setup the call must have ("100rel": reliable provisional responses, "precondition");
# answered: the call must be answered; from_core: the call must reach the network function from the IMS core (what
# it does with a call of another provider before the core is not seen by the probes).
WINDOW = 8.0          # seconds of the windows of the process and link anomalies
ANOMALIES = {
    "mtas-500":          {"w": 5, "where": "nf", "role": "mtas", "fault": {"type": "reply", "code": 500}},
    "mtas-503":          {"w": 3, "where": "nf", "role": "mtas", "fault": {"type": "reply", "code": 503,
                                                                           "retry_after": 30}},
    "mtas-no-answer":    {"w": 4, "where": "nf", "role": "mtas", "fault": {"type": "drop"}},
    "mtas-slow":         {"w": 2, "where": "nf", "role": "mtas", "fault": {"type": "delay", "delay": 3}},
    # the ACK of the 200 OK (end to end through the MTAS) and the BYE: answered calls
    "mtas-lost-ack":     {"w": 2, "where": "nf", "role": "mtas", "fault": {"type": "filter", "method": "ACK"},
                          "answered": True},
    "mtas-lost-bye":     {"w": 2, "where": "nf", "role": "mtas", "fault": {"type": "filter", "method": "BYE"},
                          "answered": True},
    "asli-no-answer":    {"w": 3, "where": "nf", "role": "asli", "fault": {"type": "drop"}},
    "asli-wrong-code":   {"w": 2, "where": "nf", "role": "asli", "fault": {"type": "reply", "code": 404}},
    "gtw-503":           {"w": 3, "where": "nf", "role": "gtw", "fault": {"type": "reply", "code": 503},
                          "callee": "pstn"},
    "gtw-no-answer":     {"w": 2, "where": "nf", "role": "gtw", "fault": {"type": "drop"}, "callee": "pstn"},
    "msc-500":           {"w": 2, "where": "nf", "role": "msc", "fault": {"type": "reply", "code": 500},
                          "callee": "cs"},
    "ue-no-ack":         {"w": 3, "where": "ue", "side": "caller", "ua_fault": {"no_ack": True}},
    "ue-no-prack":       {"w": 3, "where": "ue", "side": "caller", "ua_fault": {"no_prack": True},
                          "needs": "100rel"},
    "ue-wrong-rack":     {"w": 2, "where": "ue", "side": "caller", "ua_fault": {"wrong_rack": True},
                          "needs": "100rel"},
    "ue-no-update":      {"w": 2, "where": "ue", "side": "caller", "ua_fault": {"no_update": True},
                          "needs": "precondition"},
    "ue-double-bye":     {"w": 2, "where": "ue", "side": "caller", "ua_fault": {"double_bye": True}},
    "ue-bye-before-ack": {"w": 2, "where": "ue", "side": "caller", "ua_fault": {"bye_before_ack": True}},
    "ue-malformed-sdp":  {"w": 2, "where": "ue", "side": "caller", "ua_fault": {"malformed_sdp": True}},
    "ue-cancel-race":    {"w": 2, "where": "ue", "side": "caller", "ua_fault": {"cancel_after_answer": True}},
    "ue-no-bye-answer":  {"w": 2, "where": "ue", "side": "callee", "ua_fault": {"no_bye_response": True}},
    "ue-no-prack-answer": {"w": 2, "where": "ue", "side": "callee", "ua_fault": {"no_answer_prack": True},
                           "needs": "100rel"},
    "ibcf-403":          {"w": 3, "where": "nf", "role": "ibcf", "fault": {"type": "reply", "code": 403,
                                                                           "reason": "Forbidden - interconnection policy"},
                          "xop_only": True},
    "ibcf-no-answer":    {"w": 2, "where": "nf", "role": "ibcf", "fault": {"type": "drop"}, "xop_only": True},
    "scscf-loss":        {"w": 3, "where": "net", "role": "scscf", "netem": "loss 40%"},
    "icscf-delay":       {"w": 2, "where": "net", "role": "icscf", "netem": "delay 1800ms 200ms"},
    "pcscf-loss":        {"w": 2, "where": "net", "role": "pcscf", "netem": "loss 40%"},
    "ibcf-loss":         {"w": 2, "where": "net", "role": "ibcf", "netem": "loss 50%", "xop_only": True},
    # a network function that loses the state of one call after forwarding its INVITE (a software fault): it
    # ignores every later message of that call
    "mtas-forget":       {"w": 2, "where": "nf", "role": "mtas", "fault": {"type": "forget"}},
    "gtw-forget":        {"w": 1, "where": "nf", "role": "gtw", "fault": {"type": "forget"}, "callee": "pstn"},
    "ibcf-forget":       {"w": 1, "where": "nf", "role": "ibcf", "fault": {"type": "forget"}, "xop_only": True},
    # the network releases an answered call (credit exhausted, duration limit, failed session refresh): BYE of the
    # MTAS on both legs
    "mtas-release":      {"w": 2, "where": "nf", "role": "mtas", "fault": {"type": "release", "after": 2.0},
                          "answered": True},
    # misconfiguration of the iFC chain: the MTAS sends the session back without the original dialog identifier,
    # the S-CSCF applies the iFCs again, until Max-Forwards runs out
    "mtas-loop":         {"w": 1, "where": "nf", "role": "mtas", "fault": {"type": "loop"}},
    # processes of a network function suspended (a hang, an overload) or killed and started again without state
    "scscf-freeze":      {"w": 2, "where": "process", "role": "scscf", "freeze": WINDOW},
    "icscf-freeze":      {"w": 1, "where": "process", "role": "icscf", "freeze": WINDOW},
    "mtas-freeze":       {"w": 2, "where": "process", "role": "mtas", "freeze": WINDOW},
    "mtas-restart":      {"w": 2, "where": "process", "role": "mtas", "restart": True},
    "gtw-restart":       {"w": 1, "where": "process", "role": "gtw", "restart": True, "callee": "pstn"},
    "ibcf-restart":      {"w": 1, "where": "process", "role": "ibcf", "restart": True, "xop_only": True},
    # links between network functions: one direction lost (asymmetric routing, a firewall), both directions (a
    # link down), the IP fragments dropped by a firewall (SIP over UDP larger than the MTU)
    "oneway-scscf-mtas": {"w": 2, "where": "link", "role": "mtas", "src": "scscf"},
    "oneway-mtas-scscf": {"w": 2, "where": "link", "role": "scscf", "src": "mtas"},
    "oneway-icscf-scscf": {"w": 1, "where": "link", "role": "scscf", "src": "icscf"},
    "linkdown-scscf-mtas": {"w": 1, "where": "link", "role": "mtas", "src": "scscf", "both": True},
    "linkdown-ipx":      {"w": 1, "where": "link", "role": "ibcf", "src": "ibcf", "both": True, "xop_only": True},
    "fragments-scscf":   {"w": 1, "where": "link", "role": "scscf", "fragments": True},
    "fragments-mtas":    {"w": 1, "where": "link", "role": "mtas", "fragments": True},
    # the interconnection with the other service providers: the clearinghouse refuses the authorisation (403 of the
    # SLEVOOSP: no agreement, no credit) or does not answer (503 of the SLEVOOSP after two attempts), the SLEVOOSP
    # does not answer, the LBIMP has no service platform available (503)
    "osp-denied":        {"w": 1, "where": "nf", "role": "osp", "fault": {"type": "deny"}},
    "osp-no-answer":     {"w": 1, "where": "nf", "role": "osp", "fault": {"type": "drop"}},
    "slevoosp-no-answer": {"w": 1, "where": "nf", "role": "slevoosp", "fault": {"type": "drop"}, "from_core": True},
    "lbimp-503":         {"w": 1, "where": "nf", "role": "lbimp", "fault": {"type": "reply", "code": 503,
                                                                             "retry_after": 30}},
    # the UE loses the radio coverage during the call: no more RTP and no answer to the requests; the P-CSCF
    # releases the session when RTPEngine sees no media from it (media_watchdog.py)
    "ue-radio-loss":     {"w": 2, "where": "ue", "side": "caller", "ua_fault": {"radio_loss": 1.0},
                          "answered": True},
    # the DNS of the operator of the caller loses the records of the IMS domain of the operator of the callee
    "dns-missing-peer":  {"w": 1, "where": "config", "dns": True, "xop_only": True, "inter_only": True},
}

# variants whose call does not reach the callee's network functions (rejected at the originating side)
ORIG_ONLY = {"baoc", "baoc-announcement"}
TERM_REJECTED = {"baic", "acr-rejected"}       # rejected by the MTAS of the callee


def crosses(role, vname):
    """Whether a call of the variant crosses a network function of the role (the clearinghouse "osp": the calls that
    a SLEVOOSP has authorised)."""
    ck, tk = VARIANTS[vname]["kind"]
    interconnect = "provider" in (ck, tk) or "svc" in (ck, tk)
    if role == "slevoosp":
        return interconnect
    if role == "osp":
        return tk == "provider" or (ck == "pstn" and tk == "svc")
    if role == "lbimp":
        return tk == "svc"
    if interconnect:
        # transit through the S-CSCF; the GTW for the calls from the PSTN
        return role == "scscf" or (role == "gtw" and ck == "pstn")
    if role in ("mtas", "asli", "pcscf", "scscf", "icscf") and "ims" not in (ck, tk):
        return False
    # the I-CSCF: the terminating side of a call towards a subscriber of an operator
    if role == "icscf" and (tk not in ("ims", "cs") or vname in ORIG_ONLY):
        return False
    # an emergency session goes from the P-CSCF to the E-CSCF, without S-CSCF and application servers
    if "psap" in (ck, tk) and role in ("mtas", "asli", "scscf", "icscf", "ibcf"):
        return False
    return not ((role == "gtw" and "pstn" not in (ck, tk)) or (role == "msc" and "cs" not in (ck, tk)))


def compatible(aname, vname, scope=None, setup=None):
    """Whether the anomaly can hit a call of the variant (and of the scope and setup, when given): the network
    function it needs is crossed, the equipment it needs answers, the messages it needs are exchanged."""
    a, (ck, tk) = ANOMALIES[aname], VARIANTS[vname]["kind"]
    if a.get("callee") and tk != a["callee"]:
        return False
    # the IBCFs: calls between operators and calls of roaming parties. A call barred by the MTAS of the caller never
    # leaves its network; one rejected by the MTAS of the callee (barring of incoming calls, anonymous call
    # rejection) crosses the IBCFs only towards the home network of the callee, not towards the visited network of a
    # roaming callee; a conference crosses them when the focus calls a participant of another operator.
    # (a home-routed roamer reaches its home network without the IBCFs: as a local call, for these anomalies)
    if a.get("xop_only") and (scope in ("local", "roaming-hr") or not VARIANTS[vname].get("xop")
                              and "ims" not in (ck, tk)):
        return False
    if a.get("xop_only") and (vname in ORIG_ONLY or (vname in TERM_REJECTED or tk == "conf")
                              and scope not in (None, "inter")):
        return False
    # the DNS of the caller resolves the domain of another operator: calls between subscribers of two operators
    if a.get("inter_only") and (scope not in (None, "inter") or not VARIANTS[vname].get("xop")
                                or "ims" not in (ck, tk) or "pstn" in (ck, tk)):
        return False
    if a.get("answered") and (vname in EXPECT or vname == "cfb" or "psap" in (ck, tk)):
        return False
    if a.get("from_core") and ck == "provider":
        return False
    if setup and ((a.get("needs") == "100rel" and setup == "no-100rel")
                  or (a.get("needs") == "precondition" and setup != "precondition")):
        return False
    # the network functions it needs: the one it hits and, for a link, the other end
    if not all(crosses(r, vname) for r in (a.get("role"), a.get("src")) if r):
        return False
    if a["where"] == "ue":
        # faults of the equipments: calls that are answered by a 5G subscriber
        if (a["side"] == "caller" and ck != "ims") or (a["side"] == "callee" and tk != "ims"):
            return False
        if vname in EXPECT or vname == "cfb":
            return False
    return True
