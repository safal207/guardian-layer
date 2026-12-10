"""Ed25519 evidence attestations for trusted local Guardian deployments."""
from __future__ import annotations

import base64
import hashlib
import json
import time
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

MAX_TTL_SECONDS = 900
DOMAIN = "causal-guardian/evidence/v1"
FIELDS = {"key_id", "hypothesis_id", "evidence_id", "issued_at", "expires_at", "signature"}


class ProvenanceError(ValueError):
    """An attestation could not be trusted."""


def canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def signing_payload(signal: dict, descent: dict, attestation: dict) -> bytes:
    """Versioned, domain-separated payload shared with the external collector."""
    return canonical({
        "domain": DOMAIN,
        "signal_sha256": digest(signal),
        "descent_sha256": digest(descent),
        "key_id": attestation["key_id"],
        "hypothesis_id": attestation["hypothesis_id"],
        "evidence_id": attestation["evidence_id"],
        "issued_at": attestation["issued_at"],
        "expires_at": attestation["expires_at"],
    })


def _decode(value: str, length: int) -> bytes:
    if not isinstance(value, str):
        raise ProvenanceError("invalid_encoding")
    raw = base64.b64decode(value, validate=True)
    if len(raw) != length:
        raise ProvenanceError("invalid_encoding")
    return raw


def verify_provenance(signal: dict, descent: dict, attestations: list,
                      trusted_keys: dict, *, now: int | None = None) -> None:
    """Require one valid authorized signature for every evidence entry, before SDP."""
    if not isinstance(attestations, list) or not attestations or not isinstance(trusted_keys, dict):
        raise ProvenanceError("missing_attestations")
    current = int(time.time()) if now is None else now
    expected = {}
    seen_hypotheses = set()
    for hypothesis in descent["hypotheses"]:
        hid = hypothesis["id"]
        if not isinstance(hid, str) or not hid.strip() or hid in seen_hypotheses:
            raise ProvenanceError("invalid_hypothesis")
        seen_hypotheses.add(hid)
        if not hypothesis["evidence"]:
            raise ProvenanceError("unsigned_hypothesis")
        for item in hypothesis["evidence"]:
            eid, source = item["evidence_id"], item["source"]
            if not isinstance(eid, str) or not eid.strip() or not isinstance(source, str) or not source.strip():
                raise ProvenanceError("invalid_evidence")
            identity = (hid, eid)
            if identity in expected:
                raise ProvenanceError("duplicate_evidence")
            expected[identity] = source
    if not expected or len(attestations) != len(expected):
        raise ProvenanceError("incomplete_attestations")
    verified = set()
    for record in attestations:
        if not isinstance(record, dict) or set(record) != FIELDS:
            raise ProvenanceError("invalid_attestation")
        identity = (record["hypothesis_id"], record["evidence_id"])
        if identity not in expected or identity in verified:
            raise ProvenanceError("unexpected_or_duplicate_attestation")
        key_id = record["key_id"]
        key = trusted_keys.get(key_id)
        if not isinstance(key, dict) or set(key) != {"public_key", "sources"}:
            raise ProvenanceError("untrusted_key")
        sources = key["sources"]
        if not isinstance(sources, list) or expected[identity] not in sources:
            raise ProvenanceError("source_not_authorized")
        issued, expires = record["issued_at"], record["expires_at"]
        if type(issued) is not int or type(expires) is not int or not (
            issued <= current < expires and 0 < expires - issued <= MAX_TTL_SECONDS
        ):
            raise ProvenanceError("invalid_attestation_time")
        try:
            public = Ed25519PublicKey.from_public_bytes(_decode(key["public_key"], 32))
            public.verify(_decode(record["signature"], 64), signing_payload(signal, descent, record))
        except (InvalidSignature, ValueError, TypeError) as error:
            raise ProvenanceError("invalid_signature") from error
        verified.add(identity)
    if verified != set(expected):
        raise ProvenanceError("incomplete_attestations")
