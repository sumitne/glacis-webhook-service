from app.utils import canonical_json, payload_hash


def test_payload_hash_is_deterministic():
    payload = {"b": 2, "a": 1}
    assert payload_hash(payload) == payload_hash({"a": 1, "b": 2})


def test_payload_hash_differs_for_different_payloads():
    assert payload_hash({"id": 1}) != payload_hash({"id": 2})


def test_canonical_json_sorts_keys():
    assert canonical_json({"z": 1, "a": 2}) == '{"a":2,"z":1}'
