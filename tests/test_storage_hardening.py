import importlib.util
from pathlib import Path
import sqlite3
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import phase3


def _load_pkg(name, init_path):
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, init_path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


mem_pkg = _load_pkg("peliane_mem_hardening", ROOT / "plugins/peliane-memory/__init__.py")
growth_pkg = _load_pkg("peliane_growth_hardening", ROOT / "plugins/peliane-growth/__init__.py")
s = mem_pkg.store
vec = mem_pkg.vectors
ent = mem_pkg.entities
storage = growth_pkg.storage
DAY = s.DAY
BASE = 1700000000


class TestStorageHardening(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.folder = self.home / "plugin-data" / phase3.NAME

    def ask(self, text, n=0, session="demo", cwd=""):
        return s.process(self.folder, session, text, cwd, s.digest("alice"), BASE + n * DAY)

    def test_blind_spot_1_retention_caps_and_permanent_revoked(self):
        # Create 6 versions of the same note (1 active + 5 superseded)
        self.ask("记住：接口协议=v1", 0)
        for v in range(2, 7):
            self.ask(f"更正：接口协议=v{v}", v)

        # Create a note and forget it, plus create an entity and forget it (permanent anti-resurrection)
        self.ask("记住：秘密项目=alpha", 1)
        self.ask("忘掉秘密项目", 2)
        self.ask("建档：人物=测试人物", 1)
        self.ask("忘掉实体：测试人物", 2)

        with s.opened(self.folder) as db:
            # Verify superseded versions have no stale note_vectors
            sup_vecs = db.execute(
                "SELECT count(*) FROM note_vectors v JOIN notes n ON n.id=v.note_id WHERE n.status=2"
            ).fetchone()[0]
            self.assertEqual(sup_vecs, 0)

            # Seed old + recent episodes
            for i in range(5):
                db.execute(
                    "INSERT INTO episodes(uid,day,channel,topics,summary,md_relpath,start_ts,end_ts) VALUES(?,?,?,?,?,?,?,?)",
                    (f"ep-old-{i}", f"2020-01-0{i+1}", "onebot", "旧话题", "旧摘要", "", BASE - 250 * DAY, BASE - 200 * DAY),
                )
            db.execute(
                "INSERT INTO episodes(uid,day,channel,topics,summary,md_relpath,start_ts,end_ts) VALUES(?,?,?,?,?,?,?,?)",
                ("ep-new", "2023-11-20", "onebot", "新话题", "新摘要", "", BASE + 9 * DAY, BASE + 10 * DAY),
            )
            # Seed 250 guard.seen rows
            for i in range(250):
                db.execute("INSERT OR IGNORE INTO guard.seen(session,scope,boundary) VALUES(?,?,?)", (f"sess-{i}", "personal", ""))
            # Seed 550 guard.topic_cuts (some > 365d old, some recent)
            for i in range(550):
                st = BASE - 400 * DAY if i < 20 else BASE + 5 * DAY + i
                db.execute("INSERT OR REPLACE INTO guard.topic_cuts(scope,term_sig,stamp) VALUES(?,?,?)", ("personal", f"sig-{i}", st))

            revoked_before = db.execute("SELECT count(*) FROM guard.revoked").fetchone()[0]
            ent_revoked_before = db.execute("SELECT count(*) FROM guard.entity_revoked").fetchone()[0]
            self.assertGreater(revoked_before, 0)
            self.assertGreater(ent_revoked_before, 0)

            # Run tidy at day 10 (within 180d TTL, tests max-3 version cap + seen/topic_cuts/episodes caps)
            s.tidy(db, BASE + 10 * DAY, preview=False)

            sup_count = db.execute("SELECT count(*) FROM notes WHERE status=2 AND title='接口协议'").fetchone()[0]
            self.assertEqual(sup_count, s.SUPERSEDED_MAX_VERSIONS)
            self.assertEqual(db.execute("SELECT count(*) FROM episodes").fetchone()[0], 1)
            self.assertLessEqual(db.execute("SELECT count(*) FROM guard.seen").fetchone()[0], s.SEEN_MAX_ROWS)
            self.assertLessEqual(db.execute("SELECT count(*) FROM guard.topic_cuts").fetchone()[0], s.TOPIC_CUT_MAX_ROWS)

            # Run tidy at day 1000: superseded versions expire, but revoked & entity_revoked NEVER expire
            s.tidy(db, BASE + 1000 * DAY, preview=False)
            self.assertEqual(db.execute("SELECT count(*) FROM notes WHERE status=2 AND title='接口协议'").fetchone()[0], 0)
            self.assertGreaterEqual(db.execute("SELECT count(*) FROM guard.revoked").fetchone()[0], revoked_before)
            self.assertEqual(
                db.execute("SELECT count(*) FROM guard.revoked WHERE reason='forgotten'").fetchone()[0], 1
            )
            self.assertEqual(db.execute("SELECT count(*) FROM guard.entity_revoked").fetchone()[0], ent_revoked_before)

    def test_blind_spot_2_stale_todo_and_vector_limit(self):
        long_body = "整理年度归档清单" + "补充细节" * 18 + "编号9021" + "附加说明" * 15 + "待核对完成"
        self.ask(f"待办：旧任务={long_body}", 0, cwd="/proj")
        self.ask("待办：新任务=提交发布脚本", 95, cwd="/proj")

        # Day 96 triggers tidy: 旧任务 (>90d) compacts to stage=1; 新任务 stays stage=0
        resumed = self.ask("接着上次", 96, cwd="/proj")[1]
        self.assertIn("提交发布脚本", resumed)
        # 旧任务 is still recallable when asked explicitly by title
        recalled = self.ask("旧任务", 96, cwd="/proj")[1]
        self.assertIn("9021", recalled)

        with s.opened(self.folder) as db:
            old_row = db.execute("SELECT id, stage, body FROM notes WHERE title='旧任务'").fetchone()
            self.assertEqual(old_row["stage"], 1)
            self.assertIn("…", old_row["body"])
            old_id = old_row["id"]

        # Restoring puts it back to stage=0
        reply = self.ask(f"恢复记忆#{old_id}", 96, cwd="/proj")[0]
        self.assertIn("已更新", reply)
        with s.opened(self.folder) as db:
            self.assertEqual(db.execute("SELECT stage FROM notes WHERE id=?", (old_id,)).fetchone()["stage"], 0)

        # Verify vectors.search_similar honors max_candidates cap
        import numpy as np
        fake_vec = np.ones(8, dtype=np.float32)
        fake_vec /= np.linalg.norm(fake_vec)
        blob = fake_vec.astype(np.float16).tobytes()
        with s.opened(self.folder) as db:
            for i in range(5):
                nid = s.put(db, "personal", f"向量条目{i}", f"内容{i}", "决定", BASE + i * DAY, "demo")
                db.execute(
                    "INSERT OR REPLACE INTO note_vectors(note_id, vec_f16, model_ver) VALUES(?,?,?)",
                    (nid, blob, vec.MODEL_VER),
                )
            with patch.object(vec, "embed", return_value=fake_vec):
                hits = vec.search_similar(db, "测试", {"personal"}, max_candidates=2)
                self.assertEqual(len(hits), 2)

    def test_blind_spot_3_qq_days_archive_and_db_hygiene(self):
        qq_dir = self.home / "plugin-data/peliane-growth/qq-days"
        qq_dir.mkdir(parents=True, exist_ok=True)
        old_files = {
            "2026-01-10.md": "# day 1\nhello\n",
            "2026-02-15.md": "# day 2\nworld\n",
        }
        recent_file = "2026-12-10.md"
        for name, content in old_files.items():
            (qq_dir / name).write_text(content, encoding="utf-8")
        (qq_dir / recent_file).write_text("# recent\n", encoding="utf-8")

        # 2026-12-18 timestamp
        ts_now = 1797590400.0
        dry = storage.archive_old_qq_days(self.home, ts_now, retain_days=90, dry_run=True)
        self.assertEqual(sorted(dry["archived_files"]), sorted(old_files.keys()))
        self.assertTrue((qq_dir / "2026-01-10.md").exists())

        res = storage.archive_old_qq_days(self.home, ts_now, retain_days=90, dry_run=False)
        self.assertEqual(sorted(res["archived_files"]), sorted(old_files.keys()))
        self.assertFalse((qq_dir / "2026-01-10.md").exists())
        self.assertTrue((qq_dir / recent_file).exists())
        archive_path = qq_dir / "archive/2026-Q1.tar.gz"
        self.assertTrue(archive_path.is_file())

        # Add another Q1 file later and ensure merge preserves prior members
        (qq_dir / "2026-03-01.md").write_text("# day 3\nmerged\n", encoding="utf-8")
        storage.archive_old_qq_days(self.home, ts_now, retain_days=90, dry_run=False)
        with tarfile.open(archive_path, "r:gz") as tf:
            names = sorted(tf.getnames())
            self.assertEqual(names, ["2026-01-10.md", "2026-02-15.md", "2026-03-01.md"])

        # Plugin DB hygiene: create a fragmented plugin DB and verify conditional VACUUM
        db_dir = self.home / "plugin-data/peliane-growth"
        db_path = db_dir / "growth.db"
        conn = sqlite3.connect(db_path)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("CREATE TABLE t(x TEXT)")
        conn.executemany("INSERT INTO t VALUES(?)", [("a" * 4000,) for _ in range(120)])
        conn.commit()
        conn.execute("DELETE FROM t WHERE rowid <= 100")
        conn.commit()
        conn.close()

        # Also create host state.db and agent.log to verify watermark warning & non-mutation
        state_db = self.home / "state.db"
        state_db.write_bytes(b"0" * 2048)
        log_dir = self.home / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        (log_dir / "agent.log").write_bytes(b"x" * 2048)

        dbs = storage.maintain_plugin_dbs(self.home, min_vacuum_bytes=1024, freelist_ratio=0.25, dry_run=False)
        self.assertEqual(len(dbs), 1)
        self.assertTrue(dbs[0]["checkpointed"])
        self.assertTrue(dbs[0]["vacuumed"])
        self.assertLess(dbs[0]["size_after"], dbs[0]["size_before"])

        warnings = storage.check_host_watermarks(self.home, state_db_warn_bytes=1024, agent_log_warn_bytes=1024)
        self.assertEqual(len(warnings), 2)
        self.assertEqual(state_db.stat().st_size, 2048)

    def test_blind_spot_4_snowluma_allowlist_and_protection(self):
        import os
        sl_dir = self.home / "snowluma"
        qq = sl_dir / "persist/config/QQ"
        acc = qq / "nt_qq_test123"
        # Allowlisted files (old + recent)
        old_log = acc / "nt_data/log/old.log"
        new_log = acc / "nt_data/log/new.log"
        old_pic = acc / "nt_data/Pic/old.jpg"
        old_cache = qq / "Cache/entry.bin"
        # Protected files (even if very old, MUST NEVER be touched)
        prot_db = acc / "nt_db/nt_msg.db"
        prot_mmkv = acc / "nt_data/mmkv/login.bin"
        prot_emoji = acc / "nt_data/Emoji/pack.zip"
        prot_cookies = qq / "Cookies"
        prot_global = qq / "global/config.db"

        for p in (old_log, new_log, old_pic, old_cache, prot_db, prot_mmkv, prot_emoji, prot_cookies, prot_global):
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"x" * 1024)

        now_ts = 1797590400.0
        old_mtime = now_ts - 30 * 86400
        for p in (old_log, old_pic, old_cache, prot_db, prot_mmkv, prot_emoji, prot_cookies, prot_global):
            os.utime(p, (old_mtime, old_mtime))
        os.utime(new_log, (now_ts - 2 * 86400, now_ts - 2 * 86400))

        dry = storage.maintain_snowluma_cache(sl_dir, ts=now_ts, retain_days=14, dry_run=True)
        self.assertEqual(dry["removed_files"], 3)
        self.assertEqual(dry["reclaimed_bytes"], 3072)
        self.assertTrue(old_log.exists())

        applied = storage.maintain_snowluma_cache(sl_dir, ts=now_ts, retain_days=14, dry_run=False)
        self.assertEqual(applied["removed_files"], 3)
        self.assertFalse(old_log.exists())
        self.assertFalse(old_pic.exists())
        self.assertFalse(old_cache.exists())
        # Recent allowlisted file and ALL protected files remain intact
        self.assertTrue(new_log.exists())
        for p in (prot_db, prot_mmkv, prot_emoji, prot_cookies, prot_global):
            self.assertTrue(p.exists(), f"Protected file should never be deleted: {p}")

        # Watermark check triggers when QQ dir exceeds threshold
        warns = storage.check_snowluma_watermarks(sl_dir, qq_warn_bytes=1024, check_colima=False)
        self.assertEqual(len(warns), 1)
        self.assertIn("SnowLuma QQ dir", warns[0])


if __name__ == "__main__":
    unittest.main()
