import pytest

from chainlens.models import AssetRef
from chainlens.attest import build_data_entries

REAL_ISSUER = "GA5ZSEJYB37JRC5AVCIA5MOP4RHTM335X2KGX3IHOJAPP5RE34K4KZVN"


def test_parse_valid_asset():
    ref = AssetRef.parse(f"usdc:{REAL_ISSUER.lower()}")
    assert ref.code == "USDC"
    assert ref.issuer == REAL_ISSUER
    assert ref.canonical == f"USDC:{REAL_ISSUER}"


def test_parse_rejects_missing_issuer():
    with pytest.raises(ValueError):
        AssetRef.parse("USDC")


def test_parse_rejects_short_issuer():
    with pytest.raises(ValueError):
        AssetRef.parse("USDC:GABC")


def test_data_entries_fit_stellar_limits():
    fp = "a" * 64
    entries = build_data_entries("USDC", 70, fp)
    assert len(entries) == 2
    for name, value in entries:
        assert len(name.encode()) <= 64
        assert 0 < len(value) <= 64


def test_data_entries_embed_fingerprint_and_score():
    fp = "abcdef0123456789" + "0" * 48
    entries = dict(build_data_entries("USDC", 70, fp))
    assert entries["cl_USDC_fp"] == fp.encode()
    assert b"abcdef0123456789:70" == entries["cl_USDC_id"]
