from cryptography.fernet import Fernet, InvalidToken

from app.config import settings


class CredentialEncryptionError(RuntimeError):
    pass


def _fernet() -> Fernet:
    key = settings.model_credential_encryption_key
    if not key:
        raise CredentialEncryptionError(
            "MODEL_CREDENTIAL_ENCRYPTION_KEY is not configured"
        )
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise CredentialEncryptionError(
            "MODEL_CREDENTIAL_ENCRYPTION_KEY must be a valid Fernet key"
        ) from exc


def encrypt_credential(value: str) -> str:
    if not value:
        raise ValueError("Credential must not be empty")
    return _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_credential(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeEncodeError, UnicodeDecodeError) as exc:
        raise CredentialEncryptionError(
            "Stored model credential could not be decrypted; check the encryption key"
        ) from exc
