"""One private, bounded request from the bundled WKWebView, over stdio only."""
import asyncio
import base64
import hashlib
from datetime import datetime, timedelta, timezone
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave

SHANGHAI_TZ = timezone(timedelta(hours=8))
_BRIDGE_DIR = Path(__file__).resolve().parent
if str(_BRIDGE_DIR) not in sys.path:
    sys.path.insert(0, str(_BRIDGE_DIR))
try:
    import installer as _installer
except Exception:
    _installer = None

HERMES_PAYLOAD = Path(os.environ.get(
    "HERMES_APP_PAYLOAD",
    "/Applications/Hermes Agent.app/Contents/Resources/agent-payload",
)).expanduser()
HERMES_BIN = (
    _installer.detect_hermes_bin()
    if _installer is not None
    else Path(os.environ.get("HERMES_BIN", str(HERMES_PAYLOAD / "bin/hermes"))).expanduser()
)
DESKTOP_TOOLSETS = os.environ.get(
    "PELIANE_DESKTOP_TOOLSETS",
    "web,vision,tts,file,cronjob,clarify,todo,skills,image_gen",
)
PERLICA_TTS_API = os.environ.get("PELIANE_TTS_API", "http://127.0.0.1:9880/tts").strip()
PERLICA_REF_AUDIO = os.environ.get(
    "PELIANE_TTS_REF_AUDIO",
    str(Path.home() / "GPT-SoVITS/weights/perlica/ref2.wav"),
).strip()
PERLICA_PROMPT_TEXT = os.environ.get(
    "PELIANE_TTS_PROMPT_TEXT",
    "管理员，我会继续努力的，作为监督。",
)

# Backchannel short templates (inspired by momori777/Artemis Sakura backchanneling, Apache 2.0)
BACKCHANNEL_BANK = {
    "greeting": ["嗯，我在呢。"],
    "question": ["嗯，我想想。", "我查一下看。"],
    "tired": ["辛苦啦，先歇口气。"],
    "default": ["嗯嗯，我在听。", "好，等我一下。"],
}


def scope(core, name):
    if name in ("", "个人"):
        return "personal"
    if name.startswith("/") and len(name) <= 512:
        return core.scope("", name)[0]
    if not re.fullmatch(r"[\w .+-]{1,40}", name):
        raise ValueError("project")
    return core.scope("【" + name + "】", "")[0]


def style(home, now):
    try:
        path, = (home / "plugin-data").glob("agent-plugin-partner-style-*/state.json")
        data = json.loads(path.read_bytes())["style_v1"]
        r = data.get("trial")
        return dict(paused=bool(data["paused"]), trial=(
            dict(scene=r["scene"], dim=r["dim"], end=r["end"]) if r and r["end"] > now else None))
    except (ValueError, TypeError, KeyError, OSError):
        return None



