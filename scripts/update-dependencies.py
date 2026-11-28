#!/usr/bin/env python3
"""Refresh current Project Z default branches and stable external dependencies."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tomllib
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def run(*args):
    result = subprocess.run(args, cwd=ROOT, text=True, capture_output=True)
    if result.returncode:
        raise RuntimeError(f"{' '.join(args[:3])}: {result.stderr.strip()}")
    return result.stdout


@contextmanager
def build_lock():
    path = Path("/var/tmp/project-z-cargo-target/.project-z-cargo-owner.lock")
    if os.name != "posix" or not path.parent.exists():
        yield
        return
    import fcntl
    with path.open("a") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        yield


def latest(package):
    request = urllib.request.Request(f"https://crates.io/api/v1/crates/{package}", headers={"User-Agent": "bilibilive-dependencies/0.1 (+https://github.com/LIghtJUNction/bilibilive)"})
    with urllib.request.urlopen(request, timeout=30) as response:
        document = json.load(response)
    stable = document["crate"].get("max_stable_version")
    if not stable:
        raise RuntimeError(f"No stable registry version found for {package}")
    return stable


def git_packages(lock):
    packages = []
    for package in tomllib.loads(lock.decode())["package"]:
        source = package.get("source", "")
        if not source.startswith("git+"):
            continue
        repository, revision = source.removeprefix("git+").rsplit("#", 1)
        if "?" in repository:
            raise RuntimeError(f"Locked selector is not a default branch: {repository}")
        packages.append({"package": package["name"], "version": package["version"],
                         "repository": repository, "locked_commit": revision})
    return packages


def default_heads(packages):
    repositories = sorted({p["repository"] for p in packages})

    def head(repository):
        output = subprocess.check_output(["git", "ls-remote", "--exit-code", repository, "HEAD"],
                                         cwd=ROOT, text=True, timeout=60)
        return output.split()[0]

    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(zip(repositories, pool.map(head, repositories)))


def project_z(apply, receipt_path):
    lock_path = ROOT / "Cargo.lock"
    original = lock_path.read_bytes()
    packages = git_packages(original)
    if not packages:
        raise RuntimeError("Cargo.lock contains no Project Z packages")
    if not apply:
        heads = default_heads(packages)
        print(json.dumps([{**p, "observed_default_head": heads[p["repository"]]} for p in packages], indent=2))
        return 0

    record_unchanged = receipt_path is not None
    receipt_path = receipt_path or ROOT / "docs/evidence/dependencies-current.json"
    receipt = {"schema_version": 1, "scope": "project-z", "base_commit": run("git", "rev-parse", "HEAD").strip(),
               "observed_at_utc": datetime.now(timezone.utc).isoformat(), "checks": []}

    def check(command):
        print("+", " ".join(command), flush=True)
        result = subprocess.run(command, cwd=ROOT)
        receipt["checks"].append({"command": command, "exit_code": result.returncode})
        result.check_returncode()

    with build_lock():
        try:
            names = sorted({p["package"] for p in packages})
            check(["cargo", "update", *(arg for name in names for arg in ("-p", name))])
            updated = lock_path.read_bytes()
            packages = git_packages(updated)
            heads = default_heads(packages)
            receipt["dependencies"] = [{**p, "observed_default_head": heads[p["repository"]]} for p in packages]
            stale = [p["package"] for p in packages if p["locked_commit"] != heads[p["repository"]]]
            if stale:
                raise RuntimeError(f"Default branch moved during refresh: {', '.join(stale)}")
            if updated != original:
                check(["cargo", "check", "--locked", "--all-targets", "--all-features"])
                check(["cargo", "test", "--locked", "--all-features"])
                check(["cargo", "check", "--locked", "--no-default-features"])
            receipt["status"] = "validated" if updated != original else "up-to-date"
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as error:
            receipt.update(status="failed", error=str(error))
            raise
        finally:
            new_lock = lock_path.read_bytes()
            receipt["changed"] = new_lock != original
            receipt["cargo_lock_sha256"] = hashlib.sha256(new_lock).hexdigest()
            if receipt["changed"] or receipt["status"] == "failed" or record_unchanged:
                receipt_path.parent.mkdir(parents=True, exist_ok=True)
                receipt_path.write_text(json.dumps(receipt, indent=2) + "\n")
    print(f"Project Z dependencies: {receipt['status']}")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Rewrite external lower bounds, refresh Cargo.lock and run local validation")
    parser.add_argument("--project-z", action="store_true", help="Refresh only Project Z Git packages and validate changes")
    parser.add_argument("--receipt", type=Path, help="Receipt path for --project-z --apply")
    args = parser.parse_args()
    if args.receipt and not (args.project_z and args.apply):
        parser.error("--receipt requires --project-z --apply")
    if args.project_z:
        return project_z(args.apply, args.receipt)
    # The projection helper is source tooling; do not leave binary bytecode in
    # a directory that is included in the source package.
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location("bilibilive_release", ROOT / "scripts/prepare-release.py")
    projection = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(projection)
    document = tomllib.loads((ROOT / "Cargo.toml").read_text())
    changes = []
    for dependencies in projection.tables(document):
        for alias, declaration in list(dependencies.items()):
            if isinstance(declaration, dict) and "git" in declaration:
                if any(key in declaration for key in ("version", "rev", "tag", "branch")):
                    raise RuntimeError(f"{alias}: Project Z dependencies must use the default branch without a version selector")
                head = run("git", "ls-remote", declaration["git"], "HEAD").split()[0]
                changes.append({"dependency": alias, "git": declaration["git"], "default_head": head})
                continue
            if isinstance(declaration, dict) and any(key in declaration for key in ("path", "workspace")):
                continue
            name = declaration.get("package", alias) if isinstance(declaration, dict) else alias
            version = latest(name)
            current = declaration.get("version") if isinstance(declaration, dict) else declaration
            changes.append({"dependency": alias, "current": current, "latest": version})
            if isinstance(declaration, dict):
                declaration["version"] = version
            else:
                dependencies[alias] = version
    print(json.dumps({"apply": args.apply, "dependencies": changes}, indent=2))
    if not args.apply:
        return 0
    with build_lock():
        (ROOT / "Cargo.toml").write_text(projection.render(document))
        subprocess.run(["cargo", "update"], cwd=ROOT, check=True)
        lock = tomllib.loads((ROOT / "Cargo.lock").read_text())
        heads = {}
        for package in lock["package"]:
            source = package.get("source", "")
            if not source.startswith("git+"):
                continue
            endpoint, revision = source[4:].rsplit("#", 1)
            if "?" in endpoint:
                raise RuntimeError(f"Locked selector is not a default branch: {endpoint}")
            if endpoint not in heads:
                heads[endpoint] = run("git", "ls-remote", endpoint, "HEAD").split()[0]
            if revision != heads[endpoint]:
                raise RuntimeError(f"Default branch moved during refresh: {endpoint}; run the update again")
        for command in (["cargo", "check", "--locked", "--all-targets", "--all-features"], ["cargo", "test", "--locked", "--all-features"]):
            subprocess.run(command, cwd=ROOT, check=True)
    print(json.dumps({"status": "updated-and-locally-validated", "heads": heads}, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"Dependency update failed: {error}", file=sys.stderr)
        raise SystemExit(1)
