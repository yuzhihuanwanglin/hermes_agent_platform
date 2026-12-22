"""Reconcile each Agent's registered workspace against the runtime container's real bind mount.

The administrator's deploy-time manual check (checklist line 63). The API can prove a path is inside
``OPENCODE_WORKSPACE_ROOT`` and that a runtime answers, but it cannot see which host directory the
container actually mounted -- if that is the wrong directory, two Agents work in each other's files
and nothing in the platform notices. This script reads both sides and reports.

Read-only: one ``SELECT`` over ``agents`` plus ``docker ps`` / ``docker inspect``. It creates nothing,
starts nothing, and never sends a credential.

Verdicts per Agent, and what each one costs the exit code:

  OK        the container serving this Agent's host mounts a source directory that contains the
            registered workspace, read-write, at the mount point the platform builds paths against
  DRIFT     the two sides contradict each other (wrong mount point, read-only, path escapes the root)
  UNPROVEN  nothing to contradict yet, but it could not be observed here (no such container running,
            or the mount source is not a path on this machine)

Exit 0 = every bound Agent is OK. Exit 1 = at least one DRIFT or UNPROVEN. Exit 2 = the script could
not read its inputs at all (no docker client, daemon unreachable, database unreachable) -- "cannot
run" is reported separately from "ran and found nothing provable", because a deploy that treats the
two alike reads as verified.

Usage: python3 scripts/check_workspace_mounts.py [--project NAME] [--json]
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from app.config import settings
from app.database import SessionLocal
from app.models import Agent

# ``docker inspect`` on a host with many containers returns a lot of JSON; the daemon answers this in
# well under a second, so the ceiling is a hung socket rather than expected work.
DOCKER_TIMEOUT_SECONDS = 20


@dataclass
class Row:
    agent_id: str
    agent_name: str
    registered: str
    runtime_host: str
    verdict: str = "UNPROVEN"
    detail: str = ""
    container: str | None = None
    mount_source: str | None = None
    host_path: str | None = None

    def fields(self) -> dict[str, str | None]:
        return {
            "agent_id": self.agent_id,
            "agent_name": self.agent_name,
            "registered_workspace": self.registered,
            "runtime_host": self.runtime_host,
            "container": self.container,
            "mount_source": self.mount_source,
            "host_path": self.host_path,
            "verdict": self.verdict,
            "detail": self.detail,
        }


@dataclass
class Container:
    """The parts of ``docker inspect`` output that identify a runtime and where it mounted things."""

    name: str
    aliases: set[str] = field(default_factory=set)
    mounts: list[dict] = field(default_factory=list)

    def mount_for(self, destination: str) -> dict | None:
        for mount in self.mounts:
            if mount.get("Destination") == destination:
                return mount
        return None


def _run(args: list[str]) -> tuple[int, str, str]:
    """Run one docker command with no shell, so no stored value is ever interpolated into a command."""
    proc = subprocess.run(args, capture_output=True, text=True, timeout=DOCKER_TIMEOUT_SECONDS)
    return proc.returncode, proc.stdout, proc.stderr


def running_containers(project: str | None) -> list[Container]:
    code, out, err = _run(["docker", "ps", "--quiet"])
    if code != 0:
        raise RuntimeError(f"docker ps failed: {err.strip()[:200]}")
    ids = out.split()
    if not ids:
        return []
    code, out, err = _run(["docker", "inspect", *ids])
    if code != 0:
        raise RuntimeError(f"docker inspect failed: {err.strip()[:200]}")
    containers: list[Container] = []
    for doc in json.loads(out):
        labels = (doc.get("Config") or {}).get("Labels") or {}
        name = (doc.get("Name") or "").lstrip("/")
        # Compose labels carry the service name and project even when the container name is
        # ambiguous (a project name containing a hyphen cannot be split back out of the name), and
        # the network aliases are what a peer URL actually resolves against.
        compose_project = labels.get("com.docker.compose.project") or ""
        if project and compose_project != project:
            continue
        networks = (doc.get("NetworkSettings") or {}).get("Networks") or {}
        aliases = {name, labels.get("com.docker.compose.service") or ""}
        for entry in networks.values():
            aliases.update(entry.get("Aliases") or [])
        containers.append(
            Container(name=name, aliases={a.lower() for a in aliases if a}, mounts=doc.get("Mounts") or [])
        )
    return containers


def grade(row: Row, container: Container | None, mount_destination: str) -> Row:
    """Fill in the verdict from what the container actually mounted."""
    if container is None:
        row.verdict = "UNPROVEN"
        row.detail = f"no running container on this host resolves as '{row.runtime_host}'"
        return row
    row.container = container.name
    mount = container.mount_for(mount_destination)
    if mount is None:
        destinations = ", ".join(sorted(str(m.get("Destination")) for m in container.mounts)) or "none"
        row.verdict = "DRIFT"
        row.detail = f"{container.name} mounts no volume at {mount_destination} (has: {destinations})"
        return row
    source = str(mount.get("Source") or "")
    row.mount_source = source or None
    if not mount.get("RW", True):
        row.verdict = "DRIFT"
        row.detail = f"{container.name} mounts {source} read-only; coding tasks write there"
        return row
    if not source:
        row.verdict = "UNPROVEN"
        row.detail = f"mount at {mount_destination} reports no host source (named volume or remote engine)"
        return row
    host_dir = Path(source) / row.registered
    if not Path(source).is_dir():
        # The root the container mounted is not a path on this machine: the engine lives elsewhere,
        # so nothing here can prove or contradict the mapping.
        row.verdict = "UNPROVEN"
        row.detail = f"{source} (the mounted root) is not a directory on this machine"
        return row
    if not host_dir.exists():
        # The bind endpoint only stores a path that exists under the root, so an absent child means
        # it was removed afterwards -- and a coding task for this Agent has nowhere to work.
        row.verdict = "DRIFT"
        row.detail = f"{host_dir} does not exist inside the mounted root {source}"
        return row
    if not host_dir.is_dir():
        row.verdict = "DRIFT"
        row.detail = f"{host_dir} exists but is not a directory"
        return row
    # A bind source may itself be a symlink, so compare resolved paths before claiming a match.
    resolved_root = Path(source).resolve()
    resolved_workspace = host_dir.resolve()
    row.host_path = str(resolved_workspace)
    if not resolved_workspace.is_relative_to(resolved_root):
        row.verdict = "DRIFT"
        row.detail = f"{resolved_workspace} escapes the mounted root {resolved_root}"
        return row
    row.verdict = "OK"
    row.detail = f"{container.name} mounts {resolved_workspace} at {mount_destination} read-write"
    return row


def registration_drift(registered: str, host: str, allowed_hosts: set[str]) -> str | None:
    """The two rules the bind endpoint enforces, re-read from the stored row rather than trusted.

    A row written before those rules, or around them, would otherwise be graded as if it still
    obeyed them. Returns the finding, or None when the row is shaped as the endpoint would store it.
    """
    if not registered or registered.startswith("/") or ".." in Path(registered).parts:
        return f"registered workspace {registered!r} is not a relative path inside the root"
    if host not in allowed_hosts:
        return (
            f"runtime host '{host}' is not in OPENCODE_RUNTIME_HOSTS "
            f"({', '.join(sorted(allowed_hosts)) or 'none configured'})"
        )
    return None


def collect() -> tuple[list[tuple[Row, str | None]], str]:
    """One entry per coding-enabled Agent: (row, runtime host), host None meaning already graded."""
    allowed_hosts = {
        host.strip().lower() for host in settings.opencode_runtime_hosts.split(",") if host.strip()
    }
    mount_destination = settings.opencode_workspace_mount
    entries: list[tuple[Row, str | None]] = []
    db = SessionLocal()
    try:
        agents = (
            db.query(Agent)
            .filter(Agent.coding_workspace.is_not(None), Agent.opencode_base_url.is_not(None))
            .order_by(Agent.name, Agent.id)
            .all()
        )
    finally:
        db.close()

    for agent in agents:
        registered = (agent.coding_workspace or "").strip()
        host = (urlsplit(agent.opencode_base_url or "").hostname or "").lower()
        row = Row(
            agent_id=agent.id,
            agent_name=agent.name,
            registered=registered,
            runtime_host=host,
            mount_source=None,
        )
        drift = registration_drift(registered, host, allowed_hosts)
        if drift is not None:
            row.verdict = "DRIFT"
            row.detail = drift
            entries.append((row, None))
            continue
        entries.append((row, host))
    return entries, mount_destination


def flag_shared_paths(graded: list[Row]) -> None:
    """Mark every Agent whose registered workspace resolves to a directory another Agent claims.

    This is the failure the check exists for: Compose mounts one shared root into every runtime, so
    distinct containers do not imply distinct directories, and the platform never reads the host side.
    """
    claimed: dict[str, list[Row]] = {}
    for row in graded:
        if row.host_path:
            claimed.setdefault(row.host_path, []).append(row)
    for path, owners in claimed.items():
        if len(owners) < 2:
            continue
        names = ", ".join(f"{r.agent_name} ({r.agent_id})" for r in owners)
        for row in owners:
            row.verdict = "DRIFT"
            row.detail = f"{path} is claimed by {len(owners)} Agents: {names}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--project", default=None, help="only consider containers in this compose project")
    parser.add_argument("--json", action="store_true", help="emit one JSON object per line instead of a table")
    args = parser.parse_args()

    if shutil.which("docker") is None:
        print("UNAVAILABLE: no docker client on PATH, so the bind mounts cannot be read")
        return 2
    try:
        entries, mount_destination = collect()
    except Exception as exc:  # a database that cannot be read is not a finding about the mounts
        print(f"UNAVAILABLE: cannot read the agent registry ({exc.__class__.__name__}: {str(exc)[:200]})")
        return 2
    try:
        containers = running_containers(args.project)
    except (RuntimeError, subprocess.TimeoutExpired, json.JSONDecodeError) as exc:
        print(f"UNAVAILABLE: cannot read container mounts ({str(exc)[:200]})")
        return 2

    if not entries:
        print("NOTE: no Agent has both a workspace and a runtime bound, so there is nothing to reconcile")
        return 0

    by_host: dict[str, Container] = {}
    for container in containers:
        for alias in container.aliases:
            by_host.setdefault(alias, container)

    graded: list[Row] = []
    for row, host in entries:
        if host is not None:
            grade(row, by_host.get(host), mount_destination)
        graded.append(row)

    # Two Agents reaching one host directory is the failure this whole check exists for.
    flag_shared_paths(graded)

    counts = {verdict: sum(1 for r in graded if r.verdict == verdict) for verdict in ("OK", "DRIFT", "UNPROVEN")}
    if args.json:
        for row in graded:
            print(json.dumps(row.fields(), ensure_ascii=False))
    else:
        print(f"  reconciling {len(graded)} bound Agent(s) against {len(containers)} running container(s), "
              f"mount point {mount_destination}")
        for row in graded:
            print(f"  {row.verdict:<9} {row.agent_name} ({row.agent_id}) workspace={row.registered} "
                  f"host={row.runtime_host} container={row.container or '-'} :: {row.detail}")
    print(f"RESULT OK={counts['OK']} DRIFT={counts['DRIFT']} UNPROVEN={counts['UNPROVEN']} "
          f"of {len(graded)} bound Agent(s)")
    if counts["DRIFT"] or counts["UNPROVEN"]:
        print("FAIL: every bound Agent must be proven against a real mount before a deploy is signed off")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
