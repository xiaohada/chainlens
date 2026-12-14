import pytest

from chainlens.models import (
    Adoption,
    AssetRef,
    Evidence,
    IssuerControls,
    Liquidity,
    StellarToml,
)
from chainlens.scoring import assess, score_control_risk, verdict_for


def make_evidence(**overrides) -> Evidence:
    defaults = dict(
        ref=AssetRef(code="USDC", issuer="G" + "A" * 55),
        controls=IssuerControls(),
        toml=StellarToml(),
        adoption=Adoption(authorized_accounts=0),
        liquidity=Liquidity(),
    )
    defaults.update(overrides)
    return Evidence(**defaults)


def test_verified_mainstream_asset_scores_high():
    ev = make_evidence(
        adoption=Adoption(authorized_accounts=2_645_738),
        toml=StellarToml(
            reachable=True,
            home_domain="circle.com",
            org_name="Circle Internet Financial, LLC",
            asset_declared=True,
            issuer_in_accounts=True,
            anchored=True,
            anchor_asset_type="fiat",
        ),
        liquidity=Liquidity(
            orderbook_exists=True, bid_count=15, ask_count=15,
            best_bid="0.999", best_ask="1.001", trades_observed=20,
        ),
    )
    report = assess(ev)
    assert report.total >= 85
    assert report.verdict == "verified-mainstream"
    assert len(report.dimensions) == 4


def test_ghost_asset_scores_low():
    report = assess(make_evidence(adoption=Adoption(authorized_accounts=1)))
    assert report.total < 40
    assert report.verdict == "high-risk"


def test_clawback_reduces_control_score():
    safe = score_control_risk(make_evidence()).score
    risky = score_control_risk(
        make_evidence(controls=IssuerControls(auth_clawback_enabled=True))
    ).score
    assert risky < safe


def test_revocable_reduces_control_score():
    safe = score_control_risk(make_evidence()).score
    risky = score_control_risk(
        make_evidence(controls=IssuerControls(auth_revocable=True))
    ).score
    assert risky < safe


def test_immutable_flags_improve_control_score():
    base = score_control_risk(make_evidence()).score
    improved = score_control_risk(
        make_evidence(controls=IssuerControls(auth_immutable=True))
    ).score
    assert improved > base


def test_adoption_is_logarithmic_not_linear():
    from chainlens.scoring import score_adoption

    small = score_adoption(make_evidence(adoption=Adoption(authorized_accounts=100))).score
    medium = score_adoption(make_evidence(adoption=Adoption(authorized_accounts=10_000))).score
    large = score_adoption(make_evidence(adoption=Adoption(authorized_accounts=1_000_000))).score
    assert small < medium < large
    assert large <= 25  # capped at dimension max
    # 100x more holders must not mean 100x more points: sub-linear by design.
    assert small >= 4 and medium <= 20


def test_trades_count_as_liquidity_without_orderbook():
    from chainlens.scoring import score_liquidity

    none = score_liquidity(make_evidence()).score
    with_trades = score_liquidity(
        make_evidence(liquidity=Liquidity(trades_observed=12))
    ).score
    assert with_trades > none


def test_dimensions_sum_to_total():
    report = assess(make_evidence(adoption=Adoption(authorized_accounts=5_000)))
    assert sum(d.score for d in report.dimensions) == report.total


@pytest.mark.parametrize(
    "score,expected",
    [
        (0, "high-risk"),
        (39, "high-risk"),
        (40, "needs-review"),
        (64, "needs-review"),
        (65, "credible"),
        (84, "credible"),
        (85, "verified-mainstream"),
        (100, "verified-mainstream"),
    ],
)
def test_verdict_thresholds(score, expected):
    assert verdict_for(score) == expected
