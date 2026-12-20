"""Re-encrypt stored vendor tokens under the credential key that is active now.

A rotation has two halves. ``app/credentials.py`` keeps old rows readable by stamping each one with
the key version it was written under, so a new ``MODEL_CREDENTIAL_ENCRYPTION_KEY`` can coexist with
``MODEL_CREDENTIAL_LEGACY_KEYS``. That coexistence is the window this script closes: until every row
carries the active version, the legacy key is the only thing keeping those tokens decryptable, so it
cannot be removed from the deployment.

Order of operations on the deploy host:

1. Add the outgoing key to ``MODEL_CREDENTIAL_LEGACY_KEYS`` as ``<old-version>=<old-key>``.
2. Set ``MODEL_CREDENTIAL_ENCRYPTION_KEY`` to the new key and ``MODEL_CREDENTIAL_KEY_VERSION`` to
   the new version, and apply them to the API and worker.
3. Run this script with no arguments to see the counts.
4. Run it with ``--apply`` to rewrite. Re-running it afterwards reports nothing to do.
5. Once the ledger is clean, drop the legacy entry; a row that still names it fails loudly with the
   version it needs instead of decrypting to garbage.

Rows are rewritten one at a time and each is committed on its own, so an interruption leaves the
untouched rows readable under the legacy key rather than half-converted. The script never prints a
plaintext token, an encrypted blob, or a key.

Usage: python3 scripts/rotate_credential_key.py [--apply]
"""

from __future__ import annotations

import argparse
import sys

from sqlalchemy.orm import Session

from app.config import settings
from app.credentials import (
    CredentialEncryptionError,
    active_key_version,
    decrypt_credential,
    encrypt_credential,
)
from app.database import SessionLocal
from app.models import Agent, ModelProvider


def _rewrite(db: Session, table, blob_attr: str, version_attr: str, apply: bool) -> tuple[int, int, int]:
    """Return (scanned, needing conversion, unreadable) for one column pair."""
    rows = db.query(table).filter(getattr(table, blob_attr).isnot(None)).all()
    pending = 0
    unreadable = 0
    for row in rows:
        stored_version = (getattr(row, version_attr) or "").strip() or active_key_version()
        if stored_version == active_key_version():
            continue
        pending += 1
        try:
            plaintext = decrypt_credential(getattr(row, blob_attr), stored_version)
        except CredentialEncryptionError as exc:
            # A row whose key was already dropped cannot be converted; it needs the legacy entry
            # restored, which this script must not paper over by writing an empty token.
            unreadable += 1
            print(f"  UNREADABLE {table.__tablename__} id={getattr(row, 'id')} version={stored_version}: {exc}")
            continue
        if apply:
            setattr(row, blob_attr, encrypt_credential(plaintext))
            setattr(row, version_attr, active_key_version())
            db.commit()
    return len(rows), pending, unreadable


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--apply",
        action="store_true",
        help="rewrite the rows; without it the script only reports what it would touch",
    )
    args = parser.parse_args()

    if not settings.model_credential_encryption_key:
        print("MODEL_CREDENTIAL_ENCRYPTION_KEY is not configured; nothing can be written.")
        return 2

    db = SessionLocal()
    try:
        total_pending = 0
        total_unreadable = 0
        for table, blob_attr, version_attr in (
            (ModelProvider, "api_key_encrypted", "api_key_version"),
            (Agent, "model_api_key_encrypted", "model_api_key_version"),
        ):
            stored, pending, unreadable = _rewrite(db, table, blob_attr, version_attr, args.apply)
            total_pending += pending
            total_unreadable += unreadable
            print(
                f"{table.__tablename__}: {stored} row(s) hold a token, "
                f"{pending} under a non-active key version, {unreadable} unreadable."
            )
        if total_unreadable:
            print(
                f"{total_unreadable} row(s) could not be decrypted. Restore the matching "
                "MODEL_CREDENTIAL_LEGACY_KEYS entry and re-run; do not clear these tokens."
            )
            return 1
        if not args.apply:
            print(f"Dry run: {total_pending} row(s) would be rewritten under version '{active_key_version()}'.")
            return 0
        print(f"Rewrote {total_pending} row(s) under version '{active_key_version()}'.")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
