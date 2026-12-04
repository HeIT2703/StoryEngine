"""Synthetic protocol fixtures, not generated fiction or a quality benchmark."""

from copy import deepcopy

from novel_engine.config import make_config


def config(editorial=False):
    value = make_config(b"Technical fixture only.", "vi", ["Fixture A", "Fixture B"], "30m")
    value["chapter_target"] = 48
    for key in ("workflow_policy", "call_policy", "force_uniform_effort", "channel_profile", "channel_history", "next_video_teaser", "release_review_policy"):
        value.pop(key, None)  # Explicitly pinned pre-4.0 protocol regression fixtures.
    value.pop("completion_policy")  # Existing regression fixtures retain their pinned strict policy.
    value["max_repairs"] = 1
    value["final_revision_budget"] = 0
    value.pop("reader_quality_policy")  # Regression fixtures retain the 3.4 policy.
    value.pop("audio_policy")  # Audio-first contexts are pinned only on new projects.
    value.pop("spoken_sound_policy")
    value.pop("final_revision_scope")
    if not editorial:
        value.pop("editorial_policy")
    value["runtime"] = {
        "provider_id": "test",
        "provider": {"env_key": "TEST_KEY"},
        "model": "test-model",
        "effort": "high",
        "summary": "none",
    }
    return value


def blueprint(total=2, rolling=False):
    beat = {
        "location_id": "lab",
        "character_ids": ["tester"],
        "objective": "Fixture objective",
        "obstacle": "Fixture obstacle",
        "change": "Fixture change",
        "emotional_shift": "Fixture shift",
    }
    return {
        "title": "Technical fixture",
        "sub_genres": [],
        "story_contract": {
            k: "Fixture contract"
            for k in (
                "central_question",
                "central_conflict",
                "ending_type",
                "ending_summary",
                "protagonist_arc",
                "emotional_promise",
            )
        },
        "world_rules": ["Test-only rules"],
        "allows_resurrection": False,
        "style": {"pov": "third person", "tone": "neutral", "dialogue_notes": []},
        "characters": [
            {
                "id": "tester",
                "name": "Test A",
                "role": "protagonist",
                "motivation": "test",
                "flaw": "test",
                "voice": "test",
                "arc": "test",
            }
        ],
        "locations": [{"id": "lab", "name": "Lab", "description": "Test fixture location"}],
        "initial_state": {
            "time_mark": "T0",
            "characters": [
                {
                    "character_id": "tester",
                    "location_id": "lab",
                    "condition": "healthy",
                    "alive": True,
                    "rank": "test",
                    "skills": [],
                }
            ],
            "items": [{"id": "sample", "name": "Sample", "owner_id": "tester", "quantity": 1}],
            "facts": [{"id": "private_fact", "description": "Private test fact"}],
            "knowledge": [{"character_id": "tester", "fact_ids": []}],
            "audience_known": [],
        },
        "threads": [
            {
                "id": "central",
                "promise": "Fixture promise",
                "setup_chapter": 1,
                "payoff_chapter": total,
                "mandatory": True,
            }
        ],
        "chapters": [
            {
                "chapter": n,
                "title": f"Test {n}",
                "goal": "Fixture goal",
                "conflict": "Fixture conflict",
                "turn": "Fixture turn",
                "consequence": "Fixture consequence",
                "character_ids": ["tester"],
                "location_ids": ["lab"],
                "thread_ids": ["central"],
                "beats": [] if rolling else [deepcopy(beat) for _ in range(3)],
            }
            for n in range(1, total + 1)
        ],
    }


def draft(chapter=1, repaired=False):
    prefix = "REPAIRED_EVIDENCE" if repaired else f"CHAPTER_{chapter}_EVIDENCE"
    return {
        "title": f"Test {chapter}",
        "text": " ".join([prefix] + [f"unit_{chapter}_{i}" for i in range(47)]) + "\n",
    }


def report(chapter=1, final=False, repaired=False):
    evidence = "REPAIRED_EVIDENCE" if repaired else f"CHAPTER_{chapter}_EVIDENCE"
    return {
        "verdict": "PASS",
        "issues": [],
        "scores": {
            k: 3
            for k in ("causality", "character_voice", "emotional_progression", "pacing", "prose_specificity")
        },
        "opening_grounded": True,
        "central_conflict_resolved": final,
        "ending_earned": final,
        "summary": f"Fixture summary {chapter}",
        "memory_summary": "Bounded test memory",
        "state_delta": {
            "time_mark": f"T{chapter}",
            "new_characters": [],
            "new_locations": [],
            "character_changes": [],
            "new_items": [],
            "item_changes": [],
            "new_facts": [],
            "knowledge_additions": [],
            "audience_additions": [],
            "new_threads": [],
            "thread_changes": [
                {"thread_id": "central", "status": "resolved" if final else "open", "evidence": evidence}
            ],
        },
    }


class FixtureClient:
    def __init__(self, repair=False, fail_review_once=False, always_bad=False):
        self.calls, self.repair = [], repair
        self.fail_review_once, self.always_bad = fail_review_once, always_bad

    def call(self, role, context, attempt=0):
        from novel_engine.util import EngineError

        self.calls.append((role, attempt))
        if role == "blueprint":
            value = blueprint()
        elif role == "writer":
            value = draft(context["chapter"])
        elif role == "repair":
            value = draft(context["context"]["chapter"], repaired=True)
        elif role == "review":
            if self.fail_review_once:
                self.fail_review_once = False
                raise EngineError("NETWORK_FIXTURE", "Simulated interruption after draft checkpoint")
            chapter = context["context"]["chapter"]
            repaired = context["draft"]["text"].startswith("REPAIRED")
            value = report(chapter, final=chapter == 2, repaired=repaired)
            if self.always_bad or (self.repair and chapter == 1 and not repaired):
                value["verdict"] = "REPAIR_NEEDED"
                value["issues"] = [
                    {
                        "severity": "major",
                        "category": "continuity",
                        "description": "Fixture issue",
                        "evidence": "",
                        "recommendation": "Remove the consumption event",
                    }
                ]
                # This stale delta must NEVER survive the repaired draft's fresh review.
                value["state_delta"]["item_changes"] = [
                    {
                        "item_id": "sample",
                        "owner_id": "tester",
                        "quantity": 0,
                        "evidence": "REPAIRED_EVIDENCE" if repaired else f"CHAPTER_{chapter}_EVIDENCE",
                    }
                ]
        else:
            raise AssertionError(role)
        return value, {"role": role, "fixture": True}
