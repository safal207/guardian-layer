# Evidence provenance v1

The local bridge now fails closed unless all evidence in all hypotheses has a valid
Ed25519 attestation. It verifies signatures before SDP and rechecks them before
returning a proposal. The trusted key registry is local operator configuration,
not input supplied by the investigated source. No private keys are stored in the repository.

Registry JSON: an object indexed by key ID. Each value has exactly
public_key (base64 of 32 raw Ed25519 public key bytes) and sources (exact source string list).

Attestations JSON: array of objects with key_id, hypothesis_id, evidence_id,
issued_at and expires_at (integer Unix seconds), signature (base64 of 64 raw signature bytes).
One attestation is required for every hypothesis/evidence pair, including competing hypotheses.
A collector signs the bytes returned by signing_payload(signal, descent, record) from
tools/evidence_provenance.py. The payload binds the entire signal and descent to the
identity, time window and domain causal-guardian/evidence/v1 using SHA-256 and Python
sorted compact UTF-8 JSON. Collectors must verify the observation before signing.
Maximum validity is 900 seconds, with no future issuance permitted.

Run:
```bash
python -m tools.sdp_bridge --signal signal.json --descent descent.json \
  --sdp-binary /path/to/sdp-cli --attestations attestations.json \
  --trusted-keys /operator-controlled/trusted-keys.json --audit-dir ./audit
```

This is a local trust model. A trusted key can attest false observations, a valid
attestation can be reused for the identical snapshot within its validity window, and
the signing system is not yet a production collector. The registry must be protected
by operator-controlled access; revocation is removal of the key from that registry.
The standalone evaluate_causal_case function remains a low-level policy primitive for
trusted/offline data and is not an authenticated entry point. Production integrations
must use the verified bridge, not expose that function directly.
Neither a valid signature nor SDP Commit authorizes action. No execution is enabled.
