"""Publish the four interdependent adapters as a reversible code-only change."""
import argparse
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import shutil

from layout import PLUGINS
from restore import stamp, write

from package_owner import NAMES, package


def inventory(folder):
    result = {}
    for name in NAMES:
        path = folder / name
        if not (path / "plugin.yaml").is_file() or path.is_symlink():
            raise ValueError("Missing or linked plugin " + name)
        result.update(stamp(path))
    return result


def publish(home, *, baseline=None, undo=None, apply=False):
    target = home / "plugins"
    backups = (home / "backups").resolve()
    current = inventory(target)
    if undo:
        undo = undo.resolve()
        if undo.parent != backups or not undo.name.startswith("adapters-"):
            raise ValueError("Invalid rollback location")
        record = json.loads((undo/"active.json").read_bytes())
        src = undo
        if current != record["after"] or inventory(src) != record["before"]:
            raise ValueError("Installed files or backup changed")
    else:
        package()
        src = PLUGINS
        if current == inventory(src):
            return "Already active"
        if baseline is None or current != inventory(baseline):
            raise ValueError("Expected a matching previous source snapshot")
    desired = inventory(src)
    if not apply:
        return "Preview OK"
    with (home/"plugin-data/peliane-contact/tick.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        saved = backups / datetime.now().strftime("adapters-%Y%m%d-%H%M%S-%f")
        saved.mkdir(mode=0o700)
        stage = saved/"stage"
        for name in NAMES:
            shutil.copytree(src/name, stage/name, ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"))
        status = json.loads((home/"gateway_state.json").read_text())
        if status["active_agents"] or status.get("active_work"):
            raise RuntimeError("Gateway busy")
        if inventory(stage) != desired or inventory(target) != current:
            raise RuntimeError("Concurrent edit")
        try:
            for name in NAMES:
                (target/name).rename(saved/name)
                (stage/name).rename(target/name)
            if inventory(target) != desired:
                raise RuntimeError("Unexpected release contents")
            write(saved/"active.json", json.dumps(dict(before=current, after=desired)).encode())
        except Exception:
            for name in reversed(NAMES):
                if (saved/name).exists():
                    if (target/name).exists():
                        (target/name).rename(stage/name)
                    (saved/name).rename(target/name)
            raise
        stage.rmdir()
        return saved


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--baseline", type=Path)
    group.add_argument("--undo", type=Path)
    parser.add_argument("--apply", action="store_true")
    print(publish(Path.home()/".hermes", **vars(parser.parse_args())))
