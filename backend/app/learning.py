"""Deterministic lesson extraction from minimized evaluation experience.

Proposals remain non-executable. Promotion requires the separate governed evolution path.
"""
from __future__ import annotations

from typing import Any

EXTRACTOR_VERSION = "deterministic-evaluation/1.0.0"
PASS_SCORE = 0.8


def _bounded_metric(record: dict[str, Any], name: str) -> float:
    evaluation = record.get("evaluation")
    if not isinstance(evaluation, dict):
        raise TypeError("experience evaluation metrics must be an object")
    value = evaluation.get(name)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"evaluation {name} must be numeric")
    number = float(value)
    if not 0.0 <= number <= 1.0:
        raise ValueError(f"evaluation {name} must be between zero and one")
    return number


def derive_experience_lessons(record: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(record, dict):
        raise TypeError("experience record must be an object")
    experience_id = record.get("experience_id")
    if not isinstance(experience_id, str) or not experience_id.strip():
        raise ValueError("experience_id is required")
    if record.get("execution_status") != "completed":
        raise ValueError("only completed experience can produce lessons")
    score = _bounded_metric(record, "score")
    pass_rate = _bounded_metric(record, "case_pass_rate")
    passed = record.get("evaluation", {}).get("passed")
    if not isinstance(passed, bool):
        raise TypeError("evaluation passed must be boolean")

    version = record.get("agent_version", "unknown")
    if passed and score >= PASS_SCORE:
        proposals = [{
            "lesson_type": "evaluation.success-pattern",
            "statement": (
                f"Agent version {version} passed its pinned evaluation with score {score:.4f}; "
                "retain this version as a successful comparison baseline."
            ),
            "confidence": score,
        }]
    else:
        proposals = [{
            "lesson_type": "evaluation.improvement-opportunity",
            "statement": (
                f"Agent version {version} did not meet the evaluation gate (score {score:.4f}); "
                "review failed evaluation cases before proposing a candidate."
            ),
            "confidence": 1.0 - score,
        }]
    if pass_rate < 1.0:
        proposals.append({
            "lesson_type": "evaluation.coverage-gap",
            "statement": (
                f"The pinned evaluation pass rate was {pass_rate:.4f}; inspect failing cases "
                "and preserve the same evaluation profile when comparing candidates."
            ),
            "confidence": 1.0 - pass_rate,
        })
    return [{**item, "extractor_version": EXTRACTOR_VERSION} for item in proposals]
