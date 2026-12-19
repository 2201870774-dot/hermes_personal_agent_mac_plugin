"""Exercise the installed plugin's owner hook and no-delivery preview in a temporary profile."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import json,sys,tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from peliane_tick import load
from datetime import datetime
import shutil

actual=Path.home()/".hermes"
desk=load(actual)
app=sys.modules['peliane_contact']
with tempfile.TemporaryDirectory() as tmp:
    home=Path(tmp).resolve()
    at=datetime(2026,12,15,15,tzinfo=desk.TZ).timestamp()
    owner=desk.hashed('test')
    with desk.connect(home) as db,db:
        desk.setv(db,mode="preview",start=at,until=at+desk.WINDOW,floor=at,water=at,
                  mail=False,social=True,owner=owner,interacted=at,seq=0)
    hooks={}
    app.register(SimpleNamespace(get_config=lambda *args:owner,register_hook=hooks.__setitem__,
        state=SimpleNamespace(data_dir=desk.folder(home)),session_source=lambda:"gui",fork_origin=lambda:"",
        turn_origin=lambda:"",in_delegated_child=lambda:False))
    def generate(_,label,period):
        assert label=="课程开场"
        return desk.pulse.draft(actual,label,period)
    def prohibit(*args):
        raise AssertionError("delivery forbidden")
    with patch.object(desk.transport,"owner",return_value=owner):
        with patch.object(app.time,"time",return_value=at):
            r=hooks['pre_llm_call'](platform="local",session_id="demo",turn_id="demo-1",
                user_message="最近在准备一门新课，感觉第一节课有些难设计。")
            assert '课程开场' in str(r)
        now=at+19*3600
        result=desk.tick(home,clock=lambda:now,send=prohibit,context=lambda *a:(at,False),writer=generate)
        assert result=="preview"
        with desk.connect(home) as db:
            print(tuple(db.execute("SELECT source,body FROM wording").fetchone()))
            assert not db.execute("SELECT 1 FROM events WHERE status!='preview'").fetchone()
        assert "暂无" in desk.control(home,"查看关注",now)
        assert "还未完成" in desk.control(home,"开启主动联系",now)
        print("isolated end-to-end preview OK")
