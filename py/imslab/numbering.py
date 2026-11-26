"""Numbering plan of the lab from /etc/lab.env: which network a number belongs to."""
import os

ENV = os.environ


def operators():
    return ENV.get("OPERATORS", "").split()


def operator_var(op, name):
    return ENV.get(f"{op.upper()}_{name}", "")


def _in(number, prefix):
    return bool(prefix) and number.startswith(prefix) and len(number) == len(prefix) + 2


def classify(number):
    """(kind, operator) of a number: ("ims", op) a 5G subscriber, ("cs", op) a circuit-switched subscriber of op,
    ("svc", op) a service number of op (its service platforms, behind its LBIMP), ("pstn", None) a fixed-line number
    of the PSTN, ("provider", None) a subscriber of the other service provider, (None, None) unknown."""
    for op in operators():
        if _in(number, operator_var(op, "MSISDN_PREFIX")):
            return "ims", op
        if _in(number, operator_var(op, "CS_MSISDN_PREFIX")):
            return "cs", op
        if _in(number, operator_var(op, "SVC_PREFIX")):
            return "svc", op
    if _in(number, ENV.get("PSTN_PREFIX", "")):
        return "pstn", None
    if _in(number, ENV.get("PROVIDER_PREFIX", "")):
        return "provider", None
    return None, None
