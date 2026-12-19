"""Reconcile every home that states ``ENFORCE_MODEL_CATALOG`` onto one value.

The value used to be true only in an out-of-repo env file while the in-repo homes said false,
so the verdict a running container applies could not be read from the repository. This check is
the missing reconciliation (ledger §23.14.6 号 5); the value itself is decided by the owner.

``EXPECTED`` is a literal on purpose. Deriving it from ``app.config.settings`` would let a
drifted default grade itself correct.

Usage: python3 scripts/check_catalog_gate.py [repo_root]
The deploy host's env file is reconciled too when ``HERMES_DEPLOY_ENV`` points at it, or when
``~/.hermes-oc/deploy.env`` exists (skipped on machines without a deployment).
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

KEY = "ENFORCE_MODEL_CATALOG"
FIELD = "enforce_model_catalog"
EXPECTED = "true"
# Homes that must state the value, and the minimum number of times.
REQUIRED = {
    ".env.example": 1,
    "deploy/ecs.env.example": 1,
    "docker-compose.yml": 2,  # one forwarding slot per service that reads it: api and worker
}
# Homes that may omit the key, but must not contradict it when present.
OPTIONAL = [
    "deploy/docker-compose.agent2.example.yml",
    "deploy/docker-compose.ecs.yml",
    "demo/docker-compose.demo.yml",
]
FORWARD = re.compile(rf"{KEY}:\s*\$\{{{KEY}:-([A-Za-z]*)\}}")
PLAIN = re.compile(rf"^{KEY}=(\S+)\s*$", re.M)


def values(text: str) -> tuple[list[str], list[str]]:
    """Return (declared values, lines in an unrecognised form) for one file."""
    found = PLAIN.findall(text) + FORWARD.findall(text)
    stray = [line.strip() for line in text.splitlines()
             if KEY in line and line.strip() not in [m.group(0) for m in FORWARD.finditer(text)]
             and not re.match(rf"^{KEY}=(\S+)$", line.strip())
             and not re.match(rf"{KEY}:\s*\$\{{{KEY}:-", line.strip())
             and not line.lstrip().startswith("#")]
    return [v.lower() for v in found], stray


def main(root: Path) -> int:
    drift: list[str] = []

    code = (root / "app/config.py").read_text(encoding="utf-8")
    default = re.search(rf"^\s+{FIELD}: bool = (\w+)\s*$", code, re.M)
    if default is None:
        drift.append(f"app/config.py: no `{FIELD}: bool = ...` declaration")
    elif default.group(1).lower() != EXPECTED:
        drift.append(f"app/config.py: code default is `{default.group(1)}`, expected `{EXPECTED}`")
    print(f"  {'OK  ' if default and default.group(1).lower() == EXPECTED else 'DRIFT'} "
          f"app/config.py code default = {default.group(1) if default else 'MISSING'}")

    for rel in [*REQUIRED, *OPTIONAL]:
        path = root / rel
        if not path.is_file():
            drift.append(f"{rel}: file absent")
            print(f"  DRIFT {rel}: file absent")
            continue
        found, stray = values(path.read_text(encoding="utf-8"))
        least = REQUIRED.get(rel, 0)
        bad = stray or len(found) < least or any(v != EXPECTED for v in found)
        state = "DRIFT" if bad else "OK  "
        print(f"  {state} {rel}: {len(found)} statement(s) {found}"
              + (f" unrecognised form {stray}" if stray else ""))
        if bad:
            drift.append(f"{rel}: {len(found)} statement(s) {found}, expected >= {least} of `{EXPECTED}`"
                         + (f", unrecognised form {stray}" if stray else ""))

    deploy_env = Path(os.environ.get("HERMES_DEPLOY_ENV", Path.home() / ".hermes-oc/deploy.env"))
    if deploy_env.is_file():
        found, stray = values(deploy_env.read_text(encoding="utf-8"))
        bad = stray or any(v != EXPECTED for v in found)
        print(f"  {'DRIFT' if bad else 'OK  '} {deploy_env} (out of repo): {found}"
              + (f" unrecognised form {stray}" if stray else ""))
        if bad:
            drift.append(f"{deploy_env}: {found}, expected `{EXPECTED}`")
    else:
        print(f"  --   {deploy_env} absent, out-of-repo leg not applicable here")

    if drift:
        print(f"FAIL: {KEY} drifted in {len(drift)} home(s):")
        for line in drift:
            print(f"      - {line}")
        print(f"      Either converge every home onto `{EXPECTED}`, or change EXPECTED here with the ruling.")
        return 1
    print(f"PASS: {KEY} == {EXPECTED} in the code default, both compose slots, both env templates")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()))