def profile_config(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 8192:
        raise ValueError("invalid profile resource")
    card = json.loads(path.read_bytes())
    if not isinstance(card, dict) or set(card) != {
        "schema_version", "character_version", "avatar_asset",
        "reviewed_soul_sha256", "summary", "optional_traits"
    } or type(card["schema_version"]) is not int or card["schema_version"] != 1:
        raise ValueError("unsupported character schema")
    traits = card["optional_traits"]
    if (not isinstance(traits, dict) or len(traits) > 6
            or not all(0 < len(k) <= 20 for k in traits)
            or not all(isinstance(x, str) and x.strip() and len(x) <= 240
                       for x in [card["summary"], *traits.values()])
            or not re.fullmatch(r"[0-9]{1,4}(?:\.[0-9]{1,4}){1,2}", card["character_version"])
            or not re.fullmatch("[a-f0-9]{64}", card["reviewed_soul_sha256"])
            or card["avatar_asset"] != "monogram"):
        raise ValueError("invalid display fields")
    return card


def identity(home):
    result = {"status": "unavailable", "avatar_asset": "monogram"}
    here = Path(__file__).resolve().parent
    path = here / "character.json" if here.name == "Resources" else here.parent / "config/character.json"
    try:
        card = profile_config(path)
        soul = home / "SOUL.md"
        if soul.is_symlink() or not soul.is_file() or soul.stat().st_size > 262144:
            return result
        if hashlib.sha256(soul.read_bytes()).hexdigest() != card["reviewed_soul_sha256"]:
            return dict(result, status="changed")
        return dict(result, status="verified", version=card["character_version"],
                    summary=card["summary"], traits=card["optional_traits"])
    except (OSError, ValueError, TypeError):
        return result


def character(data, core, sc, label, now, profile):
    """Project existing snapshot rows only. Never open a second database."""
    recent = max((s for s in data["signals"] if now-86400 < s["at"] <= now),
                 key=lambda s: (s["at"], s["id"]), default=None)
    dims = [dict(label=k, value=v, base=b, limits=list(limits))
            for k, v, b, limits in zip(("活跃", "亲切", "耐心", "专注"),
                                        data["mood"][0], core.BASE, core.LIMITS, strict=True)]
    items = []
    books = {b["id"]: b for b in data["books"]}
    goal = next((g for g in data["goals"] if g["state"] == "跟进中"
                 and g["seed"] in books and books[g["seed"]]["question"]), None)
    if goal:
        items.append(dict(kind="goal", scope="global", id=goal["id"], date=goal["opened"],
                          title=books[goal["seed"]]["question"], detail=goal["reason"]))
    elif books:
        book = max(books.values(), key=lambda b: (b["day"], b["id"]))
        items.append(dict(kind="book", scope="global", id=book["id"], date=book["day"],
                          title=book["title"], detail=book["topic"]))
    trial = max((t for t in data["trials"] if t["start"] <= now < t["until"]),
                key=lambda t: t["start"], default=None)
    if trial:
        items.append(dict(kind="trial", scope="current", id=trial["last"], date=trial["start"],
                          title=trial["task"], detail=trial["method"], until=trial["until"]))
    return dict(schema_version=1, as_of=datetime.fromtimestamp(now, core.TZ).isoformat(timespec="seconds"),
                scope="个人" if sc == "personal" else "目录项目" if label.startswith("/") else label,
                personal=sc == "personal", identity=profile, highlights=items,
                expression=dict(dimensions=dims, latest=recent["id"] if recent else None),
                availability=dict(expression="paused" if data["paused"] or not data["modules"]["情绪记录"]
                                  else "ready" if recent else "empty",
                                  reading="paused" if data["paused"] or not data["modules"]["自主阅读"]
                                  or (goal and not data["modules"]["自主目标"]) else "ready" if books else "empty",
                                  trial="paused" if data["paused"] or not data["modules"]["每日反思"]
                                  or not data["modules"]["偏好试调"] else "ready" if trial else "empty"))


def channel_status(home, now):
    # This is the same local heartbeat used by peliane_tick. No network probes.
    state = {"feishu": "unknown", "qq": "unknown"}
    try:
        import yaml
        plugins = yaml.safe_load((home / "config.yaml").read_bytes())["plugins"]
        names = ("partner-style", "peliane-memory", "peliane-growth", "peliane-contact")
        hashes = {plugins["entries"][name]["settings"].get("feishu_owner_hash") for name in names}
        if "feishu" not in plugins["enabled"] or "feishu" in plugins.get("disabled", []):
            state["feishu"] = "disabled"
        elif len(hashes) == 1 and re.fullmatch("[a-f0-9]{64}", next(iter(hashes)) or ""):
            state["feishu"] = "configured"
        else:
            state["feishu"] = "unbound"
    except Exception:
        pass
    base = home / "plugin-data/onebot-platform/relay"
    status_file = base / "status.json"
    if status_file.is_file() and not status_file.is_symlink():
        try:
            # Read once so timestamp, SnowLuma relay and Hermes refer to the same heartbeat.
            status = json.loads(status_file.read_bytes())
            if not isinstance(status, dict) or status.get("identity") != "Jiemin":
                return state
            if not 0 <= now - float(status["updated"]) <= 90:
                state["qq"] = "stale"
            elif status.get("hermes_connected") is not True or status.get("upstream_connected") is not True:
                state["qq"] = "disconnected"
            elif status.get("online") is not True or status.get("good") is not True or status.get("bot_identity_ok") is not True:
                state["qq"] = "offline"
            else:
                state["qq"] = "fresh"
        except (KeyError, OSError, TypeError, ValueError):
            pass
    return state


def scoped_contact(contact, data, personal):
    """Hide personal recollections outside personal scope and validate target IDs."""
    if not contact:
        return
    ids = {"回顾": {x["id"] for x in data["evidence"]} if personal else set(),
           "阅读": {b["id"] for b in data["books"]}}
    ids["观点"] = ids["阅读"]
    for row in [contact.get("sharing"), *contact.get("history", [])]:
        if not row:
            continue
        kind = row["kind"]
        if kind == "回顾" and not personal:
            row.update(body="个人回顾仅在个人范围展示", refs=[], details="")
        elif ((row is contact.get("sharing") and not row.get("refs"))
              or (row.get("refs") and not set(row["refs"]) <= ids.get(kind, set()))):
            row.update(body="来源已撤回或过期", refs=[], details="")
            if row is contact.get("sharing"):
                contact["sharing"] = None


def memory_snapshot(home, sc, now, action=""):
    """M4: Read-only/confirmed-action view over peliane-memory entities, notes, candidates, and episodes."""
    notice = ""
    try:
        folders = list((home / "plugin-data").glob("agent-plugin-peliane-memory-*"))
        if not folders:
            return None, ""
        folder = folders[0]
        if folder.is_symlink() or any(p.is_symlink() or p.stat().st_uid != os.getuid() for p in (folder, folder.parent)):
            return None, ""
        import importlib.util
        mem_init = home / "plugins/peliane-memory/__init__.py"
        if not mem_init.is_file():
            return None, ""
        spec = importlib.util.spec_from_file_location("peliane_mem_bridge", mem_init)
        pkg = sys.modules.get("peliane_mem_bridge")
        if pkg is None:
            pkg = importlib.util.module_from_spec(spec)
            sys.modules["peliane_mem_bridge"] = pkg
            spec.loader.exec_module(pkg)
        st, ent = pkg.store, pkg.entities
        with st.opened(folder) as db:
            if action:
                if m := re.fullmatch(r"忘掉实体#(\d{1,12})", action):
                    eid = int(m[1])
                    row = db.execute("SELECT canonical_name FROM entities WHERE id=?", (eid,)).fetchone()
                    if row:
                        cnt = ent.remove_entity(db, eid, now, "forgotten")
                        notice = f"已忘掉实体「{row['canonical_name']}」及关联的 {cnt} 条记忆。"
                    else:
                        notice = "未找到该实体。"
                elif m := re.fullmatch(r"忘掉#(\d{1,12})", action):
                    nid = int(m[1])
                    row = db.execute("SELECT * FROM notes WHERE id=? AND status=1", (nid,)).fetchone()
                    if row:
                        st.revoke(db, row, now, "forgotten")
                        notice = f"已忘掉记忆 #{nid}。"
                    else:
                        notice = "未找到该生效记忆。"
                elif re.fullmatch(r"(?:确认候选|忽略候选)#\d{1,12}", action):
                    notice = st.manage(db, sc, action, now, "dashboard") or ""
            entities_out = []
            for e in db.execute("SELECT * FROM entities ORDER BY id DESC LIMIT 40").fetchall():
                als = [r["alias_raw"] for r in db.execute("SELECT alias_raw FROM entity_aliases WHERE entity_id=?", (e["id"],)).fetchall()]
                cnt = db.execute("SELECT count(*) FROM note_entities ne JOIN notes n ON n.id=ne.note_id WHERE ne.entity_id=? AND n.status=1", (e["id"],)).fetchone()[0]
                entities_out.append(dict(
                    id=e["id"], kind=ent.KIND_LABELS.get(e["kind"], e["kind"]),
                    name=e["canonical_name"], qualifier=e["qualifier"],
                    relation=e["relation_to_owner"], aliases=als, count=cnt,
                ))
            candidates_out = [
                dict(id=r["id"], kind=r["kind"], title=r["title"], body=r["body"],
                     date=datetime.fromtimestamp(r["born"]).strftime("%Y-%m-%d"))
                for r in db.execute("SELECT * FROM notes WHERE status=0 ORDER BY id DESC LIMIT 20").fetchall()
            ]
            notes_out = [
                dict(id=r["id"], kind=r["kind"], title=r["title"], body=r["body"],
                     scope=r["scope"], stage=r["stage"], hits=r["hit_count"], version=r["version"],
                     born=r["born"], confirmed=r["confirmed"],
                     date=datetime.fromtimestamp(r["confirmed"]).strftime("%Y-%m-%d"))
                for r in db.execute("SELECT * FROM notes WHERE scope=? AND status=1 ORDER BY id DESC LIMIT 60", (sc,)).fetchall()
            ]
            superseded_out = [
                dict(id=r["id"], kind=r["kind"], title=r["title"], body=r["body"],
                     version=r["version"],
                     valid_from=datetime.fromtimestamp(r["valid_from"] or r["born"]).strftime("%Y-%m-%d"),
                     valid_to=datetime.fromtimestamp(r["valid_to"]).strftime("%Y-%m-%d") if r["valid_to"] else "")
                for r in db.execute(
                    "SELECT * FROM notes WHERE scope=? AND status=2 ORDER BY coalesce(valid_to, born) DESC LIMIT 20",
                    (sc,),
                ).fetchall()
            ]
            episodes_out = [
                dict(day=r["day"], topics=r["topics"], summary=r["summary"], end_ts=r["end_ts"])
                for r in db.execute("SELECT * FROM episodes ORDER BY day DESC LIMIT 20").fetchall()
            ]
            relations_out = [
                dict(from_id=r["src_entity_id"], to_id=r["dst_entity_id"], kind=r["rel_type"])
                for r in db.execute("SELECT src_entity_id, dst_entity_id, rel_type FROM entity_relations LIMIT 120").fetchall()
            ]
            note_ids = {n["id"] for n in notes_out}
            links_out = [
                dict(note_id=r["note_id"], entity_id=r["entity_id"], role=r["role"])
                for r in db.execute("SELECT note_id, entity_id, role FROM note_entities LIMIT 240").fetchall()
                if r["note_id"] in note_ids
            ]
            return dict(entities=entities_out, candidates=candidates_out, notes=notes_out,
                        superseded=superseded_out, episodes=episodes_out,
                        relations=relations_out, links=links_out,
                        vec=pkg.vectors.available()), notice
    except Exception:
        return None, ("操作未确认，请刷新核对。" if action else "")


_HEALTH_CACHE = {"ts": 0.0, "data": None}
_APPLE_CAL_CACHE = {"ts": 0.0, "status": "unknown", "items": []}


def _read_apple_calendar_cached(home, now):
    if 0 <= now - _APPLE_CAL_CACHE["ts"] < 60 and _APPLE_CAL_CACHE["status"] != "unknown":
        return _APPLE_CAL_CACHE["status"], list(_APPLE_CAL_CACHE["items"])
    app = home / "helpers/PelianeCalendar.app"
    if not app.is_dir():
        app = home.parent / "Applications/PelianeCalendar.app"
    if not app.is_dir():
        return "missing", []
    import tempfile
    try:
        with tempfile.NamedTemporaryFile() as handle:
            subprocess.run(
                ["/usr/bin/open", "-W", "-n", "-g", "--stdout", handle.name, str(app), "--args", "--read"],
                check=True,
                timeout=6,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            payload = json.loads(Path(handle.name).read_bytes() or b"{}")
        status = str(payload.get("status") or "unknown")
        items = payload.get("items") if isinstance(payload.get("items"), list) else []
        _APPLE_CAL_CACHE.update(ts=now, status=status, items=items)
        return status, list(items)
    except Exception:
        return "unavailable", []


def calendar_snapshot(home, data, mem_data, contact, now, read_apple=True):
    """Unified Google-Calendar-style feed: Apple events + Memory todos + interactions + user reminders."""
    entries = []
    apple_status = "skipped"
    if read_apple:
        apple_status, raw_events = _read_apple_calendar_cached(home, now)
        for ev in raw_events:
            try:
                st = datetime.fromtimestamp(float(ev["start"]), SHANGHAI_TZ)
                en = datetime.fromtimestamp(float(ev["end"]), SHANGHAI_TZ)
                entries.append({
                    "id": f"ev:{ev.get('uid') or ev['start']}",
                    "day": st.date().isoformat(),
                    "time": f"{st:%H:%M}–{en:%H:%M}",
                    "kind": "event",
                    "source": "Apple 日历",
                    "title": str(ev.get("title") or "未命名日程"),
                    "detail": "",
                })
            except (KeyError, TypeError, ValueError, OSError):
                continue

    # 2. Active Memory 2.0 todos
    for n in (mem_data or {}).get("notes", []):
        if n.get("kind") == "待办":
            entries.append({
                "id": f"todo:{n['id']}",
                "day": n.get("date") or datetime.fromtimestamp(now, SHANGHAI_TZ).date().isoformat(),
                "time": "待办",
                "kind": "todo",
                "source": "记忆待办",
                "title": n.get("title") or "待办事项",
                "detail": n.get("body") or "",
            })

    # 3. Notable interactions (episodes + daily journal + grouped signals)
    for ep in (mem_data or {}).get("episodes", []):
        if ep.get("day"):
            entries.append({
                "id": f"ep:{ep['day']}",
                "day": ep["day"],
                "time": "情景",
                "kind": "interaction",
                "source": "夜间情景",
                "title": ep.get("topics") or "当日对话摘要",
                "detail": ep.get("summary") or "",
            })
    for j in (data or {}).get("journal", []):
        day_str = j.get("day") or ""
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day_str):
            entries.append({
                "id": f"j:{day_str}:{j.get('kind', '')}",
                "day": day_str,
                "time": j.get("kind") or "反思",
                "kind": "interaction",
                "source": "成长反思",
                "title": f"{j.get('kind') or '记录'} · 值得记录的互动",
                "detail": str(j.get("body") or "")[:180],
            })
    sig_by_day = {}
    for s in (data or {}).get("signals", []):
        day_str = s.get("day") or ""
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", day_str):
            sig_by_day.setdefault(day_str, []).append(s.get("tag") or "互动")
    for day_str, tags in sig_by_day.items():
        entries.append({
            "id": f"sig:{day_str}",
            "day": day_str,
            "time": "互动",
            "kind": "interaction",
            "source": "互动标记",
            "title": f"互动记录 {len(tags)} 次",
            "detail": "、".join(tags[:6]),
        })

    # 4. User reminders (Hermes cron/jobs.json + peliane-contact focus items)
    jobs_path = home / "cron/jobs.json"
    if jobs_path.is_file() and not jobs_path.is_symlink():
        try:
            raw_jobs = json.loads(jobs_path.read_text(encoding="utf-8"))
            jobs = raw_jobs if isinstance(raw_jobs, list) else raw_jobs.get("jobs", [])
            for job in jobs:
                if not isinstance(job, dict) or not job.get("enabled"):
                    continue
                name = str(job.get("name") or "").strip()
                if "主动联系本机巡检" in name:
                    continue  # skip 10-minute internal heartbeat
                next_run = str(job.get("next_run_at") or "").strip()
                if len(next_run) >= 10:
                    day_str = next_run[:10]
                    hhmm = next_run[11:16] if len(next_run) >= 16 else "定时"
                    entries.append({
                        "id": f"rem:{job.get('id') or name}",
                        "day": day_str,
                        "time": hhmm,
                        "kind": "reminder",
                        "source": "提醒任务",
                        "title": name or "定时提醒",
                        "detail": str((job.get("schedule") or {}).get("display") or job.get("schedule_display") or ""),
                    })
        except (OSError, ValueError, TypeError):
            pass
    for fc in (contact or {}).get("focus", []):
        due = str(fc.get("due") or "")
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", due):
            entries.append({
                "id": f"focus:{due}:{fc.get('label', '')}",
                "day": due,
                "time": "关注",
                "kind": "reminder",
                "source": "跟进关注",
                "title": fc.get("label") or "待跟进事项",
                "detail": "主动联系关注清单",
            })

    entries.sort(key=lambda e: (e["day"], e["time"], e["kind"]))
    return {
        "today": datetime.fromtimestamp(now, SHANGHAI_TZ).date().isoformat(),
        "apple_status": apple_status,
        "entries": entries,
    }


def system_health(home, plugin, now):
    """Fast, cached read-only summary of plugin DBs, calendar helper, and host watermarks."""
    if _HEALTH_CACHE["data"] is not None and 0 <= now - _HEALTH_CACHE["ts"] < 60:
        return _HEALTH_CACHE["data"]
    helper_new = home / "helpers/PelianeCalendar.app"
    helper_old = home.parent / "Applications/PelianeCalendar.app"
    cal_helper = "helpers" if helper_new.is_dir() else "legacy" if helper_old.is_dir() else "missing"
    db_total = 0
    db_count = 0
    db_items = []
    warnings = []
    storage_mod = getattr(plugin, "storage", None)
    if storage_mod is not None:
        try:
            for p in storage_mod.discover_plugin_dbs(home):
                sz = p.stat().st_size
                db_count += 1
                db_total += sz
                db_items.append({"name": f"{p.parent.name}/{p.name}", "kb": round(sz / 1024, 1)})
            warnings = list(storage_mod.check_host_watermarks(home))
        except Exception:
            pass
    info = {
        "calendar_helper": cal_helper,
        "plugin_db_count": db_count,
        "plugin_db_kb": round(db_total / 1024, 1),
        "db_items": db_items,
        "warnings": warnings,
    }
    _HEALTH_CACHE["ts"] = now
    _HEALTH_CACHE["data"] = info
    return info


def respond(home, plugin, request):
    sc = scope(plugin.core, request["scope"].strip())
    q = request.get("action", "")
    section = str(request.get("section", "") or "").strip()
    now = time.time()
    path = home / "plugin-data/peliane-growth/growth.db"
    if not path.is_file() or any(p.is_symlink() or p.stat().st_uid != os.getuid()
                                 for p in (home, path.parent, path)):
        raise PermissionError("profile")
    with plugin.core.dbopen(home) as db:
        if not plugin.inquiry.binding(home, db):
            raise PermissionError("binding")
        is_contact = q.startswith("联系·")
        is_memory = q.startswith("记忆·")
        community_action = hasattr(plugin, "community") and plugin.community.accepts(q)
        if community_action:
            notice = ""
        elif plugin.portrait.accepts(q):
            notice = plugin.portrait.command(db, sc, q, now)
        else:
            notice = plugin.panel.apply(home, db, sc, q, now) if q and not is_contact and not is_memory else ""
        data = plugin.panel.snapshot(db, sc, now)
        if section in ("", "all_v2", "community", "laboratory", "explore"):
            try:
                data["community"] = plugin.community.snapshot(home, db, now, q if community_action else "")
                notice = data["community"]["notice"] or notice
            except Exception:
                data["community"] = None
                if community_action:
                    notice = "社区笔记不可用，未确认更改。"
        else:
            data["community"] = None
        if section in ("", "all_v2", "portrait", "interactions"):
            try:
                data["portrait"] = plugin.portrait.snapshot(home, db, sc, now)
            except Exception:
                data["portrait"] = None
        else:
            data["portrait"] = None
    contact = None
    contact_state = "unavailable"
    if section in ("", "all_v2", "home", "contacts", "preferences", "records") or is_contact:
        folder = home / "plugin-data/peliane-contact"
        dbfile = folder / "desk.db"
        if dbfile.is_file() and all(not p.is_symlink() and p.stat().st_uid == os.getuid()
                                     for p in (folder, dbfile)):
            try:
                from peliane_tick import load
                desk = load(home)
                contact = desk.policy.panel(home, now, q[3:] if is_contact else "")
                notice = contact["notice"] or notice
                contact["verified"] = desk.confirmed(home,desk.transport.owner(home))
                scoped_contact(contact, data, sc == "personal")
                contact_state = "ready"
            except PermissionError as exc:
                contact = None
                if str(exc) == "binding":
                    contact_state = "unbound"
            except Exception:
                contact = None
    if is_contact and contact is None:
        notice = "未确认变更，请刷新查看本人绑定与当前状态。"
    mem_data, mem_notice = (None, "")
    if section in ("", "all_v2", "home", "memories", "memory") or is_memory:
        mem_data, mem_notice = memory_snapshot(home, sc, now, q[3:] if is_memory else "")
        if mem_notice:
            notice = mem_notice
    try:
        data["character"] = character(data, plugin.core, sc, request["scope"].strip(), now, identity(home))
        data["character"]["runtime"] = dict(channel_status(home, now), contact=contact_state)
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError):
        pass  # An older plugin can still serve the legacy overview.
    out = dict(data, contact=contact, notice=notice, style=style(home, now))
    if mem_data is not None:
        out["memory"] = mem_data
    if section in ("all_v2", "controls", "system"):
        out["system"] = system_health(home, plugin, now)
    if section == "all_v2":
        out["desktop_chat"] = load_desktop_chat_history(home, now)
        out["calendar"] = calendar_snapshot(home, data, mem_data, contact, now, read_apple=True)
        if hasattr(plugin, "profile_card"):
            out["user_profile"] = plugin.profile_card.load(home, now=now)
        if hasattr(plugin, "agent_profile"):
            core_mood = data["mood"][0] if data.get("mood") else None
            out["agent_profile"] = plugin.agent_profile.load(home, core_mood=core_mood, now=now)
        out["avatar_assets"] = avatar_assets_snapshot(home)
    elif section == "calendar":
        out["calendar"] = calendar_snapshot(home, data, mem_data, contact, now, read_apple=True)
    elif section == "portrait" and hasattr(plugin, "profile_card"):
        out["user_profile"] = plugin.profile_card.load(home, now=now)
    return out


