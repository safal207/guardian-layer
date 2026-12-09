"""Trusted local bridge from the SDP CLI to Guardian's non-executing gate."""
from __future__ import annotations

import argparse
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from jsonschema.exceptions import ValidationError

from tools.causal_guardian import _validate, case_digest, evaluate_causal_case
from tools.guardian_policy import build_carecase, load_policy_pack
from tools.evidence_provenance import ProvenanceError, verify_provenance


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError("non-finite JSON constant")


def _parse(payload):
    return json.loads(payload, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)


def evaluate_signal_with_sdp(
    signal: dict[str, Any],
    descent: dict[str, Any],
    *,
    sdp_binary: Path,
    timeout: float = 15,
    attestations: list | None = None,
    trusted_keys: dict | None = None,
) -> dict[str, Any]:
    """Trusted local inputs only. Never executes the proposed intervention."""
    def hold(reason):
        return {"decision": "HOLD", "reason": reason, "execution_authorized": False}

    try:
        _validate(signal, "signals.schema.json")
        case = build_carecase(signal, load_policy_pack())
        _validate(case, "care-case.schema.json")
        task = descent["task"]
        # The trusted task must explicitly refer to the current operational signal.
        if task["task_id"] != signal["id"]:
            return hold("task_signal_mismatch")
        if task["required_scale"] != "Pico":
            return hold("pico_required")
        if attestations is None or trusted_keys is None:
            return hold("provenance_required")
        verify_provenance(signal, descent, attestations, trusted_keys)
        payload = json.dumps(descent, allow_nan=False)
        binary = sdp_binary.resolve(strict=True)
        with tempfile.TemporaryDirectory() as directory:
            input_path = Path(directory) / "descent.json"
            input_path.write_text(payload, encoding="utf-8")
            process = subprocess.run(
                [str(binary), "inspect", str(input_path), "--json"],
                capture_output=True, timeout=timeout, check=True, shell=False,
            )
        if len(process.stdout) > 1024 * 1024:
            return hold("sdp_report_too_large")
        report = _parse(process.stdout)
        if not isinstance(report, dict) or {"case_id", "case_digest"} & report.keys():
            return hold("invalid_unbound_report")
        if (report.get("task_id") != task["task_id"]
                or report.get("required_scale") != task["required_scale"]
                or report.get("current_scale") != descent["current_scale"]):
            return hold("sdp_task_mismatch")
        selected = [
            h for h in descent["hypotheses"]
            if h["id"] == report.get("selected_hypothesis_id")
        ]
        if len(selected) != 1:
            return hold("sdp_hypothesis_mismatch")
        expected = [
            {key: item[key] for key in ("evidence_id", "source", "scale")}
            for item in selected[0]["evidence"]
        ]
        if report.get("evidence") != expected:
            return hold("sdp_evidence_mismatch")
        # Check expiry again after the subprocess, before any proposal.
        verify_provenance(signal, descent, attestations, trusted_keys)
        report["case_id"] = case["id"]
        report["case_digest"] = case_digest(case)
        return evaluate_causal_case(case, report)
    except subprocess.TimeoutExpired:
        return hold("sdp_timeout")
    except (OSError, subprocess.SubprocessError):
        return hold("sdp_process_failed")
    except ProvenanceError as error:
        return hold(f"provenance:{error}")
    except (ValueError, KeyError, TypeError, AttributeError, ValidationError):
        return hold("invalid_input_or_report")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--signal", type=Path, required=True)
    parser.add_argument("--descent", type=Path, required=True)
    parser.add_argument("--sdp-binary", type=Path, required=True)
    parser.add_argument("--attestations", type=Path, required=True)
    parser.add_argument("--trusted-keys", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = evaluate_signal_with_sdp(
            _parse(args.signal.read_bytes()), _parse(args.descent.read_bytes()),
            sdp_binary=args.sdp_binary,
            attestations=_parse(args.attestations.read_bytes()),
            trusted_keys=_parse(args.trusted_keys.read_bytes()),
        )
    except (OSError, ValueError):
        result = {"decision": "HOLD", "reason": "invalid_input", "execution_authorized": False}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
