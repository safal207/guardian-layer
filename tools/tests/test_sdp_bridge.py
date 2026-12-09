import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.sdp_bridge import evaluate_signal_with_sdp

ROOT = Path(__file__).resolve().parents[2]


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.signal = json.loads((ROOT / "examples/signal.web-perf.json").read_text())
        self.signal["tension"] = 0.2
        self.descent = {
            "task": {"task_id": self.signal["id"], "goal": "Synthetic LCP investigation",
                     "required_scale": "Pico", "context": "Synthetic fixture",
                     "created_at": "2026-01-01T00:00:00Z"},
            "current_scale": "Pico",
            "hypotheses": [{"id": "H1", "description": "Synthetic blocking asset",
                            "prior": 0.1, "evidence": [
                                {"evidence_id": "E1", "source": "synthetic:trace",
                                 "claim": "Synthetic blocking asset", "confidence": 0.9,
                                 "scale": "Pico"}]}],
        }
        self.report = {
            "schema_version": "0.1", "task_id": self.signal["id"],
            "required_scale": "Pico", "current_scale": "Pico",
            "selected_hypothesis_id": "H1", "confidence": 1.0, "decision": "Commit",
            "evidence": [{"evidence_id": "E1", "source": "synthetic:trace", "scale": "Pico"}],
        }

    def check(self, expected, *, payload=None, error=None):
        with patch("tools.sdp_bridge.subprocess.run") as run:
            run.side_effect = error
            run.return_value = subprocess.CompletedProcess(
                [], 0, stdout=payload if payload is not None else json.dumps(self.report).encode()
            )
            result = evaluate_signal_with_sdp(self.signal, self.descent, sdp_binary=Path(__file__))
        self.assertEqual(result["decision"], expected, result)
        self.assertIs(result["execution_authorized"], False)
        return result

    def test_candidate(self):
        self.check("PROPOSE")

    def test_yellow(self):
        self.signal["tension"] = 0.62
        self.check("HOLD")

    def test_timeout(self):
        self.assertEqual(self.check("HOLD", error=subprocess.TimeoutExpired("sdp", 1))["reason"], "sdp_timeout")

    def test_process_failure(self):
        self.check("HOLD", error=subprocess.CalledProcessError(1, "sdp"))

    def test_malformed_json(self):
        self.check("HOLD", payload=b"not JSON")

    def test_duplicate_keys(self):
        self.check("HOLD", payload=b'{"decision":"Hold","decision":"Commit"}')

    def test_wrong_task(self):
        self.report["task_id"] = "other"
        self.check("HOLD")

    def test_wrong_evidence(self):
        self.report["evidence"][0]["source"] = "different"
        self.check("HOLD")

    def test_forged_binding(self):
        self.report["case_id"] = self.signal["id"]
        self.check("HOLD")

    def test_wrong_input_task(self):
        self.descent["task"]["task_id"] = "other"
        self.check("HOLD")

    def test_nonfinite_confidence(self):
        self.report["confidence"] = float("nan")
        self.check("HOLD")

    @unittest.skipUnless(os.environ.get("SDP_BINARY"), "requires built SDP CLI")
    def test_real_rust_cli(self):
        binary = Path(os.environ["SDP_BINARY"])
        result = evaluate_signal_with_sdp(self.signal, self.descent, sdp_binary=binary)
        self.assertEqual(result["decision"], "PROPOSE", result)
        self.assertIs(result["execution_authorized"], False)
        self.signal["tension"] = 0.62
        result = evaluate_signal_with_sdp(self.signal, self.descent, sdp_binary=binary)
        self.assertEqual(result["decision"], "HOLD", result)
        self.assertIs(result["execution_authorized"], False)
