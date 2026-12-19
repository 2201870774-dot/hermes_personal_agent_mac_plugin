"""Hermes no-agent script. Never emit mailbox content, delivery payloads or exceptions."""
from pathlib import Path
import importlib.util
import json
import os
import sys
import time

def owner_link_ready(home,now):
    """Pause the scheduled contact job unless the real SnowLuma/Hermes relay is online."""
    status=home/"plugin-data"/"onebot-platform"/"relay"/"status.json"
    try:
        state=json.loads(status.read_bytes())
        updated=float(state["updated"])
        return (state.get("identity")=="Jiemin" and state.get("online") is True
                and state.get("good") is True and state.get("bot_identity_ok") is True
                and state.get("main_bound") is True and state.get("hermes_connected") is True
                and state.get("upstream_connected") is True
                and 0<=now-updated<=90)
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        return False

def load(home,project=False):
    spec=importlib.util.spec_from_file_location("peliane_contact",(home if project else home/"plugins")/"peliane-contact/__init__.py")
    plugin=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=plugin
    spec.loader.exec_module(plugin)
    return plugin.desk

if __name__=="__main__":
    os.umask(0o077)
    sys.dont_write_bytecode=True
    try:
        home=Path(os.environ.get("HERMES_HOME") or Path.home()/".hermes").resolve()
        if home!=(Path.home()/".hermes").resolve():
            raise ValueError("profile")
        if not owner_link_ready(home,time.time()):
            sys.exit(0)
        outcome=load(home).tick(home)
        if outcome in ("blocked","scan_failed","unknown","auth","denied","unavailable"):
            print("Péliane · "+outcome)
            sys.exit(1)
    except Exception:
        print("Péliane · local check failed")
        sys.exit(1)
