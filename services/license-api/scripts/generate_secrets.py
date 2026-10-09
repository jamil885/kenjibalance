import base64
import secrets

from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


private_key = Ed25519PrivateKey.generate()
private_raw = private_key.private_bytes(
    encoding=serialization.Encoding.Raw,
    format=serialization.PrivateFormat.Raw,
    encryption_algorithm=serialization.NoEncryption(),
)
public_raw = private_key.public_key().public_bytes(
    encoding=serialization.Encoding.Raw,
    format=serialization.PublicFormat.Raw,
)

print(f"EMAIL_HASH_PEPPER={secrets.token_urlsafe(48)}")
print(f"DEVICE_HASH_PEPPER={secrets.token_urlsafe(48)}")
print(f"OTP_PEPPER={secrets.token_urlsafe(48)}")
print(f"LICENSE_KEY_PEPPER={secrets.token_urlsafe(48)}")
print(f"LICENSE_ENCRYPTION_KEY={Fernet.generate_key().decode('ascii')}")
print(f"SIGNING_PRIVATE_KEY_B64={base64.b64encode(private_raw).decode('ascii')}")
print(f"KENJIBALANCE_LICENSE_PUBLIC_KEY_B64={base64.b64encode(public_raw).decode('ascii')}")
