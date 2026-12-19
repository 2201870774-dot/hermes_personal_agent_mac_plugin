"""After explicit owner confirmation, migrate the existing four private scopes together."""
import argparse
from datetime import datetime
import fcntl
import json
import os
from pathlib import Path
import sqlite3

import yaml
from phase3 import binding
from peliane_tick import load
from restore import write


def migrate(h, apply=False):
    desk = load(h)
    target = binding(h)
    config = h/"config.yaml"
    before = config.read_bytes()
    entries = yaml.safe_load(before)["plugins"]["entries"]
    old, = {entries[k]["settings"]["qq_owner_hash"] for k in (
        "partner-style","peliane-contact","peliane-growth","peliane-memory")}
    if old == target:
        return "Already bound"
    if before.count(old.encode()) != 4:
        raise ValueError("Unexpected configuration")
    after = before.replace(old.encode(),target.encode())
    folder = desk.folder(h)
    growth = h/"plugin-data/peliane-growth/growth.db"
    with (folder/"tick.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        with desk.connect(h) as db:
            db.execute("ATTACH DATABASE ? AS growth",(str(growth),))
            db.execute("BEGIN IMMEDIATE")
            if (desk.val(db,"owner") != old or desk.val(db,"mode")=="live" or
                    db.execute("SELECT v FROM growth.flags WHERE k='owner'").fetchone()[0]!=old):
                raise ValueError("Unexpected live state")
            if not apply:
                return "Migration preview OK. No changes."
            status=json.loads((h/"gateway_state.json").read_bytes())
            if status["active_agents"] or status.get("active_work") or config.read_bytes()!=before:
                raise RuntimeError("Busy or concurrent modification")
            saved=h/"backups"/datetime.now().strftime("onebot-binding-%Y%m%d-%H%M%S")
            saved.mkdir(mode=0o700)
            write(saved/"config.yaml",before)
            desk.setv(db,owner=target,seq=desk.val(db,"seq",0)+1)
            db.execute("UPDATE growth.flags SET v=? WHERE k='owner'",(target,))
            db.execute("DELETE FROM growth.flow")
            try:
                write(config,after)
                desk.transport.credentials(h,target)
                db.commit()
            except BaseException:
                if config.read_bytes()==after:
                    write(config,before)
                raise
            return "Updated private binding. No delivery permission granted."


if __name__ == "__main__":
    os.umask(0o077)
    parser=argparse.ArgumentParser()
    parser.add_argument("--confirmed-owner",action="store_true")
    print(migrate(Path.home()/".hermes",parser.parse_args().confirmed_owner))
