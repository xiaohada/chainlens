"""Canonical JSON + SHA-256 fingerprinting.

Ported from the SubnetLens methodology (proven on Bittensor) and reimplemented
here for Stellar assets. The point of a fingerprint is that a third party can
recompute it from the published evidence and get the exact same value.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json(value: Any) -> str:
    """Deterministic JSON: sorted keys, no insignificant whitespace, UTF-8."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def fingerprint_payload(payload: dict[str, Any]) -> str:
    return sha256_text(canonical_json(payload))
