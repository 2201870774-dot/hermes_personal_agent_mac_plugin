"""Preview, install or roll back Péliane memory. Never edit chat history or credentials."""
from pathlib import Path
from datetime import datetime
from hashlib import sha256
import argparse
import copy
import json
import os
import shutil
import sqlite3
import yaml
from restore import stamp,write

from layout import ROOT
from restore import restored
NAME="peliane-memory"
COMPRESSION=dict(enabled=True,tail_mode="legacy",target_ratio=0.20,protect_last_n=12,min_tail_user_messages=2)


def binding(home):
    from dotenv import dotenv_values
    entries=json.loads((home/"channel_directory.json").read_text())["platforms"]["onebot"]
    users=[x["id"][8:] for x in entries if x.get("type")=="dm" and str(x.get("id")).startswith("private:")]
    if len(users)!=1 or users[0] not in dotenv_values(home/".env")["ONEBOT_ALLOWED_USERS"].split(","):
        raise ValueError("QQ directory or admission settings changed.")
    db=sqlite3.connect((home/"state.db").as_uri()+"?mode=ro",uri=True)
    try:
        if not db.execute("""SELECT 1 FROM sessions WHERE source='onebot' AND chat_type='dm'
            AND chat_id=('private:' || user_id) AND user_id=?""",(users[0],)).fetchone():
            raise ValueError("Missing matching authorized conversation.")
    finally:
        db.close()
    return sha256(users[0].encode()).hexdigest()


def plan(old,owner):
    cfg=copy.deepcopy(old)
    plugins=cfg.setdefault("plugins",{})
    entries=plugins.setdefault("entries",{})
    if NAME in entries or NAME in plugins.get("disabled",[]) or NAME in plugins.get("enabled",[]):
        raise ValueError("Existing plugin choice. Aborting.")
    if cfg.get("memory",{}).get("provider"):
        raise ValueError("An external memory provider is active.")
    plugins.setdefault("enabled",[]).append(NAME)
    entries[NAME]={"settings":{"qq_owner_hash":owner}}
    if "partner-style" in plugins["enabled"]:
        settings=entries.setdefault("partner-style",{}).setdefault("settings",{})
        if settings.get("qq_owner_hash") not in (None,"",owner):
            raise ValueError("A different style owner is bound.")
        settings["qq_owner_hash"]=owner
    cfg.setdefault("compression",{}).update(COMPRESSION)
    cfg.setdefault("memory",{}).update(memory_enabled=False,user_profile_enabled=False,nudge_interval=0)
    disabled=cfg.setdefault("agent",{}).setdefault("disabled_toolsets",[])
    for tool in ("memory","session_search"):
        if tool not in disabled:
            disabled.append(tool)
    return cfg


def run(home,apply=False,undo=None):
    from hermes_cli.config import atomic_config_replace,validate_config_structure
    cfg=home/"config.yaml"
    target=home/"plugins"/NAME
    if cfg.is_symlink() or target.is_symlink():
        raise RuntimeError("Linked installation.")
    initial=cfg.read_bytes()
    old=yaml.safe_load(initial)
    if undo:
        undo=undo.resolve()
        if undo.parent!=(home/"backups").resolve() or not undo.name.startswith("phase3-"):
            raise ValueError("Invalid backup.")
        new=restored(undo,json.loads((undo/"active.json").read_text()),stamp(cfg)|stamp(target),old,NAME)
    else:
        if target.exists() or any(p.stat().st_size for p in (home/"memories").glob("*.md")):
            raise RuntimeError("Existing memory, inspect before changing.")
        new=plan(old,binding(home))
    if validate_config_structure(new):
        raise ValueError("Configuration rejected.")
    for key in old.keys()|new.keys():
        if key not in ("plugins","memory","compression","agent") and old.get(key)!=new.get(key):
            raise ValueError("Unexpected settings difference.")
    print("Péliane memory", "rollback" if undo else "enable", "apply",apply)
    if not apply:
        return
    state=home/"gateway_state.json"
    info=json.loads(state.read_text()) if state.exists() else {}
    if info.get("active_agents") or info.get("active_work"):
        raise RuntimeError("Gateway busy.")
    dest=home/"backups"/datetime.now().strftime("phase3-%Y%m%d-%H%M%S-%f")
    dest.mkdir(parents=True,mode=0o700)
    write(dest/"config.yaml",initial)
    if not undo:
        shutil.copytree(ROOT/"plugins"/NAME,dest/"stage",ignore=shutil.ignore_patterns("__pycache__",".DS_Store"))
    if cfg.read_bytes()!=initial:
        raise RuntimeError("Concurrent edit.")
    if undo:
        target.rename(dest/NAME)
    else:
        (dest/"stage").rename(target)
    try:
        atomic_config_replace(cfg,new)
        if yaml.safe_load(cfg.read_bytes())!=new:
            raise RuntimeError("Config did not round-trip.")
        write(dest/"after.yaml",cfg.read_bytes())
        write(dest/"active.json",json.dumps(stamp(cfg)|stamp(target)).encode())
    except Exception:
        write(cfg,initial)
        if undo:
            (dest/NAME).rename(target)
        else:
            target.rename(dest/"failed")
        raise
    print("Backup",dest)
    return dest


if __name__=="__main__":
    os.umask(0o077)
    a=argparse.ArgumentParser()
    a.add_argument("--apply",action="store_true")
    a.add_argument("--undo",type=Path)
    opts=a.parse_args()
    run(Path.home()/".hermes",opts.apply,opts.undo)
