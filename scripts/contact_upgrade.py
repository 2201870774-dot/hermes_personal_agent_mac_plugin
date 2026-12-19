"""Swap contact code only. Keep the existing schedule, owner and opt-in deadline."""

import argparse, fcntl, json, os, shutil
from datetime import datetime
from pathlib import Path
from phase4 import ROOT, NAME, SCRIPT, stamp, write, load, verify
from cron import jobs
from restore import code_only, require_reverse_order
import yaml


def change(home, apply, undo=None, *, p2):
    prefix = "contact-p2-" if p2 else "contact-v2-"
    previous = "contact-v2-20261215-005046-932580" if p2 else "phase4-20261215-000934-677229"
    target = home / "plugins" / NAME
    cfg = home / "config.yaml"
    desk = load(ROOT)
    data = desk.folder(home)
    script = home / "scripts" / SCRIPT

    def state():
        return stamp(target) | stamp(script) | stamp(cfg)

    if undo:
        undo = undo.resolve()
        if undo.parent != (home / "backups").resolve() or not undo.name.startswith(prefix):
            raise ValueError("Backup")
        expected = json.loads((undo / "active.json").read_text())
        src = undo / NAME
    else:
        expected = json.loads((home / "backups" / previous / "active.json").read_text())
        src = ROOT/"plugins"/NAME
    verify(jobs.get_job(expected["job"]))
    require_reverse_order(yaml.safe_load(cfg.read_bytes()), NAME)
    if code_only(expected["stamp"]) != code_only(state()):
        raise RuntimeError("Concurrent or unrelated edits detected")
    print("rollback" if undo else "upgrade", "apply", apply)
    if not apply:
        return
    with (data / "tick.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        gateway = json.loads((home / "gateway_state.json").read_text())
        if gateway["active_agents"] or gateway.get("active_work"):
            raise RuntimeError("Gateway busy")
        backup = home / "backups" / datetime.now().strftime(prefix + "%Y%m%d-%H%M%S-%f")
        backup.mkdir(mode=0o700)
        shutil.copytree(src, backup / "stage", ignore=shutil.ignore_patterns("__pycache__", ".DS_Store"))
        with desk.connect(home) as db, db:
            db.execute("BEGIN IMMEDIATE")
            if desk.val(db, "mode") == "live" or desk.val(db, "owner") != desk.transport.owner(home):
                raise ValueError("Pause contact or check owner first")
            if p2:
                desk.radar.reset(db)
                desk.setv(db, radar=not undo)
                if undo:
                    db.execute(
                        "DELETE FROM wording WHERE key IN (SELECT key FROM events WHERE kind='radar')"
                    )
                    db.execute("DELETE FROM events WHERE kind='radar'")
            elif undo:
                # V1 cannot render the new labels. Keep the metering history with a safe placeholder.
                db.execute("""UPDATE events SET thread='早安',status='cancelled' WHERE kind='social'
                    AND thread NOT IN ('早安','晚上好','读书','电影','散步','音乐')""")
                db.execute("DELETE FROM focus")
                db.execute("DELETE FROM wording")
            target.rename(backup / NAME)
            try:
                (backup / "stage").rename(target)
                if stamp(target) != stamp(src):
                    raise RuntimeError("Staging mismatch")
                write(
                    backup / "active.json", json.dumps(dict(job=expected["job"], stamp=state())).encode()
                )
            except Exception:
                if target.exists():
                    target.rename(backup / "failed")
                (backup / NAME).rename(target)
                raise
        print("Backup", backup)


def main(p2):
    os.umask(0o077)
    a = argparse.ArgumentParser()
    a.add_argument("--apply", action="store_true")
    a.add_argument("--undo", type=Path)
    args = a.parse_args()
    change(Path.home() / ".hermes", args.apply, args.undo, p2=p2)
