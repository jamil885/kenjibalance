from app.services.paddle_keys import generate_license_key


def test_key_has_kenjibalance_prefix():
    key = generate_license_key()
    assert key.startswith("KB-")
    assert len(key) > 40
    assert " " not in key


def test_keys_are_distinct():
    assert len({generate_license_key() for _ in range(100)}) == 100
