"""Run with the bundled Hermes Python and its package root on PYTHONPATH."""
import argparse
import copy
import json
import os
from pathlib import Path
import shutil
from datetime import datetime
import yaml
from hermes_cli.config import atomic_config_write, atomic_config_replace, validate_config_structure

from layout import ROOT
from restore import reverse, require_reverse_order, stamp
NAME = "deepseek-astra"


def merge(current, patch):
    for k, v in patch.items():
        if isinstance(v, dict):
            merge(current.setdefault(k, {}), v)
        elif k in {"enabled","disabled_toolsets"}:
            for value in v:
                if value not in current.setdefault(k, []):
                    current[k].append(value)
        else:
            current[k] = v
    return current


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--undo", type=Path, help="an exact previous deployment backup folder")
    args=parser.parse_args()
    os.umask(0o077)
    home=Path.home()/".hermes"
    cfg=home/"config.yaml"
    data=cfg.read_bytes()
    old=yaml.safe_load(data)
    target=home/"plugins"/NAME
    if args.undo:
        backup=args.undo.resolve()
        if backup.parent != (home/"backups").resolve() or not backup.name.startswith("phase1-"):
            raise SystemExit("Expected an existing phase1 backup.")
        require_reverse_order(old, NAME)
        if stamp(target)!=stamp(ROOT/"plugins"/NAME):
            raise ValueError("Plugin changed")
        new=reverse(yaml.safe_load((backup/"before.yaml").read_bytes()),
                    yaml.safe_load((backup/"after.yaml").read_bytes()),old)
    else:
        new=merge(copy.deepcopy(old),yaml.safe_load((ROOT/"config/phase1.yaml").read_text()))
        if NAME in new['plugins'].get("disabled",[]):
            raise SystemExit("Plugin explicitly disabled.")
        if old.get("fallback_providers",[]) not in ([],[dict(provider="openai-codex",model="gpt-6.2-sol")]):
            raise SystemExit("Previous fallback changed. Review before switching.")
        if old.get("model",{}).get("provider") != "deepseek":
            raise SystemExit("Main provider changed. Review before switching.")
        if new==old and all((target/f).is_file() and (target/f).read_bytes()==(ROOT/"plugins"/NAME/f).read_bytes()
                            for f in ["__init__.py","plugin.yaml"]):
            print("Already active.")
            return
    assert new["mcp_servers"]==old["mcp_servers"] and new["platforms"]==old["platforms"]
    assert new["display"]["pet"]==old["display"]["pet"] and new["display"]["personality"]==old["display"]["personality"]
    assert not validate_config_structure(new)
    print("Validated. Top-level differences:",sorted(k for k in set(old)|set(new) if old.get(k)!=new.get(k)))
    if not args.apply:
        return
    state=json.loads((home/"gateway_state.json").read_text())
    if state["active_agents"] or state.get("active_work"):
        raise SystemExit("Gateway has active work. Wait for idle.")
    dest=home/"backups"/datetime.now().strftime("phase1-%Y%m%d-%H%M%S-%f")
    dest.mkdir(mode=0o700,parents=True)
    (dest/"before.yaml").write_bytes(data)
    staged=dest/"staged"
    source=(backup/"plugin") if args.undo else ROOT/"plugins"/NAME
    if source.exists():
        shutil.copytree(source,staged,ignore=shutil.ignore_patterns("__pycache__",".DS_Store"))
    if data!=cfg.read_bytes() or target.is_symlink():
        raise SystemExit("State changed, stopping.")
    print("Backup:",dest)
    if target.exists():
        target.rename(dest/"plugin")
    try:
        if staged.exists():
            staged.rename(target)
        (atomic_config_replace if args.undo else atomic_config_write)(cfg,new)
        assert yaml.safe_load(cfg.read_bytes())==new
        (dest/"after.yaml").write_bytes(cfg.read_bytes())
    except Exception:
        if target.exists():
            target.rename(dest/"rejected")
        if (dest/"plugin").exists():
            (dest/"plugin").rename(target)
        if yaml.safe_load(cfg.read_bytes())==new:
            atomic_config_replace(cfg,old)
        raise
    print("Config and plugin installed. Restart gateway to activate.")

if __name__=="__main__":
    main()
