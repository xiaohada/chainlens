"""Data structures shared across ChainLens.

Everything here is deliberately plain and serialisable: a report is built
from these objects, hashed into a fingerprint, and optionally written to
Stellar. Keeping the shape stable is what makes a fingerprint reproducible.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass(frozen=True)
class AssetRef:
    """A Stellar asset identified by code + issuer account."""

    code: str
    issuer: str
    network: str = "mainnet"

    @property
    def canonical(self) -> str:
        return f"{self.code}:{self.issuer}"

    @classmethod
    def parse(cls, text: str, network: str = "mainnet") -> "AssetRef":
        text = text.strip()
        if ":" not in text:
            raise ValueError(
                f"Expected CODE:ISSUER, got {text!r}. "
                "Example: USDC:GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN"
            )
        code, issuer = text.split(":", 1)
        code, issuer = code.strip().upper(), issuer.strip().upper()
        if not code or len(issuer) != 56:
            raise ValueError(f"Invalid asset reference {text!r}: issuer must be a 56-char G... account")
        return cls(code=code, issuer=issuer, network=network)


@dataclass(frozen=True)
class IssuerControls:
    """Flags set on the issuing account. These are the asset's real rules."""

    auth_required: bool = False
    auth_revocable: bool = False
    auth_immutable: bool = False
    auth_clawback_enabled: bool = False


@dataclass(frozen=True)
class StellarToml:
    """Facts read from https://<home_domain>/.well-known/stellar.toml."""

    reachable: bool = False
    home_domain: str = ""
    org_name: str = ""
    org_url: str = ""
    asset_declared: bool = False
    issuer_in_accounts: bool = False
    anchored: bool = False
    anchor_asset_type: str = ""


@dataclass(frozen=True)
class Adoption:
    authorized_accounts: int = 0
    unauthorized_accounts: int = 0
    authorized_to_maintain_liabilities: int = 0


@dataclass(frozen=True)
class Liquidity:
    orderbook_exists: bool = False
    bid_count: int = 0
    ask_count: int = 0
    best_bid: str = ""
    best_ask: str = ""
    trades_observed: int = 0


@dataclass(frozen=True)
class Evidence:
    """Everything observed on-chain / from the issuer domain."""

    ref: AssetRef
    controls: IssuerControls
    toml: StellarToml
    adoption: Adoption
    liquidity: Liquidity
    asset_record_found: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "asset": self.ref.canonical,
            "network": self.ref.network,
            "asset_record_found": self.asset_record_found,
            "controls": asdict(self.controls),
            "toml": asdict(self.toml),
            "adoption": asdict(self.adoption),
            "liquidity": asdict(self.liquidity),
        }


@dataclass(frozen=True)
class Dimension:
    key: str
    label: str
    score: int
    max_score: int
    reasons: tuple[str, ...] = field(default_factory=tuple)

    @property
    def ratio(self) -> float:
        return self.score / self.max_score if self.max_score else 0.0


@dataclass(frozen=True)
class Report:
    evidence: Evidence
    dimensions: tuple[Dimension, ...]
    total: int
    verdict: str
    generated_at: str = ""

    def dimensions_dict(self) -> list[dict[str, Any]]:
        return [
            {
                "key": d.key,
                "label": d.label,
                "score": d.score,
                "max": d.max_score,
                "reasons": list(d.reasons),
            }
            for d in self.dimensions
        ]

    def stable_payload(self) -> dict[str, Any]:
        """Fields that define the identity of this assessment.

        Timestamps are excluded on purpose: the same evidence must always
        produce the same fingerprint, no matter when it is recomputed.
        """
        return {
            "schema": "chainlens/report/v1",
            "evidence": self.evidence.to_dict(),
            "scores": {d.key: d.score for d in self.dimensions},
            "total": self.total,
            "verdict": self.verdict,
        }
