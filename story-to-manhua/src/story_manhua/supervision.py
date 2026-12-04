"""Wait for recoverable services and resume the same project, without request deadlines."""

import asyncio
import time
import uuid

from .engine import load, save
from .recovery import TRANSIENT
from .util import EngineError, project_lock, utc_now


async def run(project, execute, *, sleep=None, progress=print):
    root = project.root / "supervision"
    root.mkdir(parents=True, exist_ok=True)
    pause_for = sleep or asyncio.sleep
    with project_lock(root):
        prior_path = root / "status.json"
        if prior_path.exists():
            prior = load(prior_path)
            if prior.get("status") == "RUNNING" and prior.get("id"):
                prior.update(status="INTERRUPTED", elapsed_seconds=None, recovered_on_resume=True)
                save(root / "attempts" / (prior["id"] + ".json"), prior)
        retry = 0
        while True:
            if (project.root / "STOP").exists():
                paused(project, root)
                raise EngineError("PAUSED", "User pause retained; supervisor will not resume it")
            identifier = uuid.uuid4().hex
            record = {"id": identifier, "started_at": utc_now(), "status": "RUNNING"}
            path = root / "attempts" / (identifier + ".json")
            save(path, record)
            save(root / "status.json", record)
            started = time.monotonic()
            try:
                result = await execute()
                if result.get("phase", "").startswith("COMPLETED") and (result.get("shots_missing", 0) or result.get("character_variants_missing", 0)):
                    raise EngineError("VISUAL_INCOMPLETE", "The engine returned with missing assets; not a completed production",
                                      {"automatic_resume": False, "result": result})
            except EngineError as error:
                record.update(error={"code": error.code, "message": str(error), "details": error.details},
                              elapsed_seconds=round(time.monotonic() - started, 3), finished_at=utc_now())
                if error.code not in TRANSIENT or (error.details or {}).get("automatic_resume") is False:
                    record["status"] = "PAUSED" if error.code == "PAUSED" else "NEEDS_ATTENTION"
                    save(path, record)
                    save(root / "status.json", record)
                    if error.code == "PAUSED":
                        paused(project, root)
                    raise
                waiting = "WAITING_MCP" if error.code.startswith("MCP_") else "WAITING_PROVIDER"
                delay = min(30, 5 * 2 ** min(retry, 3))
                record.update(status=waiting, retry_index=retry, wait_seconds=delay)
                save(path, record)
                save(root / "status.json", record)
                with project_lock(project.root):
                    _, _, state = project.read()
                    state.update(phase=waiting, last_error=record["error"])
                    project.write(state)
                progress(f"[supervisor] {waiting}: {error.code}; retrying the saved unfinished task in {delay}s")
                remaining = delay
                while remaining:
                    if (project.root / "STOP").exists():
                        paused(project, root)
                        raise EngineError("PAUSED", "Pause requested while waiting for the service") from error
                    step = min(1, remaining)
                    await pause_for(step)
                    remaining -= step
                retry += 1
            else:
                complete = result.get("phase") in {"COMPLETED", "COMPLETED_UNREVIEWED", "PLANNED"}
                record.update(status="COMPLETED" if complete else "PREVIEW_COMPLETE", elapsed_seconds=round(time.monotonic() - started, 3),
                              finished_at=utc_now(), result_phase=result.get("phase"))
                save(path, record)
                save(root / "status.json", record)
                return result


def paused(project, root):
    save(root / "status.json", {"status": "PAUSED", "updated_at": utc_now()})
    with project_lock(project.root):
        _, _, state = project.read()
        state["phase"] = "PAUSED"
        project.write(state)
