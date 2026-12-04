"""Render validated text results as ready; adopt assets only at ordered commit."""

import asyncio
from copy import deepcopy

from .util import EngineError, digest, dumps

POLICY = "source_bound_render_staging_v1"


def identity(engine, shots, plan=None):
    from .coherent_cast import COMPILE_POLICY
    from .pipeline import scene_for

    rows = [{k: v for k, v in s.items() if k != "prompt_author_call"} for s in shots]
    source_plan = engine.state["scene_plan"] if plan is None else plan
    scenes = {scene_for(source_plan, s["source_start"])["scene_id"]:
              scene_for(source_plan, s["source_start"]) for s in shots}
    return digest(dumps({"policy": POLICY, "rows": rows, "scenes": scenes,
                         "config": engine.state["config_sha256"], "bible": engine.state["bible"],
                         "prompt_compiler": COMPILE_POLICY,
                         "conditioning_policy": "cpu_identity_reference_v3"}))


class ReadyRenderer:
    """One GPU owner, immutable source-bound asset keys, no worker state writes."""

    def __init__(self, engine):
        self.engine, self.queue, self.results = engine, asyncio.Queue(), {}
        self.render_lock = asyncio.Lock()
        self.active, self.error, self.stopping = None, None, False
        self.holds, self.held_batches = [], set()
        self.task = asyncio.create_task(self.work())

    def submit(self, key, result):
        if key in self.results:
            return
        future = asyncio.get_running_loop().create_future()
        self.results[key] = future
        if self.stopping:
            future.cancel()
        else:
            self.queue.put_nowait((key, deepcopy(result[0]), deepcopy(self.engine.state["scene_plan"])))

    def hold_ranges(self, ranges, cause):
        if ranges:
            self.holds.append((ranges, cause))

    def held(self, shots):
        return next((cause for ranges, cause in self.holds
                     if any(s["source_start"] <= end and s["source_end"] >= start
                            for s in shots for start, end in ranges)), None)

    async def work(self):
        while True:
            job = await self.queue.get()
            if job is None:
                return
            key, shots, plan = job
            future = self.results[key]
            if self.stopping:
                future.cancel()
                continue
            self.active = key
            try:
                cause = self.held(shots)
                if cause:
                    self.held_batches.add(key)
                    future.set_exception(cause)
                    continue
                fingerprint = identity(self.engine, shots, plan)
                assets = [f"staged_{fingerprint[:32]}_{n}" for n in range(1, len(shots) + 1)]
                record = {"policy": POLICY, "fingerprint": fingerprint, "asset_keys": assets,
                          "source_range": [shots[0]["source_start"], shots[-1]["source_end"]], "status": "rendering"}
                async with self.render_lock:
                    if self.stopping:
                        future.cancel()
                        continue
                    cause = self.held(shots)
                    if cause:
                        self.held_batches.add(key)
                        future.set_exception(cause)
                        continue
                    self.engine.state.setdefault("render_staging", {})[key] = record
                    self.engine.progress(f"[render_staging] rendering ready batch {key} before ordered commit")
                    await self.engine.render(final=False, prepared_shots=shots, prepared_keys=assets, prepared_plan=plan)
                record["status"] = "rendered" if all(self.engine.reusable_asset(a) for a in assets) else "partial"
                self.engine.project.write(self.engine.state)
                if not future.done():
                    future.set_result(record)
            except BaseException as error:
                self.error = error
                self.stopping = True
                if not future.done():
                    future.set_exception(error)
                for other in self.results.values():
                    if not other.done():
                        other.set_exception(error)
            finally:
                self.active = None

    async def take(self, key, result):
        if self.error:
            raise self.error
        cause = self.held(result[0])
        if cause:
            self.held_batches.add(key)
            raise cause
        self.submit(key, result)
        record = await asyncio.shield(self.results[key])
        # A later text worker can challenge this scene while its render is in flight.
        cause = self.held(result[0])
        if cause:
            self.held_batches.add(key)
            raise cause
        return record

    async def render_existing(self, max_shots=None):
        # A resumed prefix can contain an unfinished image. It shares the same
        # GPU owner with ready batches while independent text work continues.
        async with self.render_lock:
            await self.engine.render(max_shots, final=False)

    def adopt(self, key, shots, first_shot, record):
        if record["fingerprint"] != identity(self.engine, shots):
            raise EngineError("CORRUPT", "Staged images do not match the source-bound board being committed")
        assets = self.engine.state["assets"]
        for offset, staged in enumerate(record["asset_keys"]):
            target = f"shot_{first_shot + offset:05d}"
            if target in assets:
                raise EngineError("CORRUPT", "Ordered image slot already exists; refusing to relink a frame",
                                  {"batch": key, "target": target})
            if staged not in assets:
                raise EngineError("CORRUPT", "Staged asset receipt is missing", {"batch": key, "asset": staged})
        for offset, staged in enumerate(record["asset_keys"]):
            assets[f"shot_{first_shot + offset:05d}"] = assets.pop(staged)
        record.update(status="committed", first_shot=first_shot)
        # The caller checkpoints this alias move and its board together. Image
        # paths/request IDs stay unchanged, so no copying or second generation.

    def stop_dispatch(self, error=None):
        self.stopping = True
        if error is not None:
            self.error = error
            for key, future in self.results.items():
                if key != self.active and not future.done():
                    future.set_exception(error)

    async def close(self, *, drain=False):
        if not drain:
            self.stopping = True
        self.queue.put_nowait(None)
        await self.task  # finish an already-dispatched image; never kill/reissue it
        for future in self.results.values():
            if future.done() and not future.cancelled():
                future.exception()

    def snapshot(self):
        return {"policy": POLICY, "active_batch": self.active,
                "held_batches": sorted(self.held_batches, key=int),
                "held_source_ranges": sorted({tuple(span) for ranges, _ in self.holds for span in ranges}),
                "queued_batches": self.queue.qsize(),
                "uncommitted_assets": sum(k.startswith("staged_") for k in self.engine.state["assets"])}
