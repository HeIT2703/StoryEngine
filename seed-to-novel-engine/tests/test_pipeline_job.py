"""A+B process coordination must preserve checkpoints without asking an LLM to wait."""

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from novel_engine.pipeline_job import parser, run_job
from novel_engine.util import EngineError, digest


def fixture(tmp_path):
    seed = tmp_path / "seed.txt"
    seed.write_text("A family reunites.", encoding="utf-8")
    visual = tmp_path / "plugin"
    (visual / "scripts").mkdir(parents=True)
    (visual / "scripts/illustrate.py").write_text("", encoding="utf-8")
    (visual / "plugin.json").write_text(json.dumps({"name": "story-to-manhua", "version": "fixture"}))
    args = parser().parse_args(["--job-root", str(tmp_path / "job"), "--novel-project", str(tmp_path / "novel"),
                               "--visual-project", str(tmp_path / "images"), "--seed-file", str(seed),
                               "--visual-plugin", str(visual), "--duration", "30m"])
    return args


def complete_a(path):
    out = path / "output"
    out.mkdir(parents=True, exist_ok=True)
    raw = b"A complete spoken script."
    (out / "full_novel_audio.txt").write_bytes(raw)
    (out / "audio_manifest.json").write_text(json.dumps({"complete": True, "script_complete": True,
                                                         "audio_text_sha256": digest(raw)}))
    return digest(raw)


def test_runner_sequences_A_B_with_the_actual_novel_path_and_no_observer_model(tmp_path):
    args, calls = fixture(tmp_path), []

    def execute(command, log):
        calls.append(command)
        if len(calls) == 1:
            complete_a(args.novel_project)
        else:
            assert command[command.index("--novel-project") + 1] == str(args.novel_project.resolve())
            out = args.visual_project / "output"
            out.mkdir(parents=True)
            sha = digest((args.novel_project / "output/full_novel_audio.txt").read_bytes())
            (out / "video_manifest.json").write_text(json.dumps({"source_sha256": sha, "phase": "COMPLETED_UNREVIEWED"}))
        return 0

    result = run_job(args, execute)
    assert result["phase"] == "COMPLETED" and len(calls) == 2
    assert all(Path(command[1]).suffix == ".py" for command in calls)
    assert result["stages"]["B"]["result_phase"] == "COMPLETED_UNREVIEWED"
    args.resume = True
    assert run_job(args, execute)["phase"] == "COMPLETED" and len(calls) == 2


def test_failed_B_resumes_itself_without_rewriting_A_or_resetting_its_budgets(tmp_path):
    args, commands = fixture(tmp_path), []
    count = 0

    def execute(command, log):
        nonlocal count
        commands.append(command)
        count += 1
        if count == 1:
            complete_a(args.novel_project)
            return 0
        if count == 2:
            args.visual_project.mkdir()
            return 1
        assert command[2] == "resume"
        out = args.visual_project / "output"
        out.mkdir()
        sha = digest((args.novel_project / "output/full_novel_audio.txt").read_bytes())
        (out / "video_manifest.json").write_text(json.dumps({"source_sha256": sha, "phase": "COMPLETED_UNREVIEWED"}))
        return 0

    with pytest.raises(EngineError, match="Stage B"):
        run_job(args, execute)
    args.resume = True
    state = run_job(args, execute)
    assert state["phase"] == "COMPLETED" and len(commands) == 3
    assert len(state["process_runs"]) == 2


def test_changed_A_source_cannot_be_silently_reused_for_B(tmp_path):
    args = fixture(tmp_path)

    def failed_b(command, log):
        if command[1].endswith("engine.py"):
            complete_a(args.novel_project)
            return 0
        return 1

    with pytest.raises(EngineError):
        run_job(args, failed_b)
    (args.novel_project / "output/full_novel_audio.txt").write_text("Changed", encoding="utf-8")
    args.resume = True
    with pytest.raises(EngineError, match="hash-bound"):
        run_job(args, failed_b)


def test_explicit_interrupt_records_pause_without_fabricating_a_completed_stage(tmp_path):
    args = fixture(tmp_path)

    def interrupt(command, log):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run_job(args, interrupt)
    state = json.loads((args.job_root / "job.json").read_text())
    assert state["phase"] == "PAUSED" and state["error"]["code"] == "PAUSED"
    assert state["stages"]["A"]["status"] == "running"
    assert "B" not in state["stages"]


def test_blocked_storyboard_reports_the_child_cause_without_prescribing_blind_resume(tmp_path):
    args = fixture(tmp_path)
    child = {"code": "STORYBOARD_BLOCKED", "message": "Single source unit still invalid",
             "details": {"automatic_resume": False, "source_task": {"source_start": 725, "source_end": 725}}}

    def execute(command, log):
        if command[1].endswith("engine.py"):
            complete_a(args.novel_project)
            return 0
        args.visual_project.mkdir()
        (args.visual_project / "state.json").write_text(json.dumps({"data": {"last_error": child}}))
        return 1

    with pytest.raises(EngineError) as failure:
        run_job(args, execute)
    assert failure.value.details["child_error"] == child
    assert failure.value.details["automatic_resume"] is False
    state = json.loads((args.job_root / "job.json").read_text())
    assert state["stages"]["B"]["failure"]["child_error"] == child
    assert state["stages"]["A"]["status"] == "completed"
