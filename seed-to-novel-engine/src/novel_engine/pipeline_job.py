"""Run A then B as one durable Docker job; waiting never requires a model call."""

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

from .util import EngineError, atomic_write, digest, dumps, load_json, project_lock, utc_now


def parser():
    result = argparse.ArgumentParser(description="One Docker-owned StoryEngine A+B job")
    result.add_argument("--job-root", type=Path, required=True)
    result.add_argument("--novel-project", type=Path, required=True)
    result.add_argument("--visual-project", type=Path, required=True)
    result.add_argument("--seed-file", type=Path, required=True)
    result.add_argument("--duration", choices=("30m", "1h", "3h", "4h", "10h"), required=True)
    result.add_argument("--genres", default="Tình thân,Chữa lành")
    result.add_argument("--lang", default="vi")
    result.add_argument("--visual-plugin", type=Path, default=Path("/opt/novel-marketplace/plugins/story-to-manhua"))
    result.add_argument("--resume", action="store_true")
    result.add_argument("--visual-plan-only", action="store_true")
    result.add_argument("--max-shots", type=int, help="Only for an explicitly requested cumulative image sample")
    return result


def execute(command, log_path):
    """Consume flushed native output in code until exit; no execution deadline."""
    with log_path.open("a", encoding="utf-8") as log:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                   encoding="utf-8", errors="replace", bufsize=1, start_new_session=os.name != "nt")
        try:
            for line in process.stdout:
                log.write(line)
                log.flush()
                print(line, end="", flush=True)
            return process.wait()
        except BaseException:
            if os.name == "nt":
                process.terminate()
            else:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            process.wait()
            raise


def child_failure(stage, target, code):
    """Preserve the child's domain failure instead of prescribing a blind retry."""
    failure = None
    if stage == "B" and (target / "state.json").is_file():
        wrapper = load_json(target / "state.json")
        failure = wrapper.get("data", {}).get("last_error")
    elif stage == "A" and (target / "output/interruption_report.json").is_file():
        report = load_json(target / "output/interruption_report.json")
        failure = {"code": report.get("code"), "message": report.get("error"), "details": report.get("details")}
    details = {"stage": stage, "exit_code": code, "child_error": failure}
    transient = {"UPSTREAM_TIMEOUT", "UPSTREAM_NETWORK", "UPSTREAM_UNAVAILABLE", "RATE_LIMIT"}
    details["automatic_resume"] = bool(failure and failure.get("code") in transient
                                        and (failure.get("details") or {}).get("automatic_resume") is not False)
    blocked = not details["automatic_resume"]
    message = (f"Stage {stage} exited {code}; checkpoints preserved; " +
               ("the child requires a plan/input/protocol correction before resuming" if blocked else
                "resume this job after addressing the reported child error"))
    failure = EngineError("PIPELINE_STAGE", message)
    failure.details = details
    return failure