def avatar_assets_snapshot(home):
    """Discover local .vrm models in ~/.hermes/assets/avatar/ (hot-replaceable without rebuild)."""
    folder = Path(home) / "assets/avatar"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    models = []
    if folder.is_dir() and not folder.is_symlink():
        for p in sorted(folder.iterdir()):
            if p.is_symlink() or not p.is_file():
                continue
            if p.suffix.lower() != ".vrm":
                continue
            try:
                sz = p.stat().st_size
                if 0 < sz <= 60 * 1024 * 1024:
                    models.append({"name": p.name, "mb": round(sz / (1024 * 1024), 2)})
            except OSError:
                continue
    # Prefer peliane.vrm if user dropped a custom model, else first available .vrm
    active = ""
    names = [m["name"] for m in models]
    if "peliane.vrm" in names:
        active = "peliane.vrm"
    elif names:
        active = names[0]
    anim_dir = folder / "animations"
    anim_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    animations = []
    if anim_dir.is_dir() and not anim_dir.is_symlink():
        for p in sorted(anim_dir.iterdir()):
            if p.is_symlink() or not p.is_file() or p.suffix.lower() != ".vrma":
                continue
            try:
                sz = p.stat().st_size
                if 0 < sz <= 20 * 1024 * 1024:
                    animations.append({"name": p.name, "kb": round(sz / 1024, 1)})
            except OSError:
                continue
    return {"dir": str(folder), "active": active, "models": models, "animations": animations}


