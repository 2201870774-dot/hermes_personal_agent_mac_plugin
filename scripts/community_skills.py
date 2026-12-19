"""Owner terminal only. Explicit, separate local review, installation and removal."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx

HOME = Path.home() / ".hermes"
LIMIT = 512 * 1024
WORKER = Path(__file__).resolve().with_name("skill_trial.py")


def check(name, version, digest):
    if (
        not re.fullmatch("[a-z0-9][a-z0-9-]{0,62}", name)
        or "--" in name
        or name.endswith("-")
        or not re.fullmatch(r"v?\d{1,6}(?:\.\d{1,6}){1,3}(?:-[a-z0-9.]{1,20})?", version)
        or not re.fullmatch("[a-f0-9]{64}", digest)
    ):
        raise ValueError("version or digest")


def trial(data, name, version, digest):
    check(name, version, digest)
    if len(data) > LIMIT or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("hash")
    base = Path(sys.base_prefix).resolve()
    python = Path(sys.executable).resolve()
    if not python.is_relative_to(base) or any(
        ch in str(base) + str(python) + str(WORKER) for ch in '"\\\n'
    ):
        raise ValueError("runtime")
    policy = f'''(version 1)(deny default)(import "system.sb")
      (allow file-read* (subpath "{base}") (literal "{WORKER}"))
      (allow process-exec (literal "{python}"))(allow sysctl-read)
      (deny network*)(deny file-write*)(deny process-fork)'''
    with tempfile.TemporaryDirectory() as tmp:
        result = subprocess.run(
            ["/usr/bin/sandbox-exec", "-p", policy, str(python), "-ISB", str(WORKER), name, version],
            cwd=tmp,
            env={},
            capture_output=True,
            timeout=5,
            input=data,
        )
    if result.returncode:
        raise ValueError("sandbox unavailable or archive rejected")
    record = json.loads(result.stdout)
    if record["sha256"] != digest or record["name"] != name or record["version"] != version:
        raise ValueError("receipt")
    return record


def read_package(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > LIMIT:
        raise ValueError("archive")
    with path.open("rb") as f:
        return f.read(LIMIT + 1)


def managed(home):
    root = home / "skills"
    category = root / "peliane-reviewed"
    for d in (home, root, category):
        if d.is_symlink() or (d.exists() and d.stat().st_uid != os.getuid()):
            raise PermissionError("owner")
    category.mkdir(exist_ok=True, mode=0o700)
    return category


def install(home, archive, name, version, digest):
    receipt = trial(archive, name, version, digest)
    folder = managed(home)
    dest = folder / name
    if (
        dest.is_symlink()
        or dest.exists()
        or any(p.parent.name.casefold() == name for p in (home / "skills").rglob("SKILL.md"))
    ):
        raise ValueError("duplicate")
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        stage = Path(tmp) / name
        stage.mkdir(mode=0o700)
        files = {"SKILL.md": receipt["document"]}
        if receipt["license"]:
            files["LICENSE"] = receipt["license"]
        for k, v in files.items():
            (stage / k).write_text(v, encoding="utf-8")
        record = dict(
            name=name,
            version=version,
            sha256=digest,
            files={k: hashlib.sha256(v.encode()).hexdigest() for k, v in files.items()},
        )
        (stage / ".peliane.json").write_text(json.dumps(record))
        stage.rename(dest)


def uninstall(home, name, version, digest):
    check(name, version, digest)
    dest = managed(home) / name
    if dest.is_symlink() or any(f.is_symlink() or not f.is_file() for f in dest.iterdir()):
        raise ValueError("modified")
    record = json.loads((dest / ".peliane.json").read_bytes())
    actual = {
        f.name: hashlib.sha256(f.read_bytes()).hexdigest()
        for f in dest.iterdir()
        if f.name != ".peliane.json"
    }
    if record != dict(name=name, version=version, sha256=digest, files=actual):
        raise ValueError("modified")
    backups = home / "backups"
    if backups.is_symlink():
        raise ValueError("backup path")
    backup = Path(tempfile.mkdtemp(prefix="skill-rollback-", dir=backups))
    dest.rename(backup / name)
    return backup


def approve(action, phrase):
    if (
        not sys.stdin.isatty()
        or not sys.stdout.isatty()
        or input(f"{action}。请输入 {phrase} 确认\n") != phrase
    ):
        raise PermissionError("confirmation")


def download(name, version):
    path = HOME / "credentials/peliane-meyo.key"
    if (
        path.parent.is_symlink()
        or path.is_symlink()
        or path.stat().st_mode & 0o077
        or path.stat().st_uid != os.getuid()
        or not path.is_file()
    ):
        raise PermissionError("credential")
    token = path.read_text().strip()
    if not token:
        raise ValueError("credential")
    with httpx.Client(timeout=15, trust_env=False, follow_redirects=False) as client:
        with client.stream(
            "GET",
            "https://www.meyo.life/api/v1/skills/download",
            params=dict(name=name, version=version),
            headers={"Authorization": "Bearer " + token, "Accept-Encoding": "identity"},
        ) as res:
            res.raise_for_status()
            if res.headers.get("content-type", "").split(";")[0] != "application/zip":
                raise ValueError("type")
            data = bytearray()
            for part in res.iter_raw():
                if len(data) + len(part) > LIMIT:
                    raise ValueError("size")
                data.extend(part)
    quarantine = HOME / "plugin-data/peliane-growth/quarantine"
    if quarantine.is_symlink():
        raise PermissionError("folder")
    quarantine.mkdir(mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=quarantine, suffix=".zip", delete=False) as f:
        f.write(data)
        print(f.name, hashlib.sha256(data).hexdigest())


def check_candidate(name, v, revision=None):
    from peliane_learn import load

    mod = load(HOME / "plugins/peliane-growth")
    with mod.exchange.locked(HOME, revision) as (db, rev, active):
        row = db.execute(
            "SELECT review FROM meyo_cards WHERE kind='技能' AND remote=? AND version=?", (name, v)
        ).fetchone()
        if not active or not mod.community.meyo.enabled(db) or not row or "仅静态审阅" in row[0]:
            raise ValueError("review")
        return rev


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("download", "trial", "install", "uninstall"))
    parser.add_argument("name")
    parser.add_argument("version")
    parser.add_argument("--sha256")
    parser.add_argument("--archive", type=Path)
    a = parser.parse_args()
    name, v, key = a.name, a.version, a.sha256
    check(name, v, "0" * 64 if a.action == "download" else key or "")
    if a.action == "uninstall":
        approve("卸载并备份", f"uninstall {name} {v} {key}")
        print(uninstall(HOME, name, v, key))
        return
    if a.action in ("download", "install"):
        revision = check_candidate(name, v)
    if a.action == "download":
        approve("仅下载指定版本到隔离目录", f"download {name} {v}")
        check_candidate(name, v, revision)
        download(name, v)
        return
    data = read_package(a.archive)
    record = trial(data, name, v, key)
    print(json.dumps(record, ensure_ascii=False, indent=2))
    if a.action == "install":
        approve("请核实来源、许可、正文和样例，确认允许 Hermes 加载该技能", f"install {name} {v} {key}")
        check_candidate(name, v, revision)
        install(HOME, data, name, v, key)
        print("已安装。新会话验证，回退使用 uninstall。")


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except Exception:
        sys.exit("已停止。请核对版本与 SHA-256、审批、隔离环境、权限及文件是否改变。")
