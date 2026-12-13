# Causal Guardian v0.2 — agent review milestone 01

This is an experimental local adapter for a single Chat Completions-shaped
function proposal, not a provider SDK integration. No model is called and no
tool is dispatched. The only supported function is review_web_performance,
with exact arguments signal_id and scope ("critical rendering path").
It is a deliberately narrow review-only pilot, not a generic action gateway.

1. A host extracts the proposed tool call from an agent response.
2. A trusted collector calls bind_descent(call, descent) BEFORE obtaining
   signatures using the existing evidence provenance contract. The signatures
   cover the bound descent and signal.
3. The host calls review_agent_call with the signed inputs, an operator-controlled
   key registry, the pinned SDP binary and audit directory.
4. The adapter checks the proposal identity, arguments, signal and signed context.
   The underlying Guardian bridge, SDP, CML and T-Trace assess the investigation.
   The proposal digest is recorded in the audit bundle. The result is a review
   disposition only, always execution_authorized=false.

```bash
python -m tools.agent_review --call examples/agent-review/tool-call.json \
  --signal signal.json --descent bound-descent.json --attestations attestations.json \
  --trusted-keys trusted-keys.json --sdp-binary /path/to/sdp-cli --audit-dir ./audit
```

The example is synthetic; it is not a recorded provider response. Generate a
matching signed descent for an actual signal before running the command.
See the test fixture for deterministic local setup (ephemeral test keys).
A PROPOSE result does not mean that a particular tool is approved or safe to
execute; the underlying Guardian decision concerns its Care-Case.
Rejected input before entering the audit pipeline returns HOLD without a bundle.
The adapter assumes trusted local runtime, binary and registry; it does not
authenticate the provider or prevent replay inside attestation lifetime.
Digest canonicalization is Python-specific, not a general interop standard.

Next milestone: capture a real agent proposal in a sandbox, implement a trusted
collector, independent authorization and replay protection before any execution.
