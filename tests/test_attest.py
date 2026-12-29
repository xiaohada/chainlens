import base64

import pytest

from chainlens.attest import MAX_DATA_VALUE, build_data_entries, decode_data_entries

FP = "400d35dde798719ba0d19b311e466ddb32bf968d578f1ea5afda31dca08e3089"


def horizon_operations(entries, prefix=""):
    return [
        {
            "type": "manage_data",
            "name": name,
            "value": base64.b64encode(value).decode("ascii"),
        }
        for name, value in entries
    ] + [{"type": "create_account", "account": prefix}]


def test_manage_data_roundtrip():
    entries = build_data_entries("USDC", 80, FP)
    assert all(len(v) <= MAX_DATA_VALUE for _, v in entries)
    decoded = decode_data_entries(horizon_operations(entries), code="USDC")
    assert decoded.fingerprint == FP
    assert decoded.short_id == FP[:16]
    assert decoded.score == 80
    assert decoded.data_name == "cl_USDC_fp"


def test_decode_without_code_picks_the_chainlens_entries():
    entries = build_data_entries("EURC", 71, FP)
    ops = [{"type": "manage_data", "name": "someone_else", "value": base64.b64encode(b"x").decode()}]
    ops += horizon_operations(entries)
    decoded = decode_data_entries(ops)
    assert decoded.code == "EURC"
    assert decoded.fingerprint == FP


def test_decode_rejects_missing_entry():
    with pytest.raises(ValueError, match="No ChainLens"):
        decode_data_entries([{"type": "manage_data", "name": "other", "value": ""}], code="USDC")


def test_decode_rejects_malformed_id():
    entries = [("cl_USDC_fp", FP.encode()), ("cl_USDC_id", b"not-a-score")]
    with pytest.raises(ValueError, match="Malformed"):
        decode_data_entries(horizon_operations(entries), code="USDC")
