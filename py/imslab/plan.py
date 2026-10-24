"""Plan of the run for the user agents: when the generator publishes a run (/shared/control/run), the entries of
/shared/runs/<run>/plan/<device>.json are scheduled on the endpoints of the device (imslab.ua.Endpoint)."""
import json
import os

from .runlog import current_run


class PlanWatcher:
    def __init__(self, loop, eps, log, device):
        self.loop, self.eps, self.log, self.device = loop, eps, log, device
        self.run = None                  # (name, publication) of the run whose plan is loaded
        self.loop.call_later(1, self.check)

    def check(self):
        current = current_run()
        run = current[0]
        if run and current != self.run:
            path = f"/shared/runs/{run}/plan/{self.device}.json"
            if os.path.exists(path):
                self.run = current
                try:
                    entries = json.load(open(path))
                except ValueError:
                    entries = []
                n = sum(ep.load_plan(entries) for ep in self.eps)
                self.log.write("plan", run=run, entries=n)
        self.loop.call_later(1, self.check)
