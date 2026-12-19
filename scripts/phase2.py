"""Preview by default. Reversible, local, first installation of the partner persona."""
from pathlib import Path
from datetime import datetime
import argparse
import copy
import json
import os
import shutil
import yaml

from layout import ROOT
from restore import restored
NAME="partner-style"


def plan(old, owner_hash=""):
    cfg=copy.deepcopy(old)
    plugins=cfg.setdefault("plugins",{})
    if NAME in plugins.get("disabled",[]) or NAME in plugins.get("enabled",[]):
        raise ValueError("Existing plugin choice detected. Do not overwrite it.")
    if NAME in plugins.get("entries",{}):
        raise ValueError("Existing plugin settings detected.")
    cfg.setdefault("display",{})["personality"]="none"
    plugins.setdefault("enabled",[]).append(NAME)
    if owner_hash:
        plugins.setdefault("entries",{})[NAME]={"settings":{"qq_owner_hash":owner_hash}}
    return cfg


from restore import write, stamp

def run(home,apply=False,undo=None,owner_hash=""):
    from hermes_cli.config import atomic_config_replace,validate_config_structure
    from hermes_cli.personality import resolve_ephemeral_system_prompt
    cfg=home/"config.yaml"
    soul=home/"SOUL.md"
    target=home/"plugins"/NAME
    if any(f.is_symlink() for f in (soul,cfg,target)):
        raise RuntimeError("Refusing to replace linked settings.")
    initial=cfg.read_bytes()
    old=yaml.safe_load(initial)
    prev=soul.read_bytes()
    if undo:
        undo=undo.resolve()
        if undo.parent!=(home/"backups").resolve() or not undo.name.startswith("phase2-"):
            raise ValueError("Not a phase 2 backup.")
        check=json.loads((undo/"active.json").read_text())
        new=restored(undo,check,stamp(cfg)|stamp(soul)|stamp(target),old,NAME)
        content=(undo/"SOUL.md").read_bytes()
    else:
        if target.exists():
            raise ValueError("Existing installation detected.")
        new=plan(old,owner_hash)
        content=(ROOT/"config/SOUL.baseline.md").read_bytes()
        if not content.strip() or resolve_ephemeral_system_prompt(new):
            raise ValueError("Empty persona or conflicting overlay.")
    if validate_config_structure(new):
        raise ValueError("Hermes did not accept this configuration.")
    for section in ("model","agent","mcp_servers","fallback_providers","platforms","gateway"):
        if new.get(section)!=old.get(section):
            raise ValueError("Unrelated settings would change.")
    print("Personality:",old["display"]["personality"],"->",new["display"]["personality"])
    print("SOUL characters:",len(content.decode()),"Apply:",apply)
    if not apply:
        return
    state_path=home/"gateway_state.json"
    if state_path.exists():
        state=json.loads(state_path.read_text())
        if state.get("active_agents") or state.get("active_work"):
            raise RuntimeError("Gateway busy.")
    dest=home/"backups"/datetime.now().strftime("phase2-%Y%m%d-%H%M%S-%f")
    dest.mkdir(parents=True,mode=0o700)
    write(dest/"config.yaml",initial)
    write(dest/"SOUL.md",prev)
    if not undo:
        shutil.copytree(ROOT/"plugins"/NAME,dest/"stage",ignore=shutil.ignore_patterns("__pycache__",".DS_Store"))
    if cfg.read_bytes()!=initial or soul.read_bytes()!=prev:
        raise RuntimeError("Concurrent edit detected.")
    if undo:
        target.rename(dest/NAME)
    else:
        (dest/"stage").rename(target)
    try:
        write(soul,content)
        atomic_config_replace(cfg,new)
        if yaml.safe_load(cfg.read_bytes())!=new:
            raise RuntimeError("Configuration did not round-trip.")
        write(dest/"after.yaml",cfg.read_bytes())
        write(dest/"active.json",json.dumps(stamp(cfg)|stamp(soul)|stamp(target)).encode())
    except Exception:
        write(soul,prev)
        write(cfg,initial)
        if undo:
            (dest/NAME).rename(target)
        else:
            target.rename(dest/"failed")
        raise
    print("Saved backup",dest)
    return dest


if __name__=="__main__":
    os.umask(0o077)
    a=argparse.ArgumentParser()
    a.add_argument("--apply",action="store_true")
    a.add_argument("--undo",type=Path)
    a.add_argument("--owner-hash",default="")
    opts=a.parse_args()
    if opts.owner_hash and (len(opts.owner_hash)!=64 or not all(c in "0123456789abcdef" for c in opts.owner_hash)):
        a.error("Use a SHA-256 digest, never a raw QQ identifier.")
    run(Path.home()/".hermes",opts.apply,opts.undo,opts.owner_hash)
