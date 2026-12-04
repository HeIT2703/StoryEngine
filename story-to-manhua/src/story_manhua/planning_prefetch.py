"""Prepare the next partition from the accepted prefix while the current wave runs."""

import asyncio
from copy import deepcopy

from .util import digest, dumps

POLICY = "reviewed_prefix_prefetch_v1"
EARLY_POLICY = "reviewed_prefix_prefetch_v2"


def enabled(config):
    return config.get("planning_prefetch_policy") in {POLICY, EARLY_POLICY}


def folder(root, prefix):
    return root / "scene-plans/prefetch" / digest(dumps(prefix))


class Planner:
    def __init__(self, owner, units):
        self.owner, self.units, self.task = owner, units, None
        self.prefix_sha = None

    def consider(self, workers, *, reserve_slot=False):
        from .engine import Engine, Project
        from .partition_plan import extend, partitions

        policy = self.owner.config.get("planning_prefetch_policy")
        if self.task or not enabled(self.owner.config) or workers.failures or self.owner.cancelled():
            return
        if reserve_slot:
            if policy != EARLY_POLICY or workers.count < 2 or not workers.jobs:
                return
        elif workers.cursor < len(workers.jobs) or len(workers.active) >= workers.count:
            return
        prefix = self.owner.state.get("scene_plan", {"scenes": []})
        frontier = prefix["scenes"][-1]["source_end"] if prefix["scenes"] else 0
        part = next((p for p in partitions(self.units, self.owner.config) if p["units"][-1]["id"] > frontier), None)
        if part is None:
            return
        # This isolated planner may write only its input-bound receipts and call
        # ledger. It cannot mutate the active source plan, assets or snapshots.
        shadow = Engine(Project(self.owner.project.root), None, client=self.owner.client, progress=self.owner.progress)
        shadow.config, shadow.source = deepcopy(self.owner.config), self.owner.source
        shadow.state = {key: deepcopy(self.owner.state[key]) for key in
                        ("config_sha256", "bible", "scene_plan", "text_model_profile_override",
                         "text_network_retry_override") if key in self.owner.state}

        def planning_status(phase=None, **kwargs):
            if phase:
                shadow.state["phase"] = phase

        shadow.persist = planning_status
        self.prefix_sha = digest(dumps(prefix))
        occupies_worker_slot = reserve_slot and len(workers.jobs) >= workers.count
        summary = {"policy": policy, "status": "RUNNING", "partition_id": part["id"],
                   "source_start": part["units"][0]["id"], "source_end": part["units"][-1]["id"],
                   "prefix_sha256": self.prefix_sha, "uses_released_text_slot": not occupies_worker_slot,
                   "uses_reserved_text_slot": occupies_worker_slot}
        self.owner.state["planning_prefetch"] = summary
        when = "while current text and images run" if reserve_slot else "while current images drain"
        self.owner.progress(f"[plan_prefetch] preparing {part['id']} {when}")
        self.task = asyncio.create_task(extend(shadow, self.units, receipt_directory=folder(self.owner.project.root, prefix)))
        return self.task if occupies_worker_slot else None

    async def finish(self):
        if self.task is None:
            return
        result = (await asyncio.gather(self.task, return_exceptions=True))[0]
        summary = self.owner.state["planning_prefetch"]
        prefix = self.owner.state.get("scene_plan", {"scenes": []})
        matching = digest(dumps(prefix)) == self.prefix_sha
        if isinstance(result, BaseException):
            summary.update(status="FAILED" if matching else "STALE_NOT_APPLIED",
                           error={"code": getattr(result, "code", type(result).__name__), "message": str(result)})
            self.owner.progress(f"[plan_prefetch] receipt retained; dependent planning will reconcile {summary['partition_id']}")
        else:
            summary["status"] = "PREPARED" if matching else "STALE_NOT_APPLIED"
        self.task = None
