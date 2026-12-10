# CML / T-Trace integration v0.1

The audited local CLI requires --audit-dir. It records actual milestones of the
verified bridge, then uses CML AuditEngine and T-Trace validate_records to check
both views and performs stricter cross-link validation. A PROPOSE result requires
all stages and successful bundle publication. Failure returns HOLD, never execution.

Each invocation writes a fresh local directory containing cml.jsonl, ttrace.jsonl,
and manifest.json with SHA-256 file hashes. IDs and parents correlate the two views.
The T-Trace commit acknowledges the recorded decision, not a real-world action.
Only digests and limited stage metadata are stored. No raw claims, signatures,
private keys or signal bodies are written.

Install the exact CML and T-Trace source commits pinned in the CI workflow, alongside
tools/requirements.txt. Then use the signed SDP bridge command with --audit-dir ./audit.
The low-level evaluate_signal_with_sdp remains available for offline callers and
does not enforce persistence; use evaluate_with_audit for the audited entry point.

The bundle is a bounded local audit artifact, not proof of global capture completeness,
truth of evidence, human approval, immutable storage or independent reproducibility.
Hashes detect changes only against a separately trusted manifest; this manifest is
not signed or externally anchored. Directory rename publishes the three files together,
but crash durability is not guaranteed. Operator-controlled paths and trusted local
processes are assumed. No production service or actual patch execution is enabled.

CI uses pinned source revisions of all three upstream components and tests synthetic
positive and negative cases, including a real four-project replay.

## Offline verification

```bash
python -m tools.causal_audit ./audit/<run-id>
python -m tools.causal_audit ./audit/<run-id> --expected-manifest-sha256 <trusted-digest>
```

The audited bridge returns the manifest SHA-256. Save it separately in a trusted
location to detect coordinated modifications of the bundle. Without an external
digest, PASS only means internal consistency. Verification is read-only and
returns exit code 1 on invalid input. A manifest hash is not a signature.
