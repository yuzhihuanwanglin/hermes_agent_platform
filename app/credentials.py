from cryptography.fernet import Fernet, InvalidToken

from app.config import settings


class CredentialEncryptionError(RuntimeError):
    pass


def _fernet_for(key: str, *, source: str) -> Fernet:
    try:
        return Fernet(key.encode("ascii"))
    except (ValueError, UnicodeEncodeError) as exc:
        raise CredentialEncryptionError(
            f"{source} is not a valid Fernet key (it must be 32 url-safe base64-encoded bytes)"
        ) from exc


def active_key_version() -> str:
    """The version stamped on every credential written from now on."""
    return settings.model_credential_key_version


def _legacy_keys() -> dict[str, str]:
    entries = {}
    for item in settings.model_credential_legacy_keys.split(","):
        item = item.strip()
        if not item:
            continue
        version, _, key = item.partition("=")
        if version.strip() and key.strip():
            entries[version.strip()] = key.strip()
    return entries


def _key_for_version(version: str | None) -> tuple[str, str]:
    """Which configured key decrypts a row, named in the error if none does.

    A row written under the active version needs no bookkeeping, so a null version means "active".
    Anything else has to appear in MODEL_CREDENTIAL_LEGACY_KEYS: reading the row with the active
    key instead would turn a rotation into a permanently undecryptable credential.
    """
    wanted = (version or "").strip() or settings.model_credential_key_version
    if wanted == settings.model_credential_key_version:
        if not settings.model_credential_encryption_key:
            raise CredentialEncryptionError(
                "MODEL_CREDENTIAL_ENCRYPTION_KEY is not configured"
            )
        return settings.model_credential_encryption_key, "MODEL_CREDENTIAL_ENCRYPTION_KEY"
    legacy = _legacy_keys().get(wanted)
    if legacy is None:
        raise CredentialEncryptionError(
            f"Stored credential is encrypted under key version '{wanted}', which is not in "
            f"MODEL_CREDENTIAL_LEGACY_KEYS (configured versions: "
            f"{', '.join(sorted(_legacy_keys())) or 'none'}; the active version is "
            f"'{settings.model_credential_key_version}')"
        )
    return legacy, f"MODEL_CREDENTIAL_LEGACY_KEYS entry '{wanted}'"


def encrypt_credential(value: str) -> str:
    if not value:
        raise ValueError("Credential must not be empty")
    key, source = _key_for_version(None)
    return _fernet_for(key, source=source).encrypt(value.encode("utf-8")).decode("ascii")


def decrypt_credential(value: str, key_version: str | None = None) -> str:
    key, source = _key_for_version(key_version)
    try:
        return _fernet_for(key, source=source).decrypt(value.encode("ascii")).decode("utf-8")
    except (InvalidToken, UnicodeEncodeError, UnicodeDecodeError) as exc:
        raise CredentialEncryptionError(
            f"Stored model credential could not be decrypted with {source} "
            f"(key version '{key_version or settings.model_credential_key_version}')"
        ) from exc
