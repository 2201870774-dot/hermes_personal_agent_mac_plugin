from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch, Mock

from peliane_learn import load
from layout import PLUGINS

g = load(PLUGINS / "peliane-growth")
q = g.qq_day
BOUNDARY = datetime(2026, 12, 16, 3, tzinfo=g.core.TZ)
UID = "12345678901"
OWNER = g.core.digest(UID)


class QQDay(unittest.TestCase):
    def test_boundary(self):
        ts = BOUNDARY.timestamp()
        self.assertEqual(q.cutoff(ts-1), BOUNDARY-timedelta(days=1))
        src = NS(platform=NS(value="onebot"), user_id=UID, chat_type="dm", chat_id="private:"+UID)
        event = NS(source=src, get_command=lambda: None)
        gw, store = Mock(), Mock()
        old = NS(created_at=BOUNDARY-timedelta(seconds=1), origin=src, active_turn_token=None, session_id="old")
        store.lookup_by_session_key.return_value = old
        gw._is_session_running.return_value = True
        q.rotate(event, gw, store, OWNER, ts)
        gw._is_session_running.return_value = False
        q.rotate(event, gw, store, "other", ts)
        gw._is_user_authorized_for_source.return_value = False
        q.rotate(event, gw, store, OWNER, ts)
        store.reset_session.assert_not_called()
        gw._is_user_authorized_for_source.return_value = True
        q.rotate(event, gw, store, OWNER, ts)
        old.created_at = BOUNDARY
        q.rotate(event, gw, store, OWNER, ts+20)
        store.reset_session.assert_called_once()
        gw._clear_conversation_scope.assert_called_once()

    def test_digest(self):
        ts = BOUNDARY.timestamp()
        wire = f'<user_message qq="{UID}" nickname="昵称">\n早安\n</user_message>'
        with TemporaryDirectory() as folder, patch.object(g.inquiry, "binding", return_value=True):
            home = Path(folder)
            with g.core.dbopen(home) as db:
                g.core.setflag(db, "owner", OWNER)
            with closing(sqlite3.connect(home/"state.db")) as db, db:
                db.executescript("""
                CREATE TABLE sessions(id,source,chat_type,chat_id,user_id,hidden,created_source);
                CREATE TABLE messages(id,session_id,role,content,message_uid,platform_message_id,
                    timestamp,display_kind,_compressed_summary,tool_calls,finish_reason);
                """)
                for i, uid in enumerate([UID,"99"]):
                    db.execute("INSERT INTO sessions VALUES(?,'onebot','dm',?,?,0,'onebot')",(i,"private:"+uid,uid))
                for i,(session,role,text,key) in enumerate([
                    (1,"user","other","a"),(1,"assistant","other","b"),
                    (0,"user",wire,"c"),(0,"user",wire,"c"),(0,"assistant","早","d"),
                    (0,"user","验证码","e"),(0,"assistant","好的","f"),(0,"user","next","g")]):
                    db.execute("INSERT INTO messages VALUES(?,?,?,?,?,NULL,?,NULL,0,NULL,'stop')",
                               (i,session,role,text,key,ts-7+i))
            ask = Mock(return_value=({k:"无" for k in q.FIELDS},30,10))
            path = q.archive(home, ts, ask)
            self.assertEqual(ask.call_args.args[2], [["早安","早"]])
            self.assertEqual(path.name, "2026-12-15.md")
            self.assertIn("收到 2 条", path.read_text())
            self.assertEqual(q.archive(home, ts+100, ask),path)
            path.unlink()
            self.assertIn("本地索引", q.archive(home, ts, ask).read_text())
            ask.assert_called_once()
