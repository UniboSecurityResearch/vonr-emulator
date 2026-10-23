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
# a 5G subscriber); xop: probability that caller and callee belong to different operators; callee/caller: the
# behaviour; svc: the MMTel services of the callee ("fwd" is replaced by a third party) or of the caller ("caller_svc")
VARIANTS = {
    "basic":            {"w": 14, "kind": ("ims", "ims"), "xop": 0.5},
    "basic-no-precond": {"w": 4, "kind": ("ims", "ims"), "xop": 0.5, "caller": {"precondition": False}},
    "basic-no-100rel":  {"w": 2, "kind": ("ims", "ims"), "xop": 0.3,
                         "caller": {"precondition": False, "rel100": False}},
    "callee-hangup":    {"w": 5, "kind": ("ims", "ims"), "xop": 0.5, "hangup": "callee"},
    "busy":             {"w": 5, "kind": ("ims", "ims"), "xop": 0.5, "callee": {"answer": "busy"}},
    "decline":          {"w": 3, "kind": ("ims", "ims"), "xop": 0.5, "callee": {"answer": "decline"}},
    "cancel-ringing":   {"w": 5, "kind": ("ims", "ims"), "xop": 0.5, "callee": {"answer": "noanswer"},
                         "caller": {"cancel_after": (3, 8)}},
    "unavailable":      {"w": 2, "kind": ("ims", "ims"), "xop": 0.3, "callee": {"answer": "unavailable"}},
    "cfu":              {"w": 3, "kind": ("ims", "ims"), "xop": 0.3, "svc": {"cfu": "fwd"}},
    "cfb":              {"w": 3, "kind": ("ims", "ims"), "xop": 0.3, "svc": {"cfb": "fwd"},
                         "callee": {"answer": "busy"}},
    "cfnr":             {"w": 3, "kind": ("ims", "ims"), "xop": 0.3, "svc": {"cfnr": "fwd", "cfnr_timer": 4},
                         "callee": {"answer": "noanswer"}},
    "hold-resume":      {"w": 4, "kind": ("ims", "ims"), "xop": 0.4, "caller": {"hold": (2, 4)}, "talk": (6, 9)},
    "dtmf":             {"w": 2, "kind": ("ims", "ims"), "xop": 0.3, "caller": {"dtmf": 2}},
    "session-refresh":  {"w": 2, "kind": ("ims", "ims"), "xop": 0.3, "caller": {"update": 2}},
    "oir":              {"w": 3, "kind": ("ims", "ims"), "xop": 0.5, "caller": {"anonymous": True}},
    "acr-rejected":     {"w": 2, "kind": ("ims", "ims"), "xop": 0.3, "caller": {"anonymous": True},
                         "svc": {"acr": True}},
    "baoc":             {"w": 2, "kind": ("ims", "ims"), "xop": 0.3, "caller_svc": {"baoc": True}},
    "baoc-announcement": {"w": 1, "kind": ("ims", "ims"), "xop": 0.0, "caller_svc": {"baoc": True, "announce": True}},
    "baic":             {"w": 2, "kind": ("ims", "ims"), "xop": 0.3, "svc": {"baic": True}},
    "to-pstn":          {"w": 6, "kind": ("ims", "pstn"), "xop": 0.0},
    "from-pstn":        {"w": 5, "kind": ("pstn", "ims"), "xop": 0.0},
    "to-cs":            {"w": 4, "kind": ("ims", "cs"), "xop": 0.4},
    "from-cs":          {"w": 4, "kind": ("cs", "ims"), "xop": 0.0},
    "cs-to-pstn":       {"w": 1, "kind": ("cs", "pstn"), "xop": 0.0},
    # rare in the operational traces: an emergency session now and then
    "emergency":        {"w": 1, "kind": ("ims", "psap"), "xop": 0.0},
    # not in the default mix (w 0): ad hoc conferences with the focus of the BCCAS, only with --only conference
    "conference":       {"w": 0, "kind": ("ims", "conf"), "xop": 0.5, "talk": (6, 9)},
    "pstn-to-cs":       {"w": 1, "kind": ("pstn", "cs"), "xop": 0.0},
}