def load_avatar_vrma(home, name=""):
    target_name = str(name or "").strip()
    if not target_name or "/" in target_name or "\\" in target_name or ".." in target_name:
        return {"type": "vrma_data", "name": "", "data_b64": "", "error": "invalid_name"}
    path = Path(home) / "assets/avatar/animations" / target_name
    if not path.is_file() or path.is_symlink() or path.suffix.lower() != ".vrma":
        return {"type": "vrma_data", "name": target_name, "data_b64": "", "error": "not_found"}
    size = path.stat().st_size
    if size <= 0 or size > 20 * 1024 * 1024:
        return {"type": "vrma_data", "name": target_name, "data_b64": "", "error": "too_large"}
    return {
        "type": "vrma_data",
        "name": target_name,
        "bytes": size,
        "data_b64": base64.b64encode(path.read_bytes()).decode("ascii"),
    }


def load_avatar_vrm(home, name=""):
    snap = avatar_assets_snapshot(home)
    target_name = str(name or snap["active"] or "").strip()
    if not target_name or "/" in target_name or "\\" in target_name or ".." in target_name:
        return {"type": "avatar_data", "name": "", "data_b64": "", "error": "invalid_name"}
    folder = Path(home) / "assets/avatar"
    path = folder / target_name
    if not path.is_file() or path.is_symlink() or path.suffix.lower() != ".vrm":
        return {"type": "avatar_data", "name": target_name, "data_b64": "", "error": "not_found"}
    size = path.stat().st_size
    if size <= 0 or size > 60 * 1024 * 1024:
        return {"type": "avatar_data", "name": target_name, "data_b64": "", "error": "too_large"}
    raw = path.read_bytes()
    return {
        "type": "avatar_data",
        "name": target_name,
        "bytes": size,
        "data_b64": base64.b64encode(raw).decode("ascii"),
    }


