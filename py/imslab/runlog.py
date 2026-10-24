"""Event log of the devices for the current run of the generator.

Every device writes JSON lines to /shared/runs/<run>/events/<device>.jsonl, where <run> is the content of
/shared/control/run (written by the generator when a run starts); without a run the events go only to
/var/log/<device>-events.jsonl. The events carry the time (t, epoch seconds), the device and a kind: the
call map of the B2BUAs (Call-IDs of the legs and ICID), the calls of the UEs, the faults applied.
"""
import json
import os
import socket
import time

CONTROL = "/shared/control"
RUNS = "/shared/runs"


def current_run():
    """(name, publication) of the run in progress, ("", None) without one. The publication (the time
    /shared/control/run was written) tells apart two runs with the same name, e.g. a run generated again."""
    path = os.path.join(CONTROL, "run")
    try:
        with open(path) as f:
            return f.read().strip(), os.stat(path).st_mtime_ns
    except OSError:
        return "", None


class Log:
    def __init__(self, device=None):
        self.device = device or socket.gethostname()
        self.run = None                  # (name, publication) of the run whose events file is open
        self.fh = None
        self.checked = 0
        self.local = open(f"/var/log/{self.device}-events.jsonl", "a", buffering=1) if os.path.isdir("/var/log") \
            else None

    def _current(self):
        now = time.time()
        if now - self.checked < 1:
            return
        self.checked = now
        current = current_run()
        if current != self.run:
            if self.fh:
                self.fh.close()
            self.fh = None
            self.run = current
            run = current[0]
            if run:
                d = os.path.join(RUNS, run, "events")
                try:
                    os.makedirs(d, exist_ok=True)
                    path = os.path.join(d, f"{self.device}.jsonl")
                    self.fh = open(path, "a", buffering=1)
                    owner = os.stat(RUNS)
                    for f in (d, path):
                        os.chown(f, owner.st_uid, owner.st_gid)   # the files stay to the user of the lab folder
                except OSError:
                    self.fh = None

    def write(self, kind, **kw):
        self._current()
        rec = {"t": round(time.time(), 6), "dev": self.device, "kind": kind}
        rec.update(kw)
        line = json.dumps(rec, separators=(",", ":"))
        for fh in (self.fh, self.local):
            if fh:
                try:
                    fh.write(line + "\n")
                except OSError:
                    pass