# Anomalies. where: "nf" a fault of a Python network function (faults.json: role of the device, type and
# parameters), "ue" a fault of the caller ("caller") or of the callee ("callee") equipment, "net" netem on the
# interfaces of a network function for the window of the call. roles: the network functions the call must cross
# (by its variant) for the anomaly to make sense.
ANOMALIES = {
    "mtas-500":          {"w": 5, "where": "nf", "role": "mtas", "fault": {"type": "reply", "code": 500}},
    "mtas-503":          {"w": 3, "where": "nf", "role": "mtas", "fault": {"type": "reply", "code": 503,
                                                                           "retry_after": 30}},
    "mtas-no-answer":    {"w": 4, "where": "nf", "role": "mtas", "fault": {"type": "drop"}},
    "mtas-slow":         {"w": 2, "where": "nf", "role": "mtas", "fault": {"type": "delay", "delay": 3}},
    "mtas-lost-ack":     {"w": 2, "where": "nf", "role": "mtas", "fault": {"type": "filter", "method": "ACK"}},
    "mtas-lost-bye":     {"w": 2, "where": "nf", "role": "mtas", "fault": {"type": "filter", "method": "BYE"}},
    "asli-no-answer":    {"w": 3, "where": "nf", "role": "asli", "fault": {"type": "drop"}},
    "asli-wrong-code":   {"w": 2, "where": "nf", "role": "asli", "fault": {"type": "reply", "code": 404}},
    "gtw-503":           {"w": 3, "where": "nf", "role": "gtw", "fault": {"type": "reply", "code": 503},
                          "variants": ("to-pstn", "from-pstn", "cs-to-pstn", "pstn-to-cs")},
    "gtw-no-answer":     {"w": 2, "where": "nf", "role": "gtw", "fault": {"type": "drop"},
                          "variants": ("to-pstn", "cs-to-pstn")},
    "msc-500":           {"w": 2, "where": "nf", "role": "msc", "fault": {"type": "reply", "code": 500},
                          "variants": ("to-cs", "pstn-to-cs")},
    "ue-no-ack":         {"w": 3, "where": "ue", "side": "caller", "ua_fault": {"no_ack": True}},
    "ue-no-prack":       {"w": 3, "where": "ue", "side": "caller", "ua_fault": {"no_prack": True}},
    "ue-wrong-rack":     {"w": 2, "where": "ue", "side": "caller", "ua_fault": {"wrong_rack": True}},
    "ue-no-update":      {"w": 2, "where": "ue", "side": "caller", "ua_fault": {"no_update": True}},
    "ue-double-bye":     {"w": 2, "where": "ue", "side": "caller", "ua_fault": {"double_bye": True}},
    "ue-bye-before-ack": {"w": 2, "where": "ue", "side": "caller", "ua_fault": {"bye_before_ack": True}},
    "ue-malformed-sdp":  {"w": 2, "where": "ue", "side": "caller", "ua_fault": {"malformed_sdp": True}},
    "ue-cancel-race":    {"w": 2, "where": "ue", "side": "caller", "ua_fault": {"cancel_after_answer": True}},
    "ue-no-bye-answer":  {"w": 2, "where": "ue", "side": "callee", "ua_fault": {"no_bye_response": True}},
    "ue-no-prack-answer": {"w": 2, "where": "ue", "side": "callee", "ua_fault": {"no_answer_prack": True}},
    "ibcf-403":          {"w": 3, "where": "nf", "role": "ibcf", "fault": {"type": "reply", "code": 403,
                                                                           "reason": "Forbidden - interconnection policy"},
                          "xop_only": True},
    "ibcf-no-answer":    {"w": 2, "where": "nf", "role": "ibcf", "fault": {"type": "drop"}, "xop_only": True},
    "scscf-loss":        {"w": 3, "where": "net", "role": "scscf", "netem": "loss 40%"},
    "icscf-delay":       {"w": 2, "where": "net", "role": "icscf", "netem": "delay 1800ms 200ms"},
    "pcscf-loss":        {"w": 2, "where": "net", "role": "pcscf", "netem": "loss 40%"},
    "ibcf-loss":         {"w": 2, "where": "net", "role": "ibcf", "netem": "loss 50%", "xop_only": True},
}

# variants whose call does not reach the callee's network functions (rejected at the originating side)
ORIG_ONLY = {"baoc", "baoc-announcement"}
