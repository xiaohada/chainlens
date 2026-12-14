from chainlens.fingerprint import canonical_json, fingerprint_payload, sha256_text


def test_canonical_json_sorts_keys_and_removes_whitespace():
    assert canonical_json({"b": 1, "a": 2}) == '{"a":2,"b":1}'


def test_fingerprint_is_order_independent():
    a = {"asset": "USDC:GABC", "scores": {"a": 1, "b": 2}, "total": 3}
    b = {"total": 3, "scores": {"b": 2, "a": 1}, "asset": "USDC:GABC"}
    assert fingerprint_payload(a) == fingerprint_payload(b)


def test_fingerprint_is_64_hex_chars():
    fp = fingerprint_payload({"x": 1})
    assert len(fp) == 64
    int(fp, 16)


def test_fingerprint_changes_with_content():
    assert fingerprint_payload({"x": 1}) != fingerprint_payload({"x": 2})


def test_sha256_known_vector():
    # sha256("abc")
    assert sha256_text("abc") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
