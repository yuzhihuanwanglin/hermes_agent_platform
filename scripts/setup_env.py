import base64
import os
import secrets
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / ".env.example"
TARGET = ROOT / ".env"


def main() -> None:
    if TARGET.exists():
        raise SystemExit(".env already exists; refusing to overwrite it")

    generated = {
        "ADMIN_API_KEY": secrets.token_urlsafe(48),
        "OPENCODE_PASSWORD": secrets.token_urlsafe(32),
        "MODEL_CREDENTIAL_ENCRYPTION_KEY": base64.urlsafe_b64encode(
            secrets.token_bytes(32)
        ).decode("ascii"),
    }
    optional = {
        "POSTGRES_PASSWORD": secrets.token_urlsafe(24),
    }
    lines = TEMPLATE.read_text(encoding="utf-8").splitlines()
    output = []
    replaced = set()
    for line in lines:
        key, separator, _value = line.partition("=")
        if separator and key in generated:
            output.append(f"{key}={generated[key]}")
            replaced.add(key)
        elif separator and key in optional:
            output.append(f"{key}={optional[key]}")
        else:
            output.append(line)
    if replaced != generated.keys():
        raise RuntimeError("The .env.example template is missing a required secret setting")

    fd = os.open(TARGET, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as env_file:
        env_file.write("\n".join(output) + "\n")
    print("Created .env with generated secrets; values were not displayed.")


if __name__ == "__main__":
    main()
