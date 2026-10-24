"""Numbering plan of the lab from /etc/lab.env: which network a number belongs to."""
import os

ENV = os.environ


def operators():
    return ENV.get("OPERATORS", "").split()


def operator_var(op, name):
    return ENV.get(f"{op.upper()}_{name}", "")


def classify(number):
    """(kind, operator) of a number: ("ims", op) a 5G subscriber, ("cs", op) a circuit-switched subscriber of op,
    ("pstn", None) a fixed-line number of the PSTN, (None, None) unknown."""
    for op in operators():
        if number.startswith(operator_var(op, "MSISDN_PREFIX")) and len(number) == len(
                operator_var(op, "MSISDN_PREFIX")) + 2:
            return "ims", op
        if number.startswith(operator_var(op, "CS_MSISDN_PREFIX")) and len(number) == len(
                operator_var(op, "CS_MSISDN_PREFIX")) + 2:
            return "cs", op
    pre = ENV.get("PSTN_PREFIX", "")
    if pre and number.startswith(pre) and len(number) == len(pre) + 2:
        return "pstn", None
    return None, None
