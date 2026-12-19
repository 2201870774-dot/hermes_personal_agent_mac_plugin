"""Hermes native cron creation and rollback on an isolated profile."""
from pathlib import Path
from unittest.mock import patch
import tempfile,sys,yaml
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import phase4
from peliane_tick import load
from cron import jobs
from phase2 import write

with tempfile.TemporaryDirectory() as tmp:
    h=Path(tmp).resolve()
    (h/"plugins").mkdir()
    old={"plugins":{"enabled":[],"entries":{}}}
    write(h/"config.yaml",yaml.safe_dump(old).encode())
    d=load(phase4.ROOT)
    def fake_setup(home,ts):
        with d.connect(home) as db,db:
            d.setv(db,mode="preview",owner="mock",start=ts,until=ts+3*d.DAY)
    with (patch.object(phase4,"load",return_value=d),patch.object(d.transport,"credentials"),
          patch.object(d.transport,"owner",return_value="mock"),patch.object(d,"confirmed",return_value=True),
          patch.object(d,"setup",side_effect=fake_setup),patch.object(d.inbox,"binary")):
        backup=phase4.run(h,True)
        phase4.run(h,True,backup)
        assert yaml.safe_load((h/"config.yaml").read_text())==old
        with jobs.use_cron_store(h):
            assert not jobs.list_jobs(True)
    print("temporary rollback OK")
