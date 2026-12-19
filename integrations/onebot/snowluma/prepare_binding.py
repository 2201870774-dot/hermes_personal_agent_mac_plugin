#!/usr/bin/env python3
"""Extract only the two OneBot keys needed by the local relay into a 0600 file.

The full Hermes .env is never mounted into the container. Values are never
printed. Also ensures the bound bot account digest is stored in an independent
0600 file under runtime/binding/account.sha256.
"""
import os
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent
ALLOWED_KEYS = ("ONEBOT_ACCESS_TOKEN", "ONEBOT_ALLOWED_USERS")


def parse_env(path):
    vals = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key not in ALLOWED_KEYS:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        vals[key] = value
    return vals


def atomic_write(path, data, mode=0o600):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        os.chmod(path.parent, 0o700)
    except OSError:
        pass
    tmp = path.with_name(path.name + ".tmp.%d" % os.getpid())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def main():
    home = pathlib.Path.home()
    vals = parse_env(home / ".hermes/.env")
    token = vals.get("ONEBOT_ACCESS_TOKEN", "")
    allowed = vals.get("ONEBOT_ALLOWED_USERS", "")
    if not token or any(c in token for c in "\r\n"):
        raise SystemExit("bad token extraction")
    parts = [p for p in re.split(r"[,\s]+", allowed.strip()) if p]
    if len(parts) != 1 or not re.fullmatch(r"\d{5,15}", parts[0]):
        raise SystemExit("bad main account extraction")
    relay_env = (
        "ONEBOT_ACCESS_TOKEN=" + token + "\n"
        "ONEBOT_ALLOWED_USERS=" + allowed.strip() + "\n"
    )
    runtime = ROOT / "runtime"
    os.chmod(runtime, 0o700) if runtime.exists() else runtime.mkdir(mode=0o700)
    atomic_write(runtime / "relay.env", relay_env, 0o600)
    written = parse_env(runtime / "relay.env")
    lines = [l for l in (runtime / "relay.env").read_text().splitlines() if l.strip()]
    if set(written) != set(ALLOWED_KEYS) or len(lines) != 2:
        raise SystemExit("extracted file key check failed")

    binding = runtime / "binding"
    target = binding / "account.sha256"
    src = target if target.is_file() else (home / ".local/share/peliane-android/watch081/account.sha256")
    digest = src.read_text(encoding="utf-8").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise SystemExit("bad binding digest")
    os.chmod(binding, 0o700) if binding.exists() else binding.mkdir(mode=0o700, parents=True)
    atomic_write(target, digest + "\n", 0o600)
    print("binding_prepared=ok keys=%d allowed_users_file_keys=2 binding_copy=ok" % len(written))


if __name__ == "__main__":
    sys.exit(main())
