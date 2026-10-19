from app.security.signing import TokenSigner, verify_with_public_key


def test_signed_token_can_be_verified_with_public_key(private_key_b64: str) -> None:
    signer = TokenSigner(private_key_b64)
    token = signer.sign({"schema": 1, "type": "trial", "trial_id": "abc"})
    payload = verify_with_public_key(token, signer.public_key_b64)
    assert payload["type"] == "trial"
    assert payload["trial_id"] == "abc"
