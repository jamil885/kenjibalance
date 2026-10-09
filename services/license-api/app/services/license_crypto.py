from cryptography.fernet import Fernet, InvalidToken


class LicenseKeyCipher:
    def __init__(self, key: str) -> None:
        try:
            self.fernet = Fernet(key.encode("ascii"))
        except Exception as exc:
            raise ValueError("LICENSE_ENCRYPTION_KEY is not a valid Fernet key") from exc

    def encrypt(self, license_key: str) -> str:
        return self.fernet.encrypt(license_key.strip().encode("utf-8")).decode("ascii")

    def decrypt(self, ciphertext: str) -> str:
        try:
            return self.fernet.decrypt(ciphertext.encode("ascii")).decode("utf-8")
        except InvalidToken as exc:
            raise ValueError("stored license key cannot be decrypted") from exc
