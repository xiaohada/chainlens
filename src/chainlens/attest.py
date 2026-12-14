"""Anchor a ChainLens fingerprint on the Stellar network.

A score is only as trustworthy as its provenance. ``attest`` writes the
fingerprint (and the asset it refers to) into a ``manage_data`` entry on a
testnet account, producing a transaction hash anyone can look up on a
public explorer. No secrets are stored by this package.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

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
