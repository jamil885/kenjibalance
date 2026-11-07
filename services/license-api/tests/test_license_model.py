from app.models.license import License


def test_effective_device_limit_includes_extra_slots() -> None:
    license_row = License(
        provider_license_id="ls_123",
        email_hash=b"x" * 32,
        base_device_limit=2,
        extra_device_slots=3,
    )
    assert license_row.effective_device_limit == 5
