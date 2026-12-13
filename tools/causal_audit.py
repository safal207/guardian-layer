"""Export and validate a bounded CML/T-Trace decision bundle; no execution."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from tools.evidence_provenance import digest
from tools.sdp_bridge import _parse, evaluate_signal_with_sdp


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
                or right.get("record_sha256") != digest(left)
                or right["ts"] != datetime.fromtimestamp(left["timestamp"] / 1e9, tz=timezone.utc).isoformat()):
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
    if decision["decision"] == "PROPOSE":
        if stages[:-2] != prefix:
            raise ValueError("proposal missing prerequisites")
        if (cml[1]["object"]["details"].get("gate") != "green"
                or cml[3]["object"]["details"].get("sdp_decision") != "Commit"):
            raise ValueError("proposal contradicts recorded gate")
    return {"cml": "PASS", "ttrace": "PASS", "cross_links": "PASS"}


def evaluate_with_audit(signal, descent, *, audit_dir: Path, agent_proposal_sha256=None, **kwargs):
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
        initial = {"signal_sha256": digest(signal), "descent_sha256": digest(descent)}
        if agent_proposal_sha256 is not None:
            if (not isinstance(agent_proposal_sha256, str) or len(agent_proposal_sha256) != 64
                    or any(c not in "0123456789abcdef" for c in agent_proposal_sha256)):
                raise ValueError("invalid agent proposal digest")
            initial["agent_proposal_sha256"] = agent_proposal_sha256
        record("signal_received", initial)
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
            verified = verify_saved_bundle(staging)
            destination = audit_dir / run_id
            staging.rename(destination)
        return {**outcome, "audit_run_id": run_id, "audit": checks,
                "manifest_sha256": verified["manifest_sha256"]}
    except (OSError, ValueError, TypeError, KeyError, ImportError, AttributeError, RuntimeError):
        return _hold("audit_unavailable_or_invalid")

def verify_saved_bundle(directory: Path, *, expected_manifest_sha256: str | None = None):
    """Recheck a saved bundle. An external digest is optional, not inferred."""
    directory = Path(directory)
    raw_manifest = (directory / "manifest.json").read_bytes()
    manifest_sha256 = hashlib.sha256(raw_manifest).hexdigest()
    if expected_manifest_sha256 is not None and manifest_sha256 != expected_manifest_sha256:
        raise ValueError("manifest digest mismatch")
    manifest = _parse(raw_manifest)
    if (not isinstance(manifest, dict)
            or set(manifest) != {"schema_version", "run_id", "records", "checks", "sha256", "decision"}
            or manifest["schema_version"] != "0.1"
            or type(manifest["records"]) is not int
            or manifest["records"] < 3
            or set(manifest["sha256"]) != {"cml.jsonl", "ttrace.jsonl"}):
        raise ValueError("invalid manifest")
    data = []
    for name in ("cml.jsonl", "ttrace.jsonl"):
        raw = (directory / name).read_bytes()
        if hashlib.sha256(raw).hexdigest() != manifest["sha256"][name]:
            raise ValueError("file digest mismatch")
        records = [_parse(line) for line in raw.splitlines()]
        if len(records) != manifest["records"]:
            raise ValueError("record count mismatch")
        data.append(records)
    checks = validate_bundle(*data)
    if (manifest["run_id"] != data[1][0]["thread_id"]
            or manifest["decision"] != data[0][-1]["object"]["details"]
            or manifest["checks"] != checks):
        raise ValueError("manifest metadata mismatch")
    return {"status": "PASS", "run_id": manifest["run_id"], "checks": checks,
            "manifest_sha256": manifest_sha256,
            "external_digest_matched": expected_manifest_sha256 is not None,
            "execution_authorized": False}


def main():
    parser = argparse.ArgumentParser(description="Verify a saved Causal Guardian audit bundle")
    parser.add_argument("directory", type=Path)
    parser.add_argument("--expected-manifest-sha256")
    args = parser.parse_args()
    try:
        result = verify_saved_bundle(args.directory,
                                     expected_manifest_sha256=args.expected_manifest_sha256)
    except (OSError, ValueError, TypeError, KeyError, ImportError, AttributeError, RuntimeError):
        print(json.dumps({"status": "FAIL", "execution_authorized": False}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
