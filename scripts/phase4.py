"""Install only the owner chat controls and one local Hermes no-agent job."""
from datetime import datetime
from pathlib import Path
import argparse
import copy
import getpass
import json
import os
import re
import shutil
import time
import yaml
from restore import stamp,write
from peliane_tick import load

from layout import ROOT
from restore import restored
NAME="peliane-contact"
SCRIPT="peliane_tick.py"
JOB="Péliane · 主动联系本机巡检"


def verify(job):
    if not (job and job.get("name")==JOB and job.get("no_agent") and job.get("script")==SCRIPT
        and job.get("deliver")==job.get("failure_deliver")=="local" and job["timezone"]=="Asia/Shanghai"
        and job["schedule"].get("expr")=="*/10 * * * *"):
        raise RuntimeError("Unexpected job configuration.")


def run(home,apply=False,undo=None):
    from cron import jobs
    from hermes_cli.config import atomic_config_replace,validate_config_structure
    cfg=home/"config.yaml"
    target=home/"plugins"/NAME
    script=home/"scripts"/SCRIPT
    if any(p.is_symlink() for p in (cfg,target,script)):
        raise RuntimeError("Linked installation")
    original=cfg.read_bytes()
    old=yaml.safe_load(original)
    desk=load(ROOT)
    with jobs.use_cron_store(home):
        if undo:
            undo=undo.resolve()
            if undo.parent!=(home/"backups").resolve() or not undo.name.startswith("phase4-"):
                raise ValueError("Backup path")
            check=json.loads((undo/"active.json").read_text())
            new=restored(undo,check["stamp"],stamp(cfg)|stamp(target)|stamp(script),old,NAME)
            current=jobs.get_job(check["job"])
            verify(current)
        else:
            new=copy.deepcopy(old)
            plugins=new["plugins"]
            if (target.exists() or script.exists() or NAME in plugins.get("entries",{})
                or NAME in plugins.get("disabled",[]) or NAME in plugins.get("enabled",[])
                or any(j.get("name")==JOB or j.get("script")==SCRIPT for j in jobs.list_jobs(True))):
                raise RuntimeError("Previous installation")
            owner=desk.transport.owner(home)
            desk.transport.credentials(home,owner)
            if not desk.confirmed(home,owner):
                raise RuntimeError("Missing confirmed DM receipt")
            desk.inbox.binary()
            plugins["enabled"].append(NAME)
            plugins["entries"][NAME]={"settings":{"qq_owner_hash":owner}}
        if validate_config_structure(new):
            raise ValueError("Invalid profile")
        if any(new.get(k)!=old.get(k) for k in new.keys()|old.keys() if k!="plugins"):
            raise ValueError("Unrelated configuration changes")
        print("Contact","rollback" if undo else "preview installation","apply",apply)
        if not apply:
            return
        gateway=home/"gateway_state.json"
        state=json.loads(gateway.read_text()) if gateway.exists() else {}
        if state.get("active_agents") or state.get("active_work"):
            raise RuntimeError("Busy gateway")
        saved=home/"backups"/datetime.now().strftime("phase4-%Y%m%d-%H%M%S-%f")
        saved.mkdir(parents=True,mode=0o700)
        write(saved/"config.yaml",original)
        db=desk.folder(home)/"desk.db"
        if cfg.read_bytes()!=original:
            raise RuntimeError("Concurrent changes")
        if undo:
            desk.control(home,"别再主动找我",time.time())
            try:
                target.rename(saved/NAME)
                script.rename(saved/SCRIPT)
                atomic_config_replace(cfg,new)
                if yaml.safe_load(cfg.read_bytes())!=new or not jobs.remove_job(current["id"]):
                    raise RuntimeError("Cannot restore configuration or remove job")
            except Exception:
                if (saved/NAME).exists():
                    (saved/NAME).rename(target)
                if (saved/SCRIPT).exists():
                    (saved/SCRIPT).rename(script)
                write(cfg,original)
                raise
            print("Removed job and plugin. Local audit retained.")
            return
        script.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        shutil.copytree(ROOT/"plugins"/NAME,saved/"stage",ignore=shutil.ignore_patterns("__pycache__",".DS_Store"))
        job=None
        if db.exists():
            with desk.connect(home) as handle:
                if desk.val(handle,"mode")!="off":
                    raise RuntimeError("Existing contact state")
            db.rename(saved/"prior-desk.db")
        try:
            desk.setup(home,int(time.time()))
            if cfg.read_bytes()!=original:
                raise RuntimeError("Concurrent changes")
            (saved/"stage").rename(target)
            write(script,(ROOT/"scripts"/SCRIPT).read_bytes())
            atomic_config_replace(cfg,new)
            if yaml.safe_load(cfg.read_bytes())!=new:
                raise ValueError("Config roundtrip")
            job=jobs.create_job(None,schedule="*/10 * * * *",name=JOB,deliver="local",
                failure_deliver="local",script=SCRIPT,no_agent=True,timezone="Asia/Shanghai",catch_up=False)
            verify(jobs.get_job(job["id"]))
            write(saved/"after.yaml",cfg.read_bytes())
            write(saved/"active.json",json.dumps({"stamp":stamp(cfg)|stamp(target)|stamp(script),
                                                "job":job["id"]}).encode())
        except Exception:
            if job:
                jobs.remove_job(job["id"])
            if yaml.safe_load(cfg.read_bytes())==new:
                write(cfg,original)
            if target.exists():
                target.rename(saved/"failed")
            if script.exists():
                script.rename(saved/"failed.py")
            if db.exists():
                db.rename(saved/"failed.db")
            if (saved/"prior-desk.db").exists():
                (saved/"prior-desk.db").rename(db)
            raise
        print("Backup",saved,"job",job["id"],"next",job["next_run_at"])
        return saved


if __name__=="__main__":
    os.umask(0o077)
    a=argparse.ArgumentParser()
    a.add_argument("--apply",action="store_true")
    a.add_argument("--undo",type=Path)
    a.add_argument("--status",action="store_true")
    a.add_argument("--vip",choices=("add","remove"))
    opts=a.parse_args()
    home=Path.home()/".hermes"
    if opts.status or opts.vip:
        desk=load(home)
        with desk.connect(home) as db,db:
            if opts.status:
                print(desk.summary(db,time.time()))
            if opts.vip:
                addr=getpass.getpass("重点联系人邮箱（不回显） ").strip().casefold()
                if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+",addr):
                    raise ValueError("Invalid address")
                contacts=set(desk.val(db,"vips",[]))
                (contacts.add if opts.vip=="add" else contacts.discard)(desk.hashed(addr))
                desk.setv(db,vips=sorted(contacts))
                print("重点联系人数量",len(contacts))
    else:
        run(home,opts.apply,opts.undo)
