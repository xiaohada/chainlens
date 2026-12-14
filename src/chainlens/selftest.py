"""Offline deterministic self-checks (no network, no pytest needed)."""

from __future__ import annotations

from .fingerprint import fingerprint_payload
from .models import (
    Adoption,
    AssetRef,
    Evidence,
    IssuerControls,
    Liquidity,
    StellarToml,
)
from .scoring import assess, verdict_for


def _evidence(
    *,
    code: str = "USDC",
    issuer: str = "G" + "A" * 55,
    authorized: int = 0,
    toml: StellarToml | None = None,
    controls: IssuerControls | None = None,
    liquidity: Liquidity | None = None,
) -> Evidence:
    return Evidence(
        ref=AssetRef(code=code, issuer=issuer),
        controls=controls or IssuerControls(),
        toml=toml or StellarToml(),
        adoption=Adoption(authorized_accounts=authorized),
        liquidity=liquidity or Liquidity(),
    )


def run_selfcheck() -> int:
    checks: list[tuple[str, bool]] = []

    # 1. fingerprint is stable across key order and independent of timestamps.
    p1 = {"b": 1, "a": {"z": 2, "y": 3}}
    p2 = {"a": {"y": 3, "z": 2}, "b": 1}
    checks.append(("canonical fingerprint is order-independent", fingerprint_payload(p1) == fingerprint_payload(p2)))

    # 2. Verified mainstream asset scores high; ghost asset scores low.
    real = assess(
        _evidence(
            authorized=2_645_738,
            toml=StellarToml(
                reachable=True,
                home_domain="circle.com",
                org_name="Circle Internet Financial, LLC",
                asset_declared=True,
                issuer_in_accounts=True,
                anchored=True,
                anchor_asset_type=" fiat",
            ),
            liquidity=Liquidity(orderbook_exists=True, bid_count=15, ask_count=15, best_bid="0.999", best_ask="1.001"),
        )
    )
    ghost = assess(_evidence(authorized=1))
    checks.append((f"credible asset scores >=85 (got {real.total})", real.total >= 85))
    checks.append((f"ghost asset scores <40 (got {ghost.total})", ghost.total < 40))
    checks.append(("verdict labels are consistent", real.verdict == "verified-mainstream" and ghost.verdict == "high-risk"))

    # 3. Clawback and revocation actually reduce the control score.
    safe = assess(_evidence()).dimensions[2].score
    risky = assess(_evidence(controls=IssuerControls(auth_clawback_enabled=True, auth_revocable=True))).dimensions[2].score
    checks.append((f"clawback+revocable lowers control score ({safe}->{risky})", risky < safe))

    # 4. Verdict thresholds are monotonic.
    checks.append(("verdict thresholds monotonic", [verdict_for(x) for x in (0, 50, 70, 90)] == ["high-risk", "needs-review", "credible", "verified-mainstream"]))

    # 5. parse validation.
    try:
        AssetRef.parse("USDC")
        parsed_bad = False
    except ValueError:
        parsed_bad = True
    checks.append(("bad asset ref rejected", parsed_bad))

    print()
    print("  ChainLens offline self-check")
    print("  " + "-" * 56)
    for name, ok in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
    failed = sum(1 for _, ok in checks if not ok)
    print("  " + "-" * 56)
    print(f"  {len(checks) - failed}/{len(checks)} checks passed")
    print()
    return 0 if failed == 0 else 1
