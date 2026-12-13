"""Review-only adapter for a single Chat Completions-shaped function proposal.

No provider request, tool dispatch, or action authorization happens here.
"""
from __future__ import annotations

import argparse
import copy
import json
import re
from pathlib import Path

from tools.causal_audit import evaluate_with_audit
from tools.evidence_provenance import digest
from tools.sdp_bridge import _parse

TOOL = "review_web_performance"
DOMAIN = "causal-guardian/agent-proposal/v1"
ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
MAX_ARGUMENT_BYTES = 16384


def normalize_tool_call(call):
    """Accept exactly one function call; fail closed on unknown fields/tools."""
    if not isinstance(call, dict) or set(call) != {"id", "type", "function"}:
        raise ValueError("invalid_call")
    if call["type"] != "function" or not isinstance(call["id"], str) or not ID.fullmatch(call["id"]):
        raise ValueError("invalid_call")
    function = call["function"]
    if not isinstance(function, dict) or set(function) != {"name", "arguments"}:
        raise ValueError("invalid_function")
    if function["name"] != TOOL:
        raise ValueError("unsupported_tool")
    raw = function["arguments"]
    if not isinstance(raw, str) or len(raw.encode("utf-8")) > MAX_ARGUMENT_BYTES:
        raise ValueError("invalid_arguments")
    args = _parse(raw)
    if not isinstance(args, dict) or set(args) != {"signal_id", "scope"}:
        raise ValueError("invalid_arguments")
    if not isinstance(args["signal_id"], str) or not args["signal_id"].strip():
        raise ValueError("invalid_signal_id")
    if args["scope"] != "critical rendering path":
        raise ValueError("unsupported_scope")
    return {"domain": DOMAIN, "call_id": call["id"], "name": TOOL, "arguments": args}


def proposal_digest(call):
    return digest(normalize_tool_call(call))


def bind_descent(call, descent):
    """Collector-side preparation BEFORE signing; never signs for the caller."""
    bound = copy.deepcopy(descent)
    context = bound["task"]["context"]
    if not isinstance(context, str):
        raise ValueError("invalid_context")
    bound["task"]["context"] = json.dumps(
        {"agent_proposal_sha256": proposal_digest(call), "context": context},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return bound


def review_agent_call(call, signal, descent, *, audit_dir: Path, sdp_binary: Path,
                      attestations=None, trusted_keys=None):
    """Return a review disposition; even PROPOSE is not approval of a tool call."""
    def hold(reason):
        return {"decision": "HOLD", "reason": reason, "execution_authorized": False,
                "mode": "review_only"}

    try:
        # Snapshot mutable inputs to avoid changes while the local bridge runs.
        call, signal, descent, attestations, trusted_keys = copy.deepcopy(
            (call, signal, descent, attestations, trusted_keys)
        )
        proposal = normalize_tool_call(call)
        if signal["kind"] != "web-perf" or proposal["arguments"]["signal_id"] != signal["id"]:
            return hold("signal_mismatch")
        fingerprint = digest(proposal)
        context = _parse(descent["task"]["context"])
        if (not isinstance(context, dict) or set(context) != {"agent_proposal_sha256", "context"}
                or context["agent_proposal_sha256"] != fingerprint
                or not isinstance(context["context"], str)):
            return hold("proposal_binding_mismatch")
        outcome = evaluate_with_audit(
            signal, descent, audit_dir=audit_dir, sdp_binary=sdp_binary,
            attestations=attestations, trusted_keys=trusted_keys,
            agent_proposal_sha256=fingerprint,
        )
        return {**outcome, "proposal_sha256": fingerprint, "mode": "review_only",
                "execution_authorized": False}
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return hold("invalid_agent_proposal")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("call", "signal", "descent", "attestations", "trusted-keys", "sdp-binary", "audit-dir"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    try:
        result = review_agent_call(
            _parse(args.call.read_bytes()), _parse(args.signal.read_bytes()),
            _parse(args.descent.read_bytes()), audit_dir=args.audit_dir, sdp_binary=args.sdp_binary,
            attestations=_parse(args.attestations.read_bytes()),
            trusted_keys=_parse(args.trusted_keys.read_bytes()),
        )
    except (OSError, ValueError):
        result = {"decision": "HOLD", "reason": "invalid_input", "execution_authorized": False,
                  "mode": "review_only"}
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
