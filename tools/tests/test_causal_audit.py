import copy
import hashlib
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.causal_audit import evaluate_with_audit, validate_bundle, verify_saved_bundle
from tools.evidence_provenance import digest
import test_sdp_bridge


class AuditIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.fixture = test_sdp_bridge.BridgeTests()
        self.fixture.setUp()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def evaluate(self, *, real=False, signed=True):
        f = self.fixture
        args = dict(audit_dir=self.root, sdp_binary=Path(os.environ["SDP_BINARY"]) if real else Path(__file__),
                    attestations=f.sign() if signed else None, trusted_keys=f.keys)
        if real:
            return evaluate_with_audit(f.signal, f.descent, **args)
        with patch("tools.sdp_bridge.subprocess.run") as run:
            run.return_value = subprocess.CompletedProcess([], 0, stdout=json.dumps(f.report).encode())
            return evaluate_with_audit(f.signal, f.descent, **args)

    def records(self, outcome):
        directory = self.root / outcome["audit_run_id"]
        manifest = json.loads((directory / "manifest.json").read_text())
        data = []
        for name in ("cml.jsonl", "ttrace.jsonl"):
            raw = (directory / name).read_bytes()
            self.assertEqual(hashlib.sha256(raw).hexdigest(), manifest["sha256"][name])
            data.append([json.loads(line) for line in raw.splitlines()])
        self.assertEqual(manifest["records"], len(data[0]))
        return data

    def test_candidate_bundle(self):
        outcome = self.evaluate()
        self.assertEqual(outcome["decision"], "PROPOSE", outcome)
        self.assertFalse(outcome["execution_authorized"])
        cml, trace = self.records(outcome)
        self.assertEqual(len(cml), 6)
        self.assertEqual(validate_bundle(cml, trace)["cml"], "PASS")
        self.assertEqual(trace[-1]["type"], "commit")

    def test_unsigned_hold_has_no_fake_sdp_stage(self):
        outcome = self.evaluate(signed=False)
        self.assertEqual(outcome["decision"], "HOLD")
        cml, trace = self.records(outcome)
        self.assertEqual([x["object"]["stage"] for x in cml],
                         ["signal_received", "policy_evaluated", "decision", "decision_recorded"])
        validate_bundle(cml, trace)

    def test_missing_parent(self):
        cml, trace = self.records(self.evaluate())
        cml[1]["parent_cause"] = "missing"
        with self.assertRaises(ValueError):
            validate_bundle(cml, trace)

    def test_bad_trace_order(self):
        cml, trace = self.records(self.evaluate())
        trace[0], trace[-1] = trace[-1], trace[0]
        with self.assertRaises(ValueError):
            validate_bundle(cml, trace)

    def test_cross_source_tampering(self):
        cml, trace = self.records(self.evaluate())
        trace = copy.deepcopy(trace)
        trace[-1]["payload"]["details"]["decision"] = "HOLD"
        with self.assertRaises(ValueError):
            validate_bundle(cml, trace)

    def test_validator_failure_holds(self):
        with patch("tools.causal_audit.validate_bundle", side_effect=ValueError("test")):
            outcome = self.evaluate()
        self.assertEqual(outcome["decision"], "HOLD")
        self.assertFalse(outcome["execution_authorized"])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_storage_failure_holds(self):
        self.root = self.root / "file"
        self.root.write_text("not a directory")
        outcome = self.evaluate()
        self.assertEqual(outcome["decision"], "HOLD")
        self.assertFalse(outcome["execution_authorized"])


    def test_saved_bundle_verification(self):
        outcome = self.evaluate()
        result = verify_saved_bundle(self.root / outcome["audit_run_id"],
                                     expected_manifest_sha256=outcome["manifest_sha256"])
        self.assertEqual(result["status"], "PASS")
        self.assertTrue(result["external_digest_matched"])
        self.assertFalse(result["execution_authorized"])

    def test_wrong_external_manifest_digest(self):
        outcome = self.evaluate()
        with self.assertRaises(ValueError):
            verify_saved_bundle(self.root / outcome["audit_run_id"],
                                expected_manifest_sha256="0" * 64)

    def test_saved_file_tampering(self):
        outcome = self.evaluate()
        folder = self.root / outcome["audit_run_id"]
        with (folder / "cml.jsonl").open("a") as stream:
            stream.write("\n")
        with self.assertRaises(ValueError):
            verify_saved_bundle(folder)

    def test_saved_manifest_metadata_tampering(self):
        outcome = self.evaluate()
        folder = self.root / outcome["audit_run_id"]
        path = folder / "manifest.json"
        manifest = json.loads(path.read_text())
        manifest["decision"]["decision"] = "HOLD"
        path.write_text(json.dumps(manifest))
        with self.assertRaises(ValueError):
            verify_saved_bundle(folder)

    def test_cross_link_timestamp_mismatch(self):
        cml, trace = self.records(self.evaluate())
        trace[-1]["ts"] = "2099-01-01T00:00:00+00:00"
        with self.assertRaises(ValueError):
            validate_bundle(cml, trace)

    def test_proposal_contradicts_policy(self):
        cml, trace = self.records(self.evaluate())
        cml[1]["object"]["details"]["gate"] = "red"
        trace[1]["payload"] = copy.deepcopy(cml[1]["object"])
        trace[1]["record_sha256"] = digest(cml[1])
        with self.assertRaises(ValueError):
            validate_bundle(cml, trace)

    def test_invalid_sdp_schema_not_marked_verified(self):
        self.fixture.report["unexpected"] = True
        outcome = self.evaluate()
        self.assertEqual(outcome["decision"], "HOLD")
        cml, _ = self.records(outcome)
        self.assertNotIn("sdp_report_verified", [x["object"]["stage"] for x in cml])

    @unittest.skipUnless(os.environ.get("SDP_BINARY"), "requires built SDP CLI")
    def test_real_four_project_replay(self):
        outcome = self.evaluate(real=True)
        self.assertEqual(outcome["decision"], "PROPOSE", outcome)
        self.assertFalse(outcome["execution_authorized"])
        cml, trace = self.records(outcome)
        self.assertEqual(validate_bundle(cml, trace),
                         {"cml": "PASS", "ttrace": "PASS", "cross_links": "PASS"})
