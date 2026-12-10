import copy
import json
import unittest
from pathlib import Path

from jsonschema.exceptions import ValidationError
from tools.causal_guardian import case_digest, evaluate_causal_case

ROOT = Path(__file__).resolve().parents[2]


class CausalGuardianTests(unittest.TestCase):
    def setUp(self):
        self.case = json.loads((ROOT / "examples/carecase.regression.json").read_text())
        self.case["tension"] = 0.2
        self.report = {
            "schema_version": "0.1", "case_id": self.case["id"],
            "case_digest": case_digest(self.case), "task_id": "demo-task-001",
            "required_scale": "Pico", "current_scale": "Pico",
            "selected_hypothesis_id": "H3", "confidence": 0.92,
            "decision": "Commit",
            "evidence": [{"evidence_id": "E2", "source": "trace:event-003", "scale": "Pico"}],
        }

    def check(self, expected):
        result = evaluate_causal_case(self.case, self.report)
        self.assertEqual(result["decision"], expected)
        self.assertFalse(result["execution_authorized"])

    def rebind(self):
        self.report["case_digest"] = case_digest(self.case)

    def test_candidate(self):
        self.check("PROPOSE")

    def test_hold(self):
        self.report["decision"] = "Hold"
        self.check("HOLD")

    def test_reject(self):
        self.report["decision"] = "Reject"
        self.check("REJECT")

    def test_snapshot_mismatch(self):
        self.case["summary"] = "Changed"
        self.check("REJECT")

    def test_low_confidence(self):
        self.report["confidence"] = 0.74
        self.check("HOLD")

    def test_shallow_descent(self):
        self.report["current_scale"] = "Micro"
        self.check("HOLD")

    def test_empty_evidence(self):
        self.report["evidence"] = []
        self.check("HOLD")

    def test_shallow_evidence(self):
        self.report["evidence"][0]["scale"] = "Micro"
        self.check("HOLD")

    def test_duplicate_evidence(self):
        self.report["evidence"].append(copy.deepcopy(self.report["evidence"][0]))
        self.check("HOLD")

    def test_red_gate(self):
        self.case["policy_gate"] = "red"
        self.case["tension"] = 0.9
        self.rebind()
        self.check("HOLD")

    def test_yellow_gate(self):
        self.case["policy_gate"] = "yellow"
        self.case["tension"] = 0.6
        self.rebind()
        self.check("HOLD")

    def test_irreversible(self):
        self.case["proposed_transition"]["reversibility"] = "irreversible"
        self.rebind()
        self.check("HOLD")

    def test_observe(self):
        self.case["recommended_action"] = "observe"
        self.rebind()
        self.check("HOLD")

    def test_closed_case(self):
        self.case["status"] = "resolved"
        self.rebind()
        self.check("HOLD")

    def test_invalid_report(self):
        self.report["confidence"] = 1.1
        with self.assertRaises(ValidationError):
            evaluate_causal_case(self.case, self.report)
