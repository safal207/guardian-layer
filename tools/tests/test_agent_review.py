import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import test_sdp_bridge
from tools.agent_review import bind_descent, normalize_tool_call, proposal_digest, review_agent_call
from tools.causal_audit import verify_saved_bundle


class AgentReviewTests(unittest.TestCase):
    def setUp(self):
        self.f = test_sdp_bridge.BridgeTests()
        self.f.setUp()
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.call = {"id": "call_demo", "type": "function", "function": {
            "name": "review_web_performance", "arguments": json.dumps({
                "signal_id": self.f.signal["id"], "scope": "critical rendering path"
            })
        }}
        self.f.descent = bind_descent(self.call, self.f.descent)
        self.records = self.f.sign()

    def evaluate(self, real=False):
        kwargs = dict(audit_dir=self.root, sdp_binary=Path(os.environ["SDP_BINARY"]) if real else Path(__file__),
                      attestations=self.records, trusted_keys=self.f.keys)
        if real:
            result = review_agent_call(self.call, self.f.signal, self.f.descent, **kwargs)
        else:
            with patch("tools.sdp_bridge.subprocess.run") as run:
                run.return_value = subprocess.CompletedProcess([], 0, stdout=json.dumps(self.f.report).encode())
                result = review_agent_call(self.call, self.f.signal, self.f.descent, **kwargs)
        self.assertFalse(result["execution_authorized"])
        self.assertEqual(result["mode"], "review_only")
        return result

    def test_signed_call_review(self):
        result = self.evaluate()
        self.assertEqual(result["decision"], "PROPOSE", result)
        folder = self.root / result["audit_run_id"]
        saved = verify_saved_bundle(folder, expected_manifest_sha256=result["manifest_sha256"])
        self.assertEqual(saved["status"], "PASS")
        first = json.loads((folder / "cml.jsonl").read_text().splitlines()[0])
        self.assertEqual(first["object"]["details"]["agent_proposal_sha256"], proposal_digest(self.call))

    def test_changed_call_id(self):
        self.call["id"] = "call_other"
        self.assertEqual(self.evaluate()["decision"], "HOLD")

    def test_changed_scope(self):
        args = json.loads(self.call["function"]["arguments"])
        args["scope"] = "whole server"
        self.call["function"]["arguments"] = json.dumps(args)
        self.assertEqual(self.evaluate()["decision"], "HOLD")

    def test_unknown_tool(self):
        self.call["function"]["name"] = "delete_files"
        self.assertEqual(self.evaluate()["decision"], "HOLD")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_duplicate_argument(self):
        self.call["function"]["arguments"] = '{"signal_id":"a","signal_id":"b","scope":"critical rendering path"}'
        self.assertEqual(self.evaluate()["decision"], "HOLD")

    def test_unbound_context(self):
        self.f.descent["task"]["context"] = "not bound"
        self.assertEqual(self.evaluate()["decision"], "HOLD")

    def test_rebound_without_new_signature(self):
        self.call["id"] = "call_other"
        self.f.descent = bind_descent(self.call, self.f.descent)
        self.assertEqual(self.evaluate()["decision"], "HOLD")

    def test_no_signatures(self):
        self.records = None
        self.assertEqual(self.evaluate()["decision"], "HOLD")

    def test_extra_authorization_field(self):
        self.call["execution_authorized"] = True
        self.assertEqual(self.evaluate()["decision"], "HOLD")

    def test_semantically_equivalent_json(self):
        original = proposal_digest(self.call)
        args = json.loads(self.call["function"]["arguments"])
        self.call["function"]["arguments"] = json.dumps(args, sort_keys=True, indent=2)
        self.assertEqual(proposal_digest(self.call), original)
        self.assertEqual(self.evaluate()["decision"], "PROPOSE")

    def test_yellow_signal(self):
        self.f.signal["tension"] = 0.62
        self.records = self.f.sign()
        self.assertEqual(self.evaluate()["decision"], "HOLD")

    @unittest.skipUnless(os.environ.get("SDP_BINARY"), "requires built SDP CLI")
    def test_real_agent_review_replay(self):
        self.assertEqual(self.evaluate(real=True)["decision"], "PROPOSE")
