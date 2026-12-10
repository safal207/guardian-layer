"""Export and validate a bounded CML/T-Trace decision bundle; no execution."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from tools.evidence_provenance import digest
from tools.sdp_bridge import evaluate_signal_with_sdp


def _hold(reason):
    return {"decision": "HOLD", "reason": reason, "execution_authorized": False}


def validate_bundle(cml, trace):
    """Run actual upstream validators and check our stricter local cross-links."""
    from cml.audit import AuditEngine
    from cml.record import CausalRecord
    from ttrace.validation import validate_records

    if not cml or len(cml) != len(trace):
        raise ValueError("missing or unmatched records")
    if validate_records(trace):
        raise ValueError("T-Trace validation failed")
    result = AuditEngine().run([CausalRecord.from_dict(record) for record in cml])
    if not result.passed() or result.warnings:
        raise ValueError("CML audit failed")
    thread = trace[0]["thread_id"]
    stages = []
    for index, (left, right) in enumerate(zip(cml, trace)):
        parent = None if index == 0 else cml[index - 1]["id"]
        payload = left["object"]
        stage = payload["stage"]
        expected_type = "sense" if index == 0 else ("commit" if index == len(cml)-1 else "transition")
        if (left["id"] != right["id"] or left["parent_cause"] != parent
                or right.get("parent_id") != parent or right["thread_id"] != thread
                or right["type"] != expected_type or right.get("payload") != payload
                or payload.get("run_id") != thread
                or left["action"] != stage
                or right.get("record_sha256") != digest(left)):
            raise ValueError("cross-source mismatch")
        if index and left["timestamp"] < cml[index-1]["timestamp"]:
            raise ValueError("nonmonotonic CML timestamps")
        stages.append(stage)
    prefix = ["signal_received", "policy_evaluated", "provenance_verified", "sdp_report_verified"]
    if len(stages) < 3 or stages[-2:] != ["decision", "decision_recorded"]:
        raise ValueError("missing final decision")
    if stages[:-2] != prefix[:len(stages)-2]:
        raise ValueError("unexpected stage order")
    decision = cml[-2]["object"]["details"]
    if decision != cml[-1]["object"]["details"] or decision.get("execution_authorized") is not False:
        raise ValueError("decision mismatch")
    if decision.get("decision") not in {"PROPOSE", "HOLD", "REJECT"}:
        raise ValueError("invalid decision")
    if decision["decision"] == "PROPOSE" and stages[:-2] != prefix:
        raise ValueError("proposal missing prerequisites")
    return {"cml": "PASS", "ttrace": "PASS", "cross_links": "PASS"}


def evaluate_with_audit(signal, descent, *, audit_dir: Path, **kwargs):
    """Record actual bridge milestones, validate both views, then publish together."""
    cml, trace = [], []
    run_id = str(uuid.uuid4())
    last_ns = 0

    def record(stage, details):
        nonlocal last_ns
        last_ns = max(time.time_ns(), last_ns)
        event_id = str(uuid.uuid4())
        parent = cml[-1]["id"] if cml else None
        payload = {"run_id": run_id, "stage": stage, "details": details}
        item = {
            "id": event_id, "timestamp": last_ns,
            "actor": {"pid": os.getpid(), "uid": getattr(os, "getuid", lambda: 0)()},
            "action": stage, "object": payload, "parent_cause": parent,
            "permitted_by": "root_event:signal_observed" if parent is None else "guardian:review_only",
        }
        cml.append(item)
        trace.append({
            "id": event_id, "thread_id": run_id, "parent_id": parent,
            "type": "sense" if parent is None else ("commit" if stage == "decision_recorded" else "transition"),
            "ts": datetime.fromtimestamp(last_ns / 1e9, tz=timezone.utc).isoformat(),
            "payload": payload, "record_sha256": digest(item),
        })

    try:
        # Store only hashes, stage labels and decision metadata, not raw observations or keys.
        record("signal_received", {"signal_sha256": digest(signal), "descent_sha256": digest(descent)})
        outcome = evaluate_signal_with_sdp(signal, descent, _record=record, **kwargs)
        record("decision", outcome.copy())
        record("decision_recorded", outcome.copy())
        checks = validate_bundle(cml, trace)
        audit_dir = Path(audit_dir)
        audit_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=audit_dir) as temporary:
            staging = Path(temporary) / "bundle"
            staging.mkdir()
            hashes = {}
            for name, records in (("cml.jsonl", cml), ("ttrace.jsonl", trace)):
                data = "".join(json.dumps(item, sort_keys=True, allow_nan=False) + "\n" for item in records).encode()
                (staging / name).write_bytes(data)
                hashes[name] = hashlib.sha256(data).hexdigest()
            manifest = {"schema_version": "0.1", "run_id": run_id, "records": len(cml),
                        "checks": checks, "sha256": hashes, "decision": outcome}
            (staging / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
            destination = audit_dir / run_id
            staging.rename(destination)
        return {**outcome, "audit_run_id": run_id, "audit": checks}
    except (OSError, ValueError, TypeError, KeyError, ImportError, AttributeError, RuntimeError):
        return _hold("audit_unavailable_or_invalid")