def reveal_avatar_dir(home):
    folder = Path(home) / "assets/avatar"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        subprocess.run(["/usr/bin/open", str(folder)], check=False, timeout=5,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass
    return {"type": "avatar_dir_opened", "avatar_assets": avatar_assets_snapshot(home),
            "notice": "已打开模型目录（放入 peliane.vrm 后点重载即可替换）。"}


def _classify_backchannel(text):
    t = str(text or "").strip()
    if any(k in t for k in ("早安", "晚安", "你好", "在吗", "嗨")):
        return "greeting"
    if any(k in t for k in ("累", "困", "好烦", "难受", "压力")):
        return "tired"
    if any(k in t for k in ("?", "？", "怎么", "为什么", "多少", "什么", "帮我")):
        return "question"
    return "default"


def synthesize_perlica_wav(text, speed_factor=1.0, timeout=25):
    """Call local Perlica GPT-SoVITS HTTP API (127.0.0.1:9880) and return raw WAV bytes or b''."""
    clean = " ".join(str(text or "").split()).strip()
    if not clean or not PERLICA_TTS_API or not PERLICA_REF_AUDIO:
        return b""
    clean = re.sub(r"[`*_~#<>]", "", clean)[:220]
    payload = {
        "text": clean,
        "text_lang": "zh",
        "ref_audio_path": PERLICA_REF_AUDIO,
        "prompt_text": PERLICA_PROMPT_TEXT,
        "prompt_lang": "zh",
        "text_split_method": "cut5",
        "top_k": 15,
        "top_p": 1,
        "temperature": 1,
        "speed_factor": round(max(0.85, min(1.15, float(speed_factor))), 2),
        "seed": -1,
        "media_type": "wav",
        "streaming_mode": False,
    }
    req = urllib.request.Request(
        PERLICA_TTS_API,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            wav = resp.read()
        if len(wav) >= 1000 and wav.startswith(b"RIFF"):
            return wav
    except (urllib.error.URLError, OSError, TimeoutError, ValueError):
        pass
    return b""


_MEDIA_DIRECTIVE_RE = re.compile(r"\[\[\s*audio_as_(?:voice|file)\s*\]\]", re.I)
_MEDIA_LINE_RE = re.compile(r"^\s*MEDIA:([^\r\n]+)$", re.M)
_VOICE_PLACEHOLDER = "（语音消息）"
_ALLOWED_AUDIO_EXTS = {".wav", ".ogg", ".mp3", ".m4a", ".aac", ".flac"}


def _load_audio_as_wav_bytes(path_str, home):
    """Read a local Hermes cache audio file and convert to PCM WAV bytes if needed."""
    try:
        raw_p = Path(path_str.strip()).expanduser()
        if raw_p.is_symlink() or not raw_p.is_file():
            return b""
        resolved = raw_p.resolve()
        home_root = Path(home).expanduser().resolve()
        try:
            resolved.relative_to(home_root)
        except ValueError:
            return b""
        if resolved.suffix.lower() not in _ALLOWED_AUDIO_EXTS:
            return b""
        size = resolved.stat().st_size
        if size <= 0 or size > 15 * 1024 * 1024:
            return b""
        if resolved.suffix.lower() == ".wav":
            return resolved.read_bytes()
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tf:
            tmp_wav = Path(tf.name)
        try:
            res = subprocess.run(
                ["/usr/bin/afconvert", "-f", "WAVE", "-d", "LEI16", str(resolved), str(tmp_wav)],
                check=False,
                timeout=10,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if res.returncode == 0 and tmp_wav.is_file() and tmp_wav.stat().st_size > 44:
                return tmp_wav.read_bytes()
        finally:
            try:
                tmp_wav.unlink(missing_ok=True)
            except OSError:
                pass
    except Exception:
        pass
    return b""


def _wav_duration_sec(wav_bytes):
    """Return rounded integer duration in seconds (>=1) from PCM or EXTENSIBLE WAV bytes."""
    try:
        with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
            rate = wf.getframerate() or 1
            frames = wf.getnframes()
            return max(1, int(round(frames / float(rate))))
    except Exception:
        pass
    try:
        if len(wav_bytes) >= 44 and wav_bytes[:4] == b"RIFF" and wav_bytes[8:12] == b"WAVE":
            pos = 12
            byte_rate = 0
            data_size = 0
            while pos + 8 <= len(wav_bytes):
                cid = wav_bytes[pos:pos + 4]
                csz = struct.unpack_from("<I", wav_bytes, pos + 4)[0]
                if cid == b"fmt " and csz >= 12 and pos + 8 + 12 <= len(wav_bytes):
                    byte_rate = struct.unpack_from("<I", wav_bytes, pos + 16)[0]
                elif cid == b"data":
                    data_size = csz
                    break
                pos += 8 + csz + (csz & 1)
            if byte_rate > 0 and data_size > 0:
                return max(1, int(round(data_size / float(byte_rate))))
    except Exception:
        pass
    return 1


def _snapshot_audio_cache(home):
    folder = Path(home).expanduser() / "cache/audio"
    if not folder.is_dir():
        return set()
    try:
        return {p.name for p in folder.iterdir() if p.is_file() and not p.is_symlink()}
    except OSError:
        return set()


def _collect_new_cached_audio(home, before_names, since_ts):
    """Fallback capture when Hermes local channel strips MEDIA: before returning text."""
    folder = Path(home).expanduser() / "cache/audio"
    if not folder.is_dir():
        return []
    found = []
    try:
        candidates = []
        for p in folder.iterdir():
            if p.is_symlink() or not p.is_file():
                continue
            if p.suffix.lower() not in _ALLOWED_AUDIO_EXTS:
                continue
            st = p.stat()
            if p.name not in before_names and st.st_mtime >= since_ts - 1.5:
                candidates.append((st.st_mtime, p))
        for _, p in sorted(candidates, key=lambda x: x[0])[:3]:
            wav = _load_audio_as_wav_bytes(str(p), home)
            if wav:
                found.append({
                    "name": p.name,
                    "audio_b64": base64.b64encode(wav).decode("ascii"),
                    "duration_s": _wav_duration_sec(wav),
                })
    except OSError:
        pass
    return found


def _extract_desktop_media_and_clean(raw_text, home):
    """Extract MEDIA:<audio_path> clips as base64 WAV items and strip raw Hermes media markup."""
    text = str(raw_text or "")
    media_items = []
    seen = set()
    for m in _MEDIA_LINE_RE.finditer(text):
        p = m.group(1).strip()
        if not p or p in seen:
            continue
        seen.add(p)
        wav = _load_audio_as_wav_bytes(p, home)
        if wav:
            media_items.append({
                "name": Path(p).name,
                "audio_b64": base64.b64encode(wav).decode("ascii"),
                "duration_s": _wav_duration_sec(wav),
            })
    cleaned = _MEDIA_LINE_RE.sub("", text)
    cleaned = _MEDIA_DIRECTIVE_RE.sub("", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned, media_items


def handle_chat_audio_load(home, req):
    """On-demand load & WAV-transcode a cached desktop voice clip inside ~/.hermes/cache/audio/."""
    name = str(req.get("name") or "").strip()
    if not name or "/" in name or "\\" in name or ".." in name:
        return {"type": "chat_audio_data", "name": "", "audio_b64": "", "error": "invalid_name"}
    path = Path(home).expanduser() / "cache/audio" / name
    wav = _load_audio_as_wav_bytes(str(path), home)
    if not wav:
        return {"type": "chat_audio_data", "name": name, "audio_b64": "", "error": "not_found"}
    return {
        "type": "chat_audio_data",
        "name": name,
        "audio_b64": base64.b64encode(wav).decode("ascii"),
        "duration_s": _wav_duration_sec(wav),
    }


def handle_tts_speak(home, plugin, req):
    raw_text = str(req.get("text") or "").strip()
    text = _MEDIA_LINE_RE.sub("", raw_text)
    text = _MEDIA_DIRECTIVE_RE.sub("", text).strip()
    seq = str(req.get("seq") or "")
    if not text or text == _VOICE_PLACEHOLDER:
        return {"type": "tts_audio", "seq": seq, "text": "", "audio_b64": ""}
    speed = 1.0
    if hasattr(plugin, "agent_profile"):
        try:
            ap = plugin.agent_profile.load(home)
            by_k = {m["key"]: float(m["value"]) for m in ap.get("metrics", [])}
            sleepy = by_k.get("sleepy", 15.0)
            active = by_k.get("active", 55.0)
            speed = 1.0 - (sleepy - 15.0) * 0.0012 + (active - 55.0) * 0.001
        except Exception:
            pass
    wav = synthesize_perlica_wav(text, speed_factor=speed, timeout=25)
    return {
        "type": "tts_audio",
        "seq": seq,
        "text": text,
        "audio_b64": base64.b64encode(wav).decode("ascii") if wav else "",
    }


def handle_pet_backchannel(home, req):
    """Return a cached (<50ms on hit) short backchannel WAV clip while Hermes is thinking."""
    user_text = str(req.get("text") or "")
    turn_seq = str(req.get("turn_seq") or "")
    label = _classify_backchannel(user_text)
    choices = BACKCHANNEL_BANK.get(label) or BACKCHANNEL_BANK["default"]
    phrase = choices[abs(hash(user_text)) % len(choices)]
    cache_dir = Path(home) / "plugin-data/peliane-growth/backchannel-cache"
    cache_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    key = hashlib.sha256(phrase.encode("utf-8")).hexdigest()[:12]
    wav_path = cache_dir / f"{key}.wav"
    wav = b""
    if wav_path.is_file() and not wav_path.is_symlink():
        try:
            wav = wav_path.read_bytes()
        except OSError:
            wav = b""
    if not wav:
        wav = synthesize_perlica_wav(phrase, speed_factor=1.02, timeout=12)
        if wav:
            try:
                tmp = wav_path.with_suffix(".wav.tmp")
                tmp.write_bytes(wav)
                os.chmod(tmp, 0o600)
                os.replace(tmp, wav_path)
            except OSError:
                pass
    return {
        "type": "pet_backchannel",
        "turn_seq": turn_seq,
        "label": label,
        "text": phrase,
        "audio_b64": base64.b64encode(wav).decode("ascii") if wav else "",
    }


def _pet_dismissed_path(home):
    folder = Path(home) / "plugin-data/peliane-contact"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return folder / "pet_whisper_dismissed.json"


def _load_dismissed_whispers(home):
    p = _pet_dismissed_path(home)
    if not p.is_file() or p.is_symlink():
        return set()
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, list):
            return {str(x) for x in raw[-40:]}
    except (OSError, ValueError, TypeError):
        pass
    return set()


def dismiss_pet_whisper(home, wid):
    wid = str(wid or "").strip()[:80]
    if not wid:
        return {"type": "pet_whisper_dismissed", "ok": False}
    seen = list(_load_dismissed_whispers(home))
    if wid not in seen:
        seen.append(wid)
    p = _pet_dismissed_path(home)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(seen[-40:], ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)
    return {"type": "pet_whisper_dismissed", "ok": True, "id": wid}


def pet_whisper_snapshot(home, contact, agent_prof, now):
    """Proactive desktop pet whisper respecting peliane-contact quiet/mute preferences (zero new ports)."""
    if contact and (contact.get("muted") or contact.get("quiet")):
        return None
    dismissed = _load_dismissed_whispers(home)

    # 1. Explicit local whisper queue file if present (TTL 12h)
    qpath = Path(home) / "plugin-data/peliane-contact/pet_whisper.json"
    if qpath.is_file() and not qpath.is_symlink():
        try:
            q = json.loads(qpath.read_text(encoding="utf-8"))
            if isinstance(q, dict) and q.get("text") and 0 <= now - float(q.get("at", 0)) <= 43200:
                wid = str(q.get("id") or f"q:{int(q.get('at', 0))}")
                if wid not in dismissed:
                    return {"id": wid, "kind": str(q.get("kind") or "提醒"), "text": str(q["text"])[:160]}
        except (OSError, ValueError, TypeError):
            pass

    # 2. peliane-contact active sharing candidate (respects contact policy & quiet hours)
    sharing = (contact or {}).get("sharing")
    if isinstance(sharing, dict) and sharing.get("body"):
        wid = f"share:{sharing.get('kind', '')}:{hashlib.sha256(str(sharing['body']).encode()).hexdigest()[:10]}"
        if wid not in dismissed:
            return {"id": wid, "kind": f"想分享 · {sharing.get('kind', '日常')}", "text": str(sharing["body"])[:140]}

    # 3. Upcoming focus item due today
    today_str = datetime.fromtimestamp(now, SHANGHAI_TZ).date().isoformat()
    for fc in (contact or {}).get("focus", []):
        if str(fc.get("due") or "") == today_str and fc.get("label"):
            wid = f"focus:{today_str}:{fc['label']}"
            if wid not in dismissed:
                return {"id": wid, "kind": "今日关注", "text": f"记着今天要留意一下「{fc['label']}」。"}
    return None


def _desktop_day_str(now):
    local = datetime.fromtimestamp(now, SHANGHAI_TZ)
    boundary = local.replace(hour=3, minute=0, second=0, microsecond=0)
    if local < boundary:
        boundary -= timedelta(days=1)
    return boundary.date().isoformat()


def _load_delivery_module(home):
    for candidate in (
        home / "plugins/onebot-platform/peliane_delivery.py",
        Path(__file__).resolve().parent.parent / "integrations/onebot/peliane_delivery.py",
    ):
        if candidate.is_file() and not candidate.is_symlink():
            spec = importlib.util.spec_from_file_location("peliane_desktop_delivery", candidate)
            mod = sys.modules.get("peliane_desktop_delivery")
            if mod is None:
                mod = importlib.util.module_from_spec(spec)
                sys.modules["peliane_desktop_delivery"] = mod
                spec.loader.exec_module(mod)
            return mod
    return None


def apply_qq_presentation_rules(home, raw_text, context_hint=""):
    """Clone QQ channel rules: filter Hermes diagnostics, Flash-localize approvals (zero emoji), split 【换条】 bubbles."""
    text = str(raw_text or "").strip()
    if not text:
        return []
    mod = _load_delivery_module(home)
    if mod is None:
        return [text]
    if mod.NOTICE.match(text.lstrip()):
        return []
    localized = asyncio.run(mod.localize_system_notice_async(text, context_hint=context_hint))
    if not localized or not localized.strip():
        return []
    if hasattr(mod, "smart_bubbles"):
        parts = mod.smart_bubbles(localized)
    else:
        parts = mod.bubbles(localized) if mod.MARK in localized else [localized.strip()]
    return [p for p in parts if p]


def _desktop_chat_store_path(home):
    folder = home / "plugin-data/peliane-growth"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return folder / "desktop-chat.json"


def load_desktop_chat_history(home, now):
    day_str = _desktop_day_str(now)
    path = _desktop_chat_store_path(home)
    if not path.is_file() or path.is_symlink():
        return {"day": day_str, "messages": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("day") == day_str and isinstance(data.get("messages"), list):
            return {"day": day_str, "messages": data["messages"][-60:]}
    except (OSError, ValueError, TypeError):
        pass
    return {"day": day_str, "messages": []}


def save_desktop_chat_history(home, day_str, messages):
    path = _desktop_chat_store_path(home)
    payload = {"day": day_str, "messages": messages[-60:]}
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _invoke_hermes_desktop_turn(text, session_name, scope_label="", hermes_bin=None, hermes_home=None):
    resolved_bin = hermes_bin or (_installer.detect_hermes_bin() if _installer is not None else HERMES_BIN)
    cmd = [
        str(resolved_bin),
        "chat",
        "--query-file", "-",
        "--oneshot",
        "-Q",
        "--format", "stream-json",
        "--continue", session_name,
        "--create-if-missing",
        "--source", "gui",
        "-t", DESKTOP_TOOLSETS,
    ]
    wire_text = text
    if scope_label and scope_label != "个人":
        if scope_label.startswith("/") and Path(scope_label).is_dir():
            cmd.extend(["--in", scope_label])
        elif not text.startswith("【"):
            wire_text = f"【{scope_label}】{text}"
    sub_env = os.environ.copy()
    if hermes_home is not None:
        sub_env["HERMES_HOME"] = str(hermes_home)
    proc = subprocess.run(
        cmd,
        input=wire_text.encode("utf-8"),
        capture_output=True,
        timeout=65,
        env=sub_env,
        check=False,
    )
    chunks = []
    final_text = ""
    for line in proc.stdout.decode("utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if ev.get("type") == "text" and isinstance(ev.get("text"), str):
            chunks.append(ev["text"])
        elif ev.get("type") == "result" and isinstance(ev.get("text"), str):
            final_text = ev["text"]
    raw = final_text or "".join(chunks)
    if not raw.strip() and proc.returncode != 0:
        raise RuntimeError("hermes chat failed")
    return raw


def handle_chat_request(home, req, now=None, runner=None):
    now = time.time() if now is None else now
    rtype = req.get("type", "")
    hist = load_desktop_chat_history(home, now)
    day_str = hist["day"]
    messages = list(hist["messages"])
    if rtype == "chat_history":
        return {"type": "chat_history", "day": day_str, "messages": messages}
    if rtype == "chat_send":
        text = str(req.get("text") or "").strip()
        if not text:
            return {"type": "chat_reply", "day": day_str, "bubbles": [], "messages": messages}
        if len(text) > 2000:
            text = text[:2000]
        scope_label = str(req.get("scope") or "个人").strip()
        session_name = f"peliane-desktop-{day_str}"
        messages.append({"role": "user", "text": text, "at": int(now)})
        media_items = []
        before_audio = _snapshot_audio_cache(home) if runner is None else set()
        turn_start = time.time()
        try:
            raw_reply = (
                runner(text, session_name, scope_label)
                if runner is not None
                else _invoke_hermes_desktop_turn(text, session_name, scope_label, hermes_home=home)
            )
            cleaned_reply, media_items = _extract_desktop_media_and_clean(raw_reply, home)
            if runner is None and not media_items:
                media_items = _collect_new_cached_audio(home, before_audio, turn_start)
            bubbles = apply_qq_presentation_rules(home, cleaned_reply, context_hint=text) if cleaned_reply else []
            if not bubbles and media_items:
                bubbles = [_VOICE_PLACEHOLDER]
        except Exception:
            bubbles = ["刚刚连接本地会话没响应过来，稍后再发一次试试。"]
        ts_now = int(time.time())
        for idx, b in enumerate(bubbles):
            entry = {"role": "assistant", "text": b, "at": ts_now}
            if idx == len(bubbles) - 1 and media_items:
                entry["audio_file"] = media_items[0]["name"]
                entry["audio_sec"] = media_items[0]["duration_s"]
            messages.append(entry)
        for extra in media_items[1:]:
            messages.append({
                "role": "assistant",
                "text": _VOICE_PLACEHOLDER,
                "at": ts_now,
                "audio_file": extra["name"],
                "audio_sec": extra["duration_s"],
            })
        save_desktop_chat_history(home, day_str, messages)
        mod = _load_delivery_module(home)
        pacing_mult = mod.pacing_multiplier(home) if mod and hasattr(mod, "pacing_multiplier") else 1.0
        structured = mod.is_structured_text("\n".join(bubbles)) if mod and hasattr(mod, "is_structured_text") else False
        return {
            "type": "chat_reply",
            "day": day_str,
            "bubbles": bubbles,
            "media_audio_b64": [it["audio_b64"] for it in media_items],
            "media_audio_files": [{"name": it["name"], "duration_s": it["duration_s"]} for it in media_items],
            "messages": messages[-60:],
            "pacing_mult": pacing_mult,
            "structured": structured,
        }
    raise ValueError("unknown chat type")


def _try_load_growth_plugin(home):
    scripts_dir = str(home / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    if not (home / "scripts/peliane_learn.py").is_file() or not (home / "plugins/peliane-growth/__init__.py").is_file():
        return None
    try:
        from peliane_learn import load
        return load(home / "plugins/peliane-growth")
    except Exception:
        return None


def serve_daemon(home, plugin):
    """Persistent NDJSON-over-stdio loop (zero open TCP ports, eliminates Python cold-start)."""
    while True:
        raw = sys.stdin.buffer.readline(65536)
        if not raw:
            break
        line = raw.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
            if not isinstance(req, dict):
                raise ValueError("request must be an object")
            rtype = req.get("type")
            if rtype == "install_status":
                resp = {"type": "install_status", **(_installer.install_status(home) if _installer else {"needs_install": False})}
            elif rtype == "install_apply":
                if _installer is None:
                    resp = {"type": "install_applied", "ok": False, "error": "installer_unavailable"}
                else:
                    res = _installer.install_apply(req)
                    if res.get("ok") and res.get("home"):
                        home = Path(res["home"]).expanduser()
                        plugin = _try_load_growth_plugin(home)
                    resp = {"type": "install_applied", **res}
            elif plugin is None:
                resp = {
                    "type": "needs_setup",
                    "needs_install": True,
                    "install": _installer.install_status(home) if _installer else None,
                }
            elif rtype in ("chat_send", "chat_history"):
                resp = handle_chat_request(home, req)
            elif rtype == "chat_audio_load":
                resp = handle_chat_audio_load(home, req)
            elif rtype == "user_profile_save":
                payload = json.loads(req.get("profile_json") or "{}")
                saved = plugin.profile_card.save(home, payload, updated_by="user")
                resp = {"type": "user_profile_saved", "user_profile": saved, "notice": "用户资料卡已保存。"}
            elif rtype == "agent_profile_save":
                payload = json.loads(req.get("profile_json") or "{}")
                saved = plugin.agent_profile.save(home, payload, updated_by="user")
                resp = {"type": "agent_profile_saved", "agent_profile": saved, "notice": "角色档案与表达状态已保存。"}
            elif rtype == "agent_profile_reset":
                saved = plugin.agent_profile.reset_metrics(home)
                resp = {"type": "agent_profile_saved", "agent_profile": saved, "notice": "12 维表达状态已复位至默认基线。"}
            elif rtype == "agent_soul_ack":
                saved = plugin.agent_profile.ack_soul(home)
                resp = {"type": "agent_profile_saved", "agent_profile": saved, "notice": "已核对并同步 SOUL.md 内核指纹。"}
            elif rtype == "avatar_load":
                resp = load_avatar_vrm(home, req.get("name", ""))
            elif rtype == "vrma_load":
                resp = load_avatar_vrma(home, req.get("name", ""))
            elif rtype == "avatar_reveal_dir":
                resp = reveal_avatar_dir(home)
            elif rtype == "pet_poll":
                now_ts = time.time()
                snap = respond(home, plugin, {"scope": "个人", "action": "", "section": "all_v2"})
                whisper = pet_whisper_snapshot(home, snap.get("contact"), snap.get("agent_profile"), now_ts)
                resp = {
                    "type": "pet_poll",
                    "agent_profile": snap.get("agent_profile"),
                    "whisper": whisper,
                    "quiet": bool((snap.get("contact") or {}).get("quiet") or (snap.get("contact") or {}).get("muted")),
                }
            elif rtype == "pet_whisper_dismiss":
                resp = dismiss_pet_whisper(home, req.get("id", ""))
            elif rtype == "tts_speak":
                resp = handle_tts_speak(home, plugin, req)
            elif rtype == "pet_backchannel":
                resp = handle_pet_backchannel(home, req)
            else:
                resp = respond(home, plugin, req)
        except Exception:
            resp = {"error": "bridge_failed"}
        sys.stdout.buffer.write((json.dumps(resp, ensure_ascii=False) + "\n").encode("utf-8"))
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    os.umask(0o077)
    try:
        home = _installer.resolve_active_home() if _installer is not None else Path(
            os.environ.get("HERMES_HOME", str(Path.home() / ".hermes"))
        ).expanduser()
        plugin = _try_load_growth_plugin(home)
        if "--daemon" in sys.argv[1:]:
            serve_daemon(home, plugin)
        else:
            if plugin is None:
                print(json.dumps({"type": "needs_setup", "needs_install": True}))
            else:
                print(json.dumps(respond(home, plugin, json.loads(sys.stdin.buffer.read(4097)))))
    except Exception:
        sys.exit(1)
