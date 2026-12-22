"""Reconcile every home that states a runtime switch onto the value the owner ruled.

The first key this check covered was ``ENFORCE_MODEL_CATALOG``, whose true value used to live only
in an out-of-repo env file while the in-repo homes said false, so the verdict a running container
applied could not be read from the repository (ledger §23.14.6 号 5). The same defect shape
recurs for every switch the platform reads at request time, so the table below holds them all.

``expected`` is a literal on purpose. Deriving it from ``app.config.settings`` would let a drifted
default grade itself correct.

Usage: python3 scripts/check_catalog_gate.py [repo_root]
The deploy host's env file is reconciled too when ``HERMES_DEPLOY_ENV`` points at it, or when
``~/.hermes-oc/deploy.env`` exists (skipped on machines without a deployment).
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

# Homes that must state every key, and the compose slots per key: one forwarding slot per service
# that reads the value. A switch with no slot cannot be moved from an env file at all.
ENV_TEMPLATES = (".env.example", "deploy/ecs.env.example")
COMPOSE_FILE = "docker-compose.yml"
# Homes that may omit a key, but must not contradict it when present.
OPTIONAL_FILES = (
    "deploy/docker-compose.agent2.example.yml",
    "deploy/docker-compose.ecs.yml",
    "demo/docker-compose.demo.yml",
)


@dataclass(frozen=True)
class Switch:
    key: str
    field: str
    expected: str
    slots: int
    why: str
    # A switch whose safe default differs from the value a deployment states: the code default is
    # graded against ``code_expected`` and every file home against ``expected``. Without the split
    # the check would demand that ``app/config.py`` carry the deployment's value, which is exactly
    # the unsafe direction for a switch that guards a spoofable header.
    code_expected: str | None = None
    # Homes that were ruled to omit this key, so absence there is not drift.
    ruled_out: tuple[str, ...] = ()


SWITCHES = (
    Switch("ENFORCE_MODEL_CATALOG", "enforce_model_catalog", "true", 2, "型号目录是否参与准入"),
    Switch("MARKETPLACE_GATE_ENABLED", "marketplace_gate_enabled", "true", 2, "订阅与配额闸是否拦截"),
    Switch(
        "MODEL_STREAM_INCLUDE_USAGE",
        "model_stream_include_usage",
        "true",
        2,
        "流式调用是否索要结尾用量帧",
    ),
    Switch(
        "WEBHOOK_ALLOW_PRIVATE_NETWORKS",
        "webhook_allow_private_networks",
        "false",
        2,
        "Webhook 是否放行内网／回环地址",
        # ``deploy/ecs.env.example`` was ruled to leave this key out: the code default is already the
        # mandatory value, so the public-cloud flavour template carries no line for it (that file's
        # own 12-20 note records the omission).
        ruled_out=("deploy/ecs.env.example",),
    ),
    Switch(
        "MODEL_PROVIDER_ALLOW_PRIVATE_NETWORKS",
        "model_provider_allow_private_networks",
        "false",
        2,
        "厂商端点是否允许指向内网／回环地址",
    ),
    Switch(
        "MODEL_CREDENTIAL_KEY_VERSION",
        "model_credential_key_version",
        "1",
        2,
        "凭证加密键的当前版本号（存量行按各行记录的版本解密）",
    ),
    Switch(
        "MODEL_CREDENTIAL_LEGACY_KEYS",
        "model_credential_legacy_keys",
        "",
        2,
        "轮换后仍需能解旧行的密钥表，空＝只有当前密钥可解",
    ),
    Switch(
        "OPENCODE_TURN_TIMEOUT_SECONDS",
        "opencode_turn_timeout_seconds",
        "240",
        2,
        "编码一轮的整轮墙钟预算（非首字节计时；超时后不自动重投厂商）",
    ),
    Switch(
        "AUTH_FAIL_STORE_URL",
        "auth_fail_store_url",
        "",
        1,
        "鉴权失败计数的共享存储地址，空＝每进程各算",
    ),
    Switch("AUTH_FAIL_WINDOW_SECONDS", "auth_fail_window_seconds", "60", 1, "鉴权失败限流窗口"),
    Switch("AUTH_ADMIN_FAIL_LIMIT", "auth_admin_fail_limit", "10", 1, "管理员档每地址拒绝次数上限"),
    Switch("AUTH_TENANT_FAIL_LIMIT", "auth_tenant_fail_limit", "30", 1, "租档每地址拒绝次数上限"),
    Switch(
        "TRUST_FORWARDED_FOR",
        "trust_forwarded_for",
        "true",
        1,
        "限流地址是否取 X-Forwarded-For",
        # A direct deployment must not trust a header any client can write, so the code default stays
        # false while the proxied deployments state true (``app/config.py`` comment above the field).
        code_expected="false",
    ),
)


def statements(text: str, key: str) -> tuple[list[str], list[str]]:
    """Return (declared values, lines in an unrecognised form) for one key in one file."""
    forward = re.compile(rf"{key}:\s*\$\{{{key}:-([^}}]*)\}}")
    # ``\S*`` rather than ``\S+``: for a switch whose mandated value is the empty string, ``KEY=`` is
    # the declaration. Grading it as absent would call an intentionally blank template line drift.
    plain = re.compile(rf"^{key}=(\S*)\s*$", re.MULTILINE)
    found = plain.findall(text) + forward.findall(text)
    recognised = {m.group(0) for m in forward.finditer(text)}
    stray = [
        line.strip()
        for line in text.splitlines()
        if key in line
        and not line.lstrip().startswith("#")
        and line.strip() not in recognised
        and not plain.match(line.strip())
        and not re.match(rf"{key}:\s*\$\{{{key}:-", line.strip())
    ]
    return [value.strip().lower() for value in found], stray


def code_default(code: str, field: str) -> str | None:
    literal = re.search(rf"^\s+{field}: (?:bool|int|float|str) = (\S+)\s*$", code, re.MULTILINE)
    if literal:
        return literal.group(1).strip().strip('"').lower()
    declared = re.search(rf"^\s+{field}: (?:bool|int|float|str) = Field\(default=(\S+?)[,)]", code, re.MULTILINE)
    return declared.group(1).strip().strip('"').lower() if declared else None


def check_switch(root: Path, switch: Switch, deploy_env: Path | None) -> list[str]:
    drift: list[str] = []
    code = (root / "app/config.py").read_text(encoding="utf-8")
    default = code_default(code, switch.field)
    wanted_default = switch.code_expected or switch.expected
    if default is None:
        drift.append(f"app/config.py: no `{switch.field}` default declaration")
    elif default != wanted_default:
        drift.append(f"app/config.py: code default is `{default}`, expected `{wanted_default}`")
    rows = [f"code={default}"]

    for rel in (*ENV_TEMPLATES, COMPOSE_FILE, *OPTIONAL_FILES):
        path = root / rel
        if not path.is_file():
            drift.append(f"{rel}: file absent")
            rows.append(f"{rel}=ABSENT")
            continue
        found, stray = statements(path.read_text(encoding="utf-8"), switch.key)
        # An overlay merges onto the base compose file, so a key it never mentions is inherited
        # rather than missing; it may still not state a contradicting value.
        omittable = rel in OPTIONAL_FILES or rel in switch.ruled_out
        least = 0 if omittable else (switch.slots if rel == COMPOSE_FILE else 1)
        if stray:
            drift.append(f"{rel}: unrecognised form {stray}")
        if len(found) < least:
            drift.append(f"{rel}: {len(found)} statement(s), expected >= {least}")
        if any(value != switch.expected for value in found):
            drift.append(f"{rel}: {found}, expected every one `{switch.expected}`")
        rows.append(f"{rel.split('/')[-1]}={len(found)}x{'/'.join(found) or 'none'}")

    if deploy_env is not None:
        found, stray = statements(deploy_env.read_text(encoding="utf-8"), switch.key)
        if stray or any(value != switch.expected for value in found):
            drift.append(f"{deploy_env}: {found or stray}, expected `{switch.expected}`")
        rows.append("deploy.env=" + ("/".join(found) if found else "unset"))

    state = "DRIFT" if drift else "OK  "
    graded = switch.expected
    if switch.code_expected and switch.code_expected != switch.expected:
        graded = f"deploy={switch.expected}／code={switch.code_expected}"
    print(f"  {state} {switch.key} = {graded} ({switch.why}): " + "; ".join(rows))
    return drift


def main(root: Path) -> int:
    candidate = Path(os.environ.get("HERMES_DEPLOY_ENV", Path.home() / ".hermes-oc/deploy.env"))
    deploy_env = candidate if candidate.is_file() else None
    print(
        f"  --   {candidate} "
        + ("reconciled" if deploy_env else "absent, out-of-repo leg not applicable here")
    )

    drift: list[str] = []
    for switch in SWITCHES:
        drift.extend(check_switch(root, switch, deploy_env))

    if drift:
        print(f"FAIL: {len(drift)} drift line(s) across {len(SWITCHES)} switch(es):")
        for line in drift:
            print(f"      - {line}")
        print("      Either converge every home onto the expected value, or change it here with the ruling.")
        return 1
    homes = len(ENV_TEMPLATES) + len(OPTIONAL_FILES) + 2
    print(f"PASS: all {len(SWITCHES)} switch(es) reconcile across {homes} homes")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()))
