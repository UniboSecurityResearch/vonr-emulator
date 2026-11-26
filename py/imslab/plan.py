"""Plan of the run for the user agents: when the generator publishes a run (/shared/control/run), the entries of
/shared/runs/<run>/plan/<device>.json are scheduled on the endpoints of the device (imslab.ua.Endpoint); when the run
is over or interrupted (another run, or none), what is left of its plan is dropped."""
import json
import os

from .runlog import current_run


class PlanWatcher:
    def __init__(self, loop, eps, log, device):
        self.loop, self.eps, self.log, self.device = loop, eps, log, device
        self.run = None                  # (name, publication) of the run whose plan is loaded
        self.loaded = None               # name of the run whose entries are scheduled
        self.loop.call_later(1, self.check)

    def check(self):
        current = current_run()
        run = current[0]
        if current != self.run:
            if self.loaded:
                n = sum(ep.drop_plan() for ep in self.eps)
                if n:
                    self.log.write("plan_dropped", run=self.loaded, entries=n)
                self.loaded = None
            path = f"/shared/runs/{run}/plan/{self.device}.json"
            if not run:
                self.run = current
            elif os.path.exists(path):
                self.run = current
                try:
                    entries = json.load(open(path))
                except ValueError:
                    entries = []
                n = sum(ep.load_plan(entries) for ep in self.eps)
                self.loaded = run
                self.log.write("plan", run=run, entries=n)
        self.loop.call_later(1, self.check)