def run_job(args, execute_step=execute):
    root, novel, visual = (p.resolve() for p in (args.job_root, args.novel_project, args.visual_project))
    seed = args.seed_file.resolve()
    plugin = args.visual_plugin.resolve()
    if len({root, novel, visual}) != 3 or any(a in b.parents for a in (root, novel, visual) for b in (root, novel, visual) if a != b):
        raise EngineError("INPUT", "Job, novel and illustration directories must be separate")
    if args.max_shots is not None and args.max_shots < 1:
        raise EngineError("INPUT", "Sample shot count must be positive")
    script = plugin / "scripts/illustrate.py"
    manifest = load_json(plugin / "plugin.json")
    if manifest.get("name") != "story-to-manhua" or not script.is_file():
        raise EngineError("INPUT", "Provide the verified Visual plugin directory")
    inputs = {"novel_project": str(novel), "visual_project": str(visual), "seed_file": str(seed),
              "seed_sha256": digest(seed.read_bytes()), "duration": args.duration, "genres": args.genres,
              "language": args.lang, "visual_plan_only": args.visual_plan_only, "max_shots": args.max_shots}
    root.mkdir(parents=True, exist_ok=True)
    with project_lock(root):
        path = root / "job.json"
        if path.exists():
            state = load_json(path)
            if state["inputs"] != inputs:
                raise EngineError("JOB_INPUT_CHANGED", "Resume must preserve this job's source and requested output")
            if not args.resume:
                raise EngineError("JOB_EXISTS", "Use --resume for the same A+B job")
            if state["phase"] == "COMPLETED":
                return state
        else:
            if novel.exists() or visual.exists():
                raise EngineError("PROJECT_EXISTS", "A new job must use new project directories")
            state = {"inputs": inputs, "started_at": utc_now(), "phase": "INITIALIZED", "stages": {}, "process_runs": []}
        current = {"started_at": utc_now()}
        state["process_runs"].append(current)
        started = time.monotonic()

        def persist():
            state["updated_at"] = utc_now()
            atomic_write(path, dumps(state))

        try:
            persist()
            own = Path(__file__).resolve().parents[2]
            for stage, target in (("A", novel), ("B", visual)):
                prior = state["stages"].get(stage, {})
                if prior.get("status") == "completed":
                    if stage == "A":
                        verify_script(novel, prior.get("script_sha256"))
                    continue
                if stage == "A":
                    command = [sys.executable, str(own / "scripts/engine.py"), "resume" if target.exists() else "run",
                               "--project", str(novel)]
                    if not target.exists():
                        command += ["--seed-file", str(seed), "--duration", args.duration, "--lang", args.lang,
                                    "--genres", args.genres, "--max-repairs", "2", "--final-revision-budget", "2"]
                else:
                    verify_script(novel, state["stages"]["A"]["script_sha256"])
                    command = [sys.executable, str(script), "resume" if target.exists() else "run", "--project", str(visual)]
                    if not target.exists():
                        command += ["--novel-project", str(novel), "--lang", args.lang]
                    if args.max_shots is not None:
                        command += ["--max-shots", str(args.max_shots)]
                    if args.visual_plan_only:
                        # init performs no AI/GPU work; plan uses text AI only.
                        if not target.exists():
                            init_command = [*command]
                            init_command[2] = "init"
                            init_command = init_command[:init_command.index("--max-shots")] if "--max-shots" in init_command else init_command
                            code = execute_step(init_command, root / "B.log")
                            if code:
                                raise EngineError("PIPELINE_STAGE", f"Visual initialization failed with exit {code}")
                        command = [sys.executable, str(script), "plan", "--project", str(visual)]
                record = {"status": "running", "started_at": utc_now(), "command": command}
                state["stages"][stage] = record
                state["phase"] = "RUNNING_" + stage
                persist()
                print(dumps({"event": "stage_started", "stage": stage, "project": str(target)}), flush=True)
                code = execute_step(command, root / f"{stage}.log")
                record.update(exit_code=code, finished_at=utc_now())
                if code:
                    record["status"] = "interrupted"
                    failure = child_failure(stage, target, code)
                    record["failure"] = failure.details
                    raise failure
                if stage == "A":
                    record["script_sha256"] = verify_script(novel)
                else:
                    output = load_json(visual / "output/video_manifest.json")
                    if output.get("source_sha256") != state["stages"]["A"]["script_sha256"]:
                        raise EngineError("SOURCE_MISMATCH", "B output does not match A's exact final script")
                    record["result_phase"] = output.get("phase")
                record["status"] = "completed"
                persist()
            state["phase"] = "COMPLETED"
            state.pop("error", None)
        except BaseException as error:
            paused = isinstance(error, KeyboardInterrupt) or getattr(error, "code", "") == "PAUSED"
            state.update(phase="PAUSED" if paused else "INTERRUPTED",
                         error={"code": "PAUSED" if paused else getattr(error, "code", type(error).__name__),
                                "message": str(error), "details": getattr(error, "details", None)})
            raise
        finally:
            current.update(finished_at=utc_now(), execution_seconds=round(time.monotonic() - started, 3))
            state["execution_seconds"] = round(sum(r.get("execution_seconds", 0) for r in state["process_runs"]), 3)
            persist()
        return state


def verify_script(novel, expected=None):
    manifest = load_json(novel / "output/audio_manifest.json")
    actual = digest((novel / "output/full_novel_audio.txt").read_bytes())
    if (not manifest.get("complete") or not manifest.get("script_complete")
            or actual != manifest.get("audio_text_sha256") or (expected and expected != actual)):
        raise EngineError("SOURCE_MISMATCH", "A must export a complete, hash-bound spoken script before B")
    return actual


def main():
    try:
        if sys.platform != "linux" or os.getuid() != 1000 or os.environ.get("CODEX_HOME") != "/home/node/.codex":
            raise EngineError("ISOLATED_RUNTIME", "Run this job inside the user's Codex Docker as node with its existing CODEX_HOME")
        state = run_job(parser().parse_args())
        print(json.dumps(state, ensure_ascii=False), flush=True)
        return 0
    except KeyboardInterrupt:
        print(dumps({"error": "PAUSED", "message": "Job interrupted; resume the same job with its existing checkpoints"}), file=sys.stderr)
        return 130
    except (EngineError, OSError, ValueError) as error:
        print(dumps({"error": getattr(error, "code", type(error).__name__), "message": str(error),
                     "details": getattr(error, "details", None)}), file=sys.stderr)
        return 1
