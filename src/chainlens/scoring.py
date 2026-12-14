"""Deterministic scoring model. Pure functions only — no network calls.

Four dimensions, 100 points total, chosen so the score answers one question:
"can I trust this asset string I was just handed?"

    issuer transparency   30   is there a verifiable stellar.toml + org?
    adoption              25   are real accounts actually holding it?
    control risk          20   can the issuer freeze or claw back my balance?
    liquidity evidence    25   is there a market, or is it a ghost asset?

Every branch returns the reason it fired, so a score is always explainable.
"""

from __future__ import annotations

import math

from .models import Evidence, Dimension, Report


def clamp(value: int, low: int = 0, high: int = 100) -> int:
    return max(low, min(high, value))


def score_transparency(ev: Evidence) -> Dimension:
    t = ev.toml
    score = 0
    reasons: list[str] = []

    if t.reachable:
        score += 8
        reasons.append("stellar.toml reachable at declared home domain")
    else:
        reasons.append("no reachable stellar.toml")

    if t.home_domain:
        score += 4
        reasons.append(f"home_domain set: {t.home_domain}")
    else:
        reasons.append("issuer has no home_domain set")

    if t.org_name:
        score += 5
        reasons.append(f"org name declared: {t.org_name}")
    else:
        reasons.append("no ORG_NAME in stellar.toml")

    if t.asset_declared:
        score += 6
        reasons.append("asset code+issuer declared in stellar.toml CURRENCIES")
    else:
        reasons.append("asset not declared in stellar.toml CURRENCIES")

    if t.issuer_in_accounts:
        score += 7
        reasons.append("issuer present in stellar.toml ACCOUNTS list")
    else:
        reasons.append("issuer absent from stellar.toml ACCOUNTS list")

    return Dimension("transparency", "Issuer transparency", score, 30, tuple(reasons))


def score_adoption(ev: Evidence) -> Dimension:
    n = ev.adoption.authorized_accounts
    # Log scale: 1 account ~ 0 pts, 1k ~ 13, 10k ~ 17, 1M ~ 25.
    if n <= 0:
        score = 0
    else:
        score = clamp(int(round(4.2 * math.log10(n))), 0, 25)

    reasons = [f"{n:,} authorized trustline accounts"]
    if n >= 100_000:
        reasons.append("broad distribution (>=100k holders)")
    elif n >= 1_000:
        reasons.append("meaningful holder base (>=1k)")
    elif n > 0:
        reasons.append("thin holder base — treat with caution")
    else:
        reasons.append("no holders found")

    unauth = ev.adoption.unauthorized_accounts
    if unauth:
        reasons.append(f"{unauth:,} unauthorized accounts")

    return Dimension("adoption", "Adoption", score, 25, tuple(reasons))


def score_control_risk(ev: Evidence) -> Dimension:
    c = ev.controls
    # Start safe, subtract for powers the issuer holds over your balance.
    score = 20
    reasons: list[str] = []

    if c.auth_clawback_enabled:
        score -= 12
        reasons.append("clawback enabled — issuer can seize balances (-12)")
    else:
        reasons.append("clawback disabled")

    if c.auth_revocable:
        score -= 5
        reasons.append("auth revocable — issuer can freeze trustlines (-5)")
    else:
        reasons.append("auth not revocable")

    if c.auth_required:
        score -= 3
        reasons.append("auth required — issuer gates who may hold (-3)")
    else:
        reasons.append("permissionless holding")

    if c.auth_immutable:
        score += 3
        reasons.append("flags immutable — issuer cannot add new controls (+3)")

    return Dimension("control_risk", "Control risk (higher=safer)", clamp(score), 20, tuple(reasons))


def score_liquidity(ev: Evidence) -> Dimension:
    liq = ev.liquidity
    score = 0
    reasons: list[str] = []

    if liq.orderbook_exists:
        score += 10
        reasons.append("orderbook exists with the native asset")
        depth = liq.bid_count + liq.ask_count
        if depth >= 20:
            score += 10
            reasons.append(f"orderbook depth {depth} levels (>=20)")
        elif depth >= 5:
            score += 6
            reasons.append(f"orderbook depth {depth} levels (>=5)")
        elif depth > 0:
            score += 3
            reasons.append(f"thin orderbook: {depth} levels")
        else:
            reasons.append("orderbook empty")
        if liq.best_bid and liq.best_ask:
            score += 5
            reasons.append("two-sided market (bid+ask present)")
        else:
            reasons.append("one-sided or no quote")
    else:
        reasons.append("no direct XLM orderbook found")

    # Trades count even without a book (stablecoins often trade against other assets).
    if liq.trades_observed:
        trade_pts = 10 if liq.trades_observed >= 10 else 6
        score += trade_pts
        reasons.append(
            f"{liq.trades_observed} recent trades observed (+{trade_pts})"
        )
    else:
        reasons.append("no recent trades observed")

    return Dimension("liquidity", "Liquidity evidence", clamp(score), 25, tuple(reasons))


def verdict_for(total: int) -> str:
    if total >= 85:
        return "verified-mainstream"
    if total >= 65:
        return "credible"
    if total >= 40:
        return "needs-review"
    return "high-risk"


def assess(evidence: Evidence) -> Report:
    dimensions = (
        score_transparency(evidence),
        score_adoption(evidence),
        score_control_risk(evidence),
        score_liquidity(evidence),
    )
    total = sum(d.score for d in dimensions)
    return Report(
        evidence=evidence,
        dimensions=dimensions,
        total=total,
        verdict=verdict_for(total),
    )
