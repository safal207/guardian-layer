# SDP bridge v0.1

The trusted local operator supplies a Guardian signal and SDP descent fixture.
The task ID must equal the signal ID and the target must be Pico.
The bridge builds the Care-Case from the current default policy, invokes an explicitly
configured local SDP binary without a shell, parses the JSON, verifies the returned
task/scales/evidence metadata, and binds the report to the generated snapshot.
It returns PROPOSE/HOLD/REJECT only; execution_authorized is always false.

```bash
python -m tools.sdp_bridge --signal signal.json --descent descent.json --sdp-binary /path/to/sdp-cli --attestations attestations.json --trusted-keys trusted-keys.json --audit-dir ./audit
```

A subprocess failure or malformed report yields HOLD. The timeout is 15 seconds by
default. The post-capture size check is not a memory sandbox. Only trusted local
binaries and input are supported. Matching identifiers are not proof that evidence
is true or that a hypothesis causes the observed issue. Evidence attestations are now required; see [EVIDENCE_PROVENANCE.md](EVIDENCE_PROVENANCE.md). Production collection and action authorization remain future work.

CI builds the SDP CLI from an explicit commit and runs the Python suite including
a real Rust subprocess replay of a synthetic fixture. No production service or
side effects are involved. Update the pinned SDP SHA intentionally when it changes.

The audited CLI also requires the pinned CML and T-Trace packages; see [CML_TTRACE_INTEGRATION.md](CML_TTRACE_INTEGRATION.md).
