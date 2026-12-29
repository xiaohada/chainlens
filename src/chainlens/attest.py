"""Anchor a ChainLens fingerprint on the Stellar network.

A score is only as trustworthy as its provenance. ``attest`` writes the
fingerprint (and the asset it refers to) into a ``manage_data`` entry on a
testnet account, producing a transaction hash anyone can look up on a
public explorer. No secrets are stored by this package.
"""

from __future__ import annotations

import base64
import os
import time
from dataclasses import dataclass
from typing import Any

from stellar_sdk import (
    Keypair,
    ManageData,
    Network,
    Server,
    TransactionBuilder,
)

HORIZON_TESTNET = "https://horizon-testnet.stellar.org"
MAX_DATA_VALUE = 64  # Stellar manage_data value limit in bytes


@dataclass(frozen=True)
class Attestation:
    transaction_hash: str
    account: str
    ledger: int
    data_name: str
    data_value: str
    network_passphrase: str

    def explorer_url(self) -> str:
        return f"https://stellar.expert/explorer/testnet/tx/{self.transaction_hash}"


def build_data_entries(code: str, total: int, fingerprint: str) -> list[tuple[str, bytes]]:
    """Data entries written on-chain. Values stay within Stellar's 64-byte cap."""
    code = code[:8].upper()
    short_fp = fingerprint[:16]
    return [
        (f"cl_{code}_fp", fingerprint[:MAX_DATA_VALUE].encode()),
        (f"cl_{code}_id", f"{short_fp}:{total}".encode()[:MAX_DATA_VALUE]),
    ]


def attest(
    code: str,
    total: int,
    fingerprint: str,
    secret: str | None = None,
    horizon_url: str = HORIZON_TESTNET,
) -> Attestation:
    secret = secret or os.environ.get("CHAINLENS_SECRET", "")
    if not secret:
        raise ValueError(
            "No Stellar secret. Pass --secret or set CHAINLENS_SECRET. "
            "Use a throwaway testnet account — never a mainnet key."
        )
    kp = Keypair.from_secret(secret)
    server = Server(horizon_url)
    account = server.load_account(kp.public_key)

    tx = TransactionBuilder(
        source_account=account,
        network_passphrase=Network.TESTNET_NETWORK_PASSPHRASE,
        base_fee=100,
    )
    for name, value in build_data_entries(code, total, fingerprint):
        tx.append_operation(ManageData(data_name=name, data_value=value))
    tx.set_timeout(300)
    built = tx.build()
    built.sign(kp)
    response = server.submit_transaction(built)

    entries = build_data_entries(code, total, fingerprint)
    return Attestation(
        transaction_hash=str(response["hash"]),
        account=kp.public_key,
        ledger=int(response.get("ledger", 0)),
        data_name=entries[0][0],
        data_value=fingerprint,
        network_passphrase=Network.TESTNET_NETWORK_PASSPHRASE,
    )


def generate_funded_account(horizon_url: str = HORIZON_TESTNET) -> str:
    """Create and friendbot-fund a throwaway testnet account. Returns its secret."""
    import requests

    kp = Keypair.random()
    r = requests.get("https://friendbot.stellar.org", params={"addr": kp.public_key}, timeout=30)
    r.raise_for_status()
    return kp.secret


@dataclass(frozen=True)
class OnChainAttestation:
    code: str
    fingerprint: str
    short_id: str
    score: int
    data_name: str


def decode_data_entries(operations: list[dict[str, Any]], code: str | None = None) -> OnChainAttestation:
    """Recover the fingerprint written by ``build_data_entries`` from Horizon operations.

    Horizon returns ``manage_data`` values as base64 strings. This is the exact
    inverse of the write path, kept here so judges can run one command instead of
    hand-decoding JSON.
    """
    code = code[:8].upper() if code else None
    fp_name = f"cl_{code}_fp" if code else None
    id_name = f"cl_{code}_id" if code else None

    fp_entry: tuple[str, str] | None = None
    id_entry: tuple[str, str] | None = None

    for op in operations:
        if op.get("type") != "manage_data":
            continue
        name = str(op.get("name", ""))
        try:
            value = base64.b64decode(str(op.get("value", "")), validate=True).decode("utf-8")
        except Exception:  # noqa: BLE001 - unrelated manage_data entries are common
            continue
        if (fp_name and name == fp_name) or (not fp_name and name.endswith("_fp")):
            fp_entry = (name, value)
        elif (id_name and name == id_name) or (not id_name and name.endswith("_id")):
            id_entry = (name, value)

    if fp_entry is None:
        raise ValueError(
            f"No ChainLens manage_data entry found{'' if not code else f' for {code}'}."
        )
    if id_entry is None:
        raise ValueError(f"Missing companion entry for {fp_entry[0]}.")

    short_id, sep, score_text = id_entry[1].partition(":")
    if not sep or not score_text.isdigit():
        raise ValueError(f"Malformed ChainLens id entry: {id_entry[1]!r}")
    actual_code = fp_entry[0][3:-3] if fp_entry[0].startswith("cl_") and fp_entry[0].endswith("_fp") else ""
    return OnChainAttestation(
        code=actual_code,
        fingerprint=fp_entry[1],
        short_id=short_id,
        score=int(score_text),
        data_name=fp_entry[0],
    )


def fetch_onchain_attestation(
    tx_hash: str,
    code: str | None = None,
    horizon_url: str = HORIZON_TESTNET,
    timeout: int = 20,
) -> tuple[OnChainAttestation, dict[str, Any]]:
    """Fetch a transaction and its operations from Horizon, then decode the anchor."""
    import requests

    session = requests.Session()
    session.headers["User-Agent"] = "chainlens/1.0 (+hackathon verifier)"

    def get_json(url: str, params: dict | None = None) -> dict[str, Any]:
        last: Exception | None = None
        for attempt in range(3):
            try:
                r = session.get(url, params=params, timeout=timeout)
                if r.status_code == 429 or r.status_code >= 500:
                    last = RuntimeError(f"HTTP {r.status_code}")
                else:
                    r.raise_for_status()
                    return r.json()
            except Exception as exc:  # noqa: BLE001 - proxy and TLS errors vary
                last = exc
            if attempt < 2:
                time.sleep(0.8 * (attempt + 1))
        raise RuntimeError(f"Horizon unavailable after 3 attempts: {last}")

    tx_url = f"{horizon_url}/transactions/{tx_hash}"
    tx = get_json(tx_url)
    ops = get_json(f"{tx_url}/operations", params={"limit": 200})
    records = ops.get("_embedded", {}).get("records", [])
    return decode_data_entries(records, code=code), tx
