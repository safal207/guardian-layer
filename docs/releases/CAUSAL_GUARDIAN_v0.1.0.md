# Causal Guardian v0.1.0 — release candidate

Scope: local, review-only integration of SDP, Guardian Layer, CML and T-Trace.
No intervention is executed or authorized. This is not a production safety certification.

## Included
- Structured SDP JSON reports, fail-closed bridge and evidence attestations.
- CML and T-Trace native validators with cross-linked local decision bundles.
- Offline saved-bundle verification, optional independently retained manifest SHA-256.
- Regression tests for corrupted records, provenance, policy contradictions and failed storage.

## Pinned upstream revisions
- SDP: 025a4b0d961fa6d55da2249513d153d53ab808a7
- CML: 2d961896ca527e44f57b240041f173106821563d
- T-Trace: ff18464b9db6453c5884388272080d8aabe551b4

## Prior acceptance evidence (not evidence for this candidate)
- SDP Rust CI: https://github.com/safal207/Scale-Descent-Protocol-SDP/actions/runs/48333070646
- CML CI: https://github.com/safal207/Causal-Memory-Layer/actions/runs/36818088228
- T-Trace CI: https://github.com/safal207/T-Trace/actions/runs/39073846074
- Guardian four-project replay, 54 tests passed: https://github.com/safal207/guardian-layer/actions/runs/48522241323
- CML manual reviewer fallback failed closed with RECONCILIATION_WORKFLOW_ERROR; separate operational workflow, not part of local integration.

## Release gate
1. Final candidate CI passes, including real four-project replay and all negative tests.
2. Review and merge SDP PR #8, then Guardian PR #9; verify merged commits and post-merge CI.
3. Tag v0.1.0 on the accepted Guardian commit, publish release notes with exact SHA and CI links.
4. Keep production collector, independent authorization, external audit anchoring and replay prevention explicitly out of scope.

The manifest is not signed; even signed evidence can be false. The trust registry
and binary must be supplied by a trusted local operator. The same signed snapshot
can be replayed inside its validity window. Audit capture is not globally complete.
No release tag or stable publication is claimed by this candidate document.
