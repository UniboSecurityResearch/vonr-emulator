"""Start of the Python network functions of the lab: event log, faults, event loop."""
import json
import os
import signal
import sys

from . import faults, runlog
from . import sip as s

CONTROL = "/shared/control"


def control(name, default=None):
    """A JSON file of /shared/control written by the generator (e.g. mmtel.json), or default."""
    try:
        return json.load(open(os.path.join(CONTROL, name)))
    except (OSError, ValueError):
        return default


def run(cls, ip_var, port=5060, **kw):
    device = os.uname().nodename
    log = runlog.Log(device)
    loop = s.Loop()
    app = cls(loop, os.environ[ip_var], port, log=log, faults=faults.Faults(device, log), **kw)
    signal.signal(signal.SIGTERM, lambda *a: sys.exit(0))
    print(f"[{device}] {cls.__name__} on {os.environ[ip_var]}:{port}", flush=True)
    loop.run()
    return app
