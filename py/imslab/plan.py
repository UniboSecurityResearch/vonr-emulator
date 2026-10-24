"""Plan of the run for the user agents: when the generator publishes a run (/shared/control/run), the entries of
/shared/runs/<run>/plan/<device>.json are scheduled on the endpoints of the device (imslab.ua.Endpoint)."""
import json
import os


class PlanWatcher:
    def __init__(self, loop, eps, log, device):
        self.loop, self.eps, self.log, self.device = loop, eps, log, device
        self.run = None
        self.loop.call_later(1, self.check)

    def check(self):
        try:
            run = open("/shared/control/run").read().strip()
        except OSError:
            run = ""
        if run and run != self.run:
            path = f"/shared/runs/{run}/plan/{self.device}.json"
            if os.path.exists(path):
                self.run = run
                try:
                    entries = json.load(open(path))
                except ValueError:
                    entries = []
                n = sum(ep.load_plan(entries) for ep in self.eps)
                self.log.write("plan", run=run, entries=n)
        self.loop.call_later(1, self.check)
