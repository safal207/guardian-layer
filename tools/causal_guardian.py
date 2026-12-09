"""Offline SDP × Guardian proposal gate; never authorizes or executes actions."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
DEPTH = {"Macro": 0, "Meso": 1, "Micro": 2, "Pico": 3}


def case_digest(case: dict[str, Any]) -> str:
    """Bind the report to an exact Care-Case snapshot using Python canonical JSON."""
    payload = json.dumps(case, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _validate(data: dict[str, Any], filename: str) -> None:
    schema = json.loads((ROOT / "interfaces" / filename).read_text(encoding="utf-8"))
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(data)


def evaluate_causal_case(case: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    """Evaluate validated snapshots from a trusted caller, not proof of provenance."""
    def result(decision: str, reason: str) -> dict[str, Any]:
        return {"decision": decision, "reason": reason, "execution_authorized": False}

    _validate(case, "care-case.schema.json")
    _validate(report, "causal-care-case.schema.json")
    if report["case_id"] != case["id"] or report["case_digest"] != case_digest(case):
        return result("REJECT", "care_case_binding_mismatch")
    if case.get("status", "open") != "open":
        return result("HOLD", "case_not_open")
    if report["decision"] == "Reject":
        return result("REJECT", "sdp_rejected")
    if report["decision"] != "Commit":
        return result("HOLD", "sdp_not_committed")
    if report["confidence"] < 0.75:
        return result("HOLD", "insufficient_confidence")
    required = DEPTH[report["required_scale"]]
    if DEPTH.get(report["current_scale"], -1) < required:
        return result("HOLD", "insufficient_descent")
    evidence = report["evidence"]
    ids = [item["evidence_id"] for item in evidence]
    if len(ids) != len(set(ids)) or not any(
        DEPTH[item["scale"]] >= required for item in evidence
    ):
        return result("HOLD", "insufficient_or_duplicate_evidence")
    if case["policy_gate"] != "green":
        return result("HOLD", "guardian_review_required")
    if case["recommended_action"] != "propose_patch":
        return result("HOLD", "no_eligible_patch")
    transition = case.get("proposed_transition", {})
    if transition.get("reversibility") != "reversible":
        return result("HOLD", "reversibility_not_established")
    return result("PROPOSE", "candidate_for_independent_authorization")
