# Causal Guardian v0.1 — offline integration contract

SDP (Rust) descends to causal evidence; Guardian Layer (Python) evaluates intervention boundaries.
This initial adapter consumes a **trusted caller's** structured SDP report and an existing Guardian Care-Case snapshot.
It does not invoke SDP, authenticate evidence sources, or run patches.

## Flow

Signal → Guardian Care-Case → SDP descent → SDP collapse → causal proposal gate → independent authorization (future).

SDP Commit describes its causal conclusion, not permission to execute a patch.
Only a green, open, reversible propose_patch case with matching snapshot binding, sufficient causal depth,
non-duplicate evidence IDs and SDP Commit at confidence ≥ 0.75 can receive PROPOSE.
All results explicitly set execution_authorized=false. Invalid input raises schema ValidationError.

## Interface

- interfaces/causal-care-case.schema.json: versioned SDP report envelope
- tools/causal_guardian.py: case_digest(case), evaluate_causal_case(case, report)
- tools/tests/test_causal_guardian.py: offline positive and negative regression cases

The caller must create the Care-Case through Guardian policy evaluation, supply trustworthy evidence,
and bind the report to the exact snapshot with case_digest. The digest is a snapshot identifier,
not a signature or proof of authenticity. Python JSON encoding is used in this version.
The contract does not override Guardian policy. A red rollback recommendation is intentionally held for review.

## Test

```bash
pip install -r tools/requirements.txt
python -m unittest discover -s tools/tests -p test_causal_guardian.py -v
```

## Next steps

1. Add structured JSON output to SDP CLI and an adapter mapping real SDP evidence to the report envelope.
2. Authenticate evidence provenance and bind action identity and authorization; re-evaluate policy before execution.
3. Integrate CI and end-to-end replay, then expose a non-executing API only after review.
