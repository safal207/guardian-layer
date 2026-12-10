import base64
import json
import time
import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

from tools.evidence_provenance import signing_payload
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

        self.key = Ed25519PrivateKey.generate()
        self.keys = {"collector": {
            "public_key": base64.b64encode(self.key.public_key().public_bytes(
                Encoding.Raw, PublicFormat.Raw)).decode(),
            "sources": ["synthetic:trace"],
        }}

    def sign(self):
        now = int(time.time())
        records = []
        for hypothesis in self.descent["hypotheses"]:
            for item in hypothesis["evidence"]:
                record = {"key_id": "collector", "hypothesis_id": hypothesis["id"],
                          "evidence_id": item["evidence_id"], "issued_at": now - 1,
                          "expires_at": now + 300}
                record["signature"] = base64.b64encode(
                    self.key.sign(signing_payload(self.signal, self.descent, record))
                ).decode()
                records.append(record)
        return records

    def check(self, expected, *, payload=None, error=None):
        with patch("tools.sdp_bridge.subprocess.run") as run:
            run.side_effect = error
            run.return_value = subprocess.CompletedProcess(
                [], 0, stdout=payload if payload is not None else json.dumps(self.report).encode()
            )
            result = evaluate_signal_with_sdp(self.signal, self.descent, sdp_binary=Path(__file__),
                                              attestations=self.sign(), trusted_keys=self.keys)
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

    def check_provenance(self, records, *, keys=None):
        with patch("tools.sdp_bridge.subprocess.run") as run:
            result = evaluate_signal_with_sdp(
                self.signal, self.descent, sdp_binary=Path(__file__),
                attestations=records, trusted_keys=self.keys if keys is None else keys,
            )
            run.assert_not_called()
        self.assertEqual(result["decision"], "HOLD", result)
        self.assertFalse(result["execution_authorized"])
        return result

    def test_missing_provenance(self):
        self.check_provenance(None)

    def test_unknown_key(self):
        self.check_provenance(self.sign(), keys={})

    def test_unauthorized_source(self):
        self.keys["collector"]["sources"] = ["other:trace"]
        self.check_provenance(self.sign())

    def test_changed_claim(self):
        records = self.sign()
        self.descent["hypotheses"][0]["evidence"][0]["claim"] = "tampered"
        self.check_provenance(records)

    def test_changed_confidence(self):
        records = self.sign()
        self.descent["hypotheses"][0]["evidence"][0]["confidence"] = 1.0
        self.check_provenance(records)

    def test_changed_signal(self):
        records = self.sign()
        self.signal["tension"] = 0.1
        self.check_provenance(records)

    def test_changed_prior(self):
        records = self.sign()
        self.descent["hypotheses"][0]["prior"] = 0.9
        self.check_provenance(records)

    def test_expired_attestation(self):
        records = self.sign()
        record = records[0]
        record["issued_at"] -= 500
        record["expires_at"] = int(time.time()) - 1
        record["signature"] = base64.b64encode(
            self.key.sign(signing_payload(self.signal, self.descent, record))
        ).decode()
        self.check_provenance(records)

    def test_bad_signature(self):
        records = self.sign()
        records[0]["signature"] = base64.b64encode(bytes(64)).decode()
        self.check_provenance(records)

    def test_duplicate_attestation(self):
        records = self.sign()
        self.check_provenance(records + records)

    def test_unsigned_competing_hypothesis(self):
        records = self.sign()
        self.descent["hypotheses"].append({
            "id": "H2", "description": "unsigned", "prior": 0.5,
            "evidence": [{"evidence_id": "E2", "source": "synthetic:trace",
                          "claim": "unsigned", "confidence": 0.9, "scale": "Pico"}],
        })
        self.check_provenance(records)

    @unittest.skipUnless(os.environ.get("SDP_BINARY"), "requires built SDP CLI")
    def test_real_rust_cli(self):
        binary = Path(os.environ["SDP_BINARY"])
        result = evaluate_signal_with_sdp(self.signal, self.descent, sdp_binary=binary,
                                          attestations=self.sign(), trusted_keys=self.keys)
        self.assertEqual(result["decision"], "PROPOSE", result)
        self.assertIs(result["execution_authorized"], False)
        self.signal["tension"] = 0.62
        result = evaluate_signal_with_sdp(self.signal, self.descent, sdp_binary=binary,
                                          attestations=self.sign(), trusted_keys=self.keys)
        self.assertEqual(result["decision"], "HOLD", result)
        self.assertIs(result["execution_authorized"], False)
