"""Exercise both compatibility entry points with a disposable database and a local cron store."""
import json
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

from cron import jobs
import phase4v2
import phase4p2
from phase4 import ROOT, NAME, SCRIPT, JOB, stamp, load

for entry, prefix in [(phase4v2, 'contact-v2-'), (phase4p2, 'contact-p2-')]:
    with tempfile.TemporaryDirectory() as temp, jobs.use_cron_store(temp):
        home = Path(temp).resolve()
        backup = home/'backups'/(prefix+'test')
        target = home/'plugins'/NAME
        script = home/'scripts'/SCRIPT
        cfg = home/'config.yaml'
        shutil.copytree(ROOT/"plugins"/NAME, target)
        shutil.copytree(ROOT/"plugins"/NAME, backup/NAME)
        (backup/NAME/'marker').touch()
        script.parent.mkdir()
        shutil.copyfile(ROOT/"scripts"/SCRIPT, script)
        cfg.write_text('{}')
        (home/'gateway_state.json').write_text('{"active_agents":0}')
        job = jobs.create_job(None, schedule="*/10 * * * *", name=JOB, deliver="local",
                              failure_deliver="local", script=SCRIPT, no_agent=True, timezone="Asia/Shanghai")
        (backup/'active.json').write_text(json.dumps(dict(job=job['id'],stamp=stamp(target)|stamp(script)|stamp(cfg))))
        desk = load(ROOT)
        with desk.connect(home) as db, db:
            desk.setv(db, mode='preview', owner='alice', until=1234)
        with patch('contact_upgrade.load',return_value=desk), patch.object(desk.transport,'owner',return_value='alice'):
            entry.change(home, True, backup)
        assert (target/'marker').exists() and len(jobs.list_jobs(True))==1
        with desk.connect(home) as db:
            assert int(desk.val(db,'until'))==1234
print("Both rollback paths OK")
