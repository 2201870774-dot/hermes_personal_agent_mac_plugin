"""Local, reversible growth adapter. Never replace user SOUL or upstream plugins."""

import argparse, json, os, shutil, re
from datetime import datetime
from pathlib import Path
import yaml
from layout import ROOT
from restore import restored
from restore import stamp, write
from peliane_learn import load

NAME = "peliane-growth"
SCRIPT = "peliane_learn.py"
JOB = "Péliane · 每日反思和阅读"
UPSTREAM = ("mood-engine", "dreamer")


def change(home, apply=False, undo=None):
    from cron import jobs
    from hermes_cli.config import atomic_config_replace, validate_config_structure

    cfg = home / "config.yaml"
    target = home / "plugins" / NAME
    script = home / "scripts" / SCRIPT
    soul = home / "SOUL.md"
    if any(p.is_symlink() for p in (cfg, script, target, soul)):
        raise ValueError("Linked settings")
    initial = cfg.read_bytes()
    new = yaml.safe_load(initial)
    plug = new["plugins"]
    state = lambda: stamp(cfg) | stamp(target) | stamp(script)
    with jobs.use_cron_store(home):
        if undo:
            undo = undo.resolve()
            if undo.parent != (home / "backups").resolve() or not undo.name.startswith("phase5-"):
                raise ValueError("Backup")
            active = json.loads((undo / "active.json").read_text())
            job = jobs.get_job(active["job"])
            if not job or job["script"] != SCRIPT or job["name"] != JOB:
                raise ValueError("Preserve later edits")
            original = restored(undo, active["stamp"], state(), new, NAME)
            if validate_config_structure(original):
                raise ValueError("Invalid rollback")
            if (not job.get("no_agent") or job.get("deliver")!="local" or job.get("failure_deliver")!="local"
                    or job.get("schedule",{}).get("expr")!="0 3 * * *" or job.get("timezone")!="Asia/Shanghai"):
                raise ValueError("Schedule changed")
            if not apply:
                return
        else:
            if (
                target.exists()
                or script.exists()
                or NAME in plug["entries"]
                or NAME in plug["enabled"]
                or NAME in plug.get("disabled", [])
                or any(j.get("name") == JOB or j.get("script") == SCRIPT for j in jobs.list_jobs(True))
            ):
                raise ValueError("Existing installation")
            owners = {
                plug["entries"][n]["settings"]["qq_owner_hash"]
                for n in ("peliane-memory", "partner-style", "peliane-contact")
            }
            if len(owners) != 1 or not re.fullmatch("[a-f0-9]{64}", owner := owners.pop()):
                raise ValueError("Binding mismatch")
            core = load(ROOT/"plugins"/NAME).core
            for path in ("mood-engine/__init__.py", "dreamer/dream_engine.py"):
                core.component(home, path)
            for n in UPSTREAM:
                plug["enabled"].remove(n)
                if n not in plug.setdefault("disabled", []):
                    plug["disabled"].append(n)
            plug["enabled"].append(NAME)
            plug["entries"][NAME] = {"settings": {"qq_owner_hash": owner}}
            if validate_config_structure(new):
                raise ValueError("Invalid config")
            if not apply:
                return
        gateway = json.loads((home / "gateway_state.json").read_text())
        if gateway["active_agents"] or gateway.get("active_work"):
            raise RuntimeError("Gateway busy")
        saved = home / "backups" / datetime.now().strftime("phase5-%Y%m%d-%H%M%S-%f")
        saved.mkdir(mode=0o700)
        write(saved / "config.yaml", initial)
        write(saved / "SOUL.md", soul.read_bytes())
        if cfg.read_bytes() != initial:
            raise RuntimeError("Concurrent edit")
        if undo:
            try:
                target.rename(saved / NAME)
                script.rename(saved / SCRIPT)
                if yaml.safe_load((undo/"config.yaml").read_bytes()) == original:
                    write(cfg,(undo/"config.yaml").read_bytes())
                else:
                    atomic_config_replace(cfg, original)
                if yaml.safe_load(cfg.read_bytes())!=original:
                    raise ValueError("Rollback config mismatch")
                if not jobs.remove_job(job["id"]):
                    raise RuntimeError("Schedule")
            except Exception:
                if (saved / NAME).exists():
                    (saved / NAME).rename(target)
                if (saved / SCRIPT).exists():
                    (saved / SCRIPT).rename(script)
                write(cfg, initial)
                raise
            return saved
        job = None
        try:
            with core.dbopen(home) as db:
                if core.flag(db, "owner", owner) != owner:
                    raise ValueError("Profile changed")
                core.setflag(db, "owner", owner)
                core.setflag(db, "soul", core.digest(soul.read_text()))
                if not core.flag(db, "initialized"):
                    core.setflag(db, "local", "1")
                    core.setflag(db, "initialized", "1")
            shutil.copytree(
                ROOT/"plugins"/NAME, target, ignore=shutil.ignore_patterns("__pycache__", ".DS_Store")
            )
            write(script, (ROOT/"scripts"/SCRIPT).read_bytes())
            if cfg.read_bytes() != initial:
                raise RuntimeError("Concurrent edit")
            atomic_config_replace(cfg, new)
            if yaml.safe_load(cfg.read_bytes()) != new:
                raise RuntimeError("Config mismatch")
            job = jobs.create_job(
                None,
                schedule="0 3 * * *",
                name=JOB,
                deliver="local",
                failure_deliver="local",
                script=SCRIPT,
                no_agent=True,
                timezone="Asia/Shanghai",
                catch_up=True,
            )
            current = jobs.get_job(job["id"])
            if not current["no_agent"] or current["deliver"] != "local" or current["script"] != SCRIPT:
                raise RuntimeError("Unexpected job")
            write(saved/"after.yaml",cfg.read_bytes())
            write(saved / "active.json", json.dumps(dict(stamp=state(), job=job["id"])).encode())
        except Exception:
            if job:
                jobs.remove_job(job["id"])
            if yaml.safe_load(cfg.read_bytes()) == new:
                write(cfg, initial)
            if target.exists():
                target.rename(saved / "failed")
            if script.exists():
                script.rename(saved / "failed.py")
            raise
        return saved


if __name__ == "__main__":
    os.umask(0o077)
    a = argparse.ArgumentParser()
    a.add_argument("--apply", action="store_true")
    a.add_argument("--undo", type=Path)
    args = a.parse_args()
    print(change(Path.home() / ".hermes", args.apply, args.undo) or "Preview OK")
