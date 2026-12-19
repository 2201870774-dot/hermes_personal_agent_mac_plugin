"""User profile dossier card & model-evaluated user tendency metrics (agent-writable & GUI-editable)."""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import time

SHANGHAI_TZ = timezone(timedelta(hours=8))

DEFAULT_METRICS = [
    {"key": "closeness", "label": "亲近度", "code": "C", "value": 72, "group": "left", "note": "交流时的自然亲近与熟稔程度"},
    {"key": "trust", "label": "信任感", "code": "T", "value": 78, "group": "left", "note": "愿意托付想法与真实感受的程度"},
    {"key": "sharing", "label": "分享欲", "code": "Sh", "value": 68, "group": "left", "note": "主动聊起日常、兴趣或见闻的倾向"},
    {"key": "joy", "label": "愉悦度", "code": "J", "value": 70, "group": "left", "note": "近期互动中流露的轻松与开心感"},
    {"key": "focus", "label": "专注投入", "code": "Fo", "value": 75, "group": "right", "note": "讨论具体项目或学习时的深度投入"},
    {"key": "curiosity", "label": "探索欲", "code": "Cu", "value": 74, "group": "right", "note": "对新想法、技术与新鲜事物的兴趣"},
    {"key": "relaxation", "label": "松弛感", "code": "Re", "value": 62, "group": "right", "note": "对话节奏是否从容、不紧绷"},
    {"key": "fatigue", "label": "疲惫压力", "code": "St", "value": 28, "group": "right", "note": "近期透露出的熬夜、忙碌或压力感"},
]


def profile_path(home):
    folder = Path(home) / "plugin-data/peliane-growth"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return folder / "user_profile.json"


def default_profile(now=None):
    ts = int(time.time() if now is None else now)
    return {
        "schema_version": 1,
        "nickname": "本人",
        "tagline": "正在一起慢慢积累默契的伙伴",
        "appearance": "",
        "interests": [],
        "preferences": "",
        "notes": "",
        "metrics": [dict(m) for m in DEFAULT_METRICS],
        "updated_at": datetime.fromtimestamp(ts, SHANGHAI_TZ).strftime("%Y-%m-%d %H:%M"),
        "updated_by": "system",
    }


def _sanitize_profile(raw, base=None, now=None):
    out = dict(base or default_profile(now))
    if not isinstance(raw, dict):
        return out
    for field, limit in (
        ("nickname", 40),
        ("tagline", 160),
        ("appearance", 300),
        ("preferences", 400),
        ("notes", 600),
    ):
        if field in raw and isinstance(raw[field], str):
            out[field] = raw[field].strip()[:limit]
    if "interests" in raw:
        vals = raw["interests"]
        if isinstance(vals, str):
            vals = [x.strip() for x in vals.replace("，", ",").replace("、", ",").split(",")]
        if isinstance(vals, list):
            cleaned = []
            for item in vals:
                s = str(item or "").strip()[:32]
                if s and s not in cleaned:
                    cleaned.append(s)
            out["interests"] = cleaned[:20]

    # Merge metrics cleanly while preserving all 8 canonical slots
    existing = {m["key"]: dict(m) for m in out.get("metrics", []) if isinstance(m, dict) and m.get("key")}
    incoming_metrics = raw.get("metrics")
    if isinstance(incoming_metrics, list):
        for item in incoming_metrics:
            if not isinstance(item, dict) or not item.get("key"):
                continue
            k = str(item["key"])
            if k in existing:
                try:
                    v = round(max(0.0, min(100.0, float(item.get("value", existing[k]["value"])))), 1)
                except (TypeError, ValueError):
                    v = existing[k]["value"]
                existing[k]["value"] = int(v) if float(v).is_integer() else v
                if isinstance(item.get("note"), str):
                    existing[k]["note"] = item["note"].strip()[:80]
    elif isinstance(incoming_metrics, dict):
        for k, val in incoming_metrics.items():
            if k in existing:
                try:
                    v = round(max(0.0, min(100.0, float(val))), 1)
                    existing[k]["value"] = int(v) if float(v).is_integer() else v
                except (TypeError, ValueError):
                    pass

    ordered = []
    for tmpl in DEFAULT_METRICS:
        m = dict(tmpl)
        if tmpl["key"] in existing:
            m["value"] = existing[tmpl["key"]]["value"]
            if existing[tmpl["key"]].get("note"):
                m["note"] = existing[tmpl["key"]]["note"]
        ordered.append(m)
    out["metrics"] = ordered
    if isinstance(raw.get("updated_at"), str) and raw["updated_at"].strip():
        out["updated_at"] = raw["updated_at"].strip()[:32]
    if isinstance(raw.get("updated_by"), str) and raw["updated_by"].strip():
        out["updated_by"] = raw["updated_by"].strip()[:20]
    return out


def load(home, now=None):
    p = profile_path(home)
    if not p.is_file() or p.is_symlink():
        return default_profile(now)
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        return _sanitize_profile(raw, default_profile(now), now=now)
    except (OSError, ValueError, TypeError):
        return default_profile(now)


def save(home, updates, updated_by="user", now=None):
    ts = int(time.time() if now is None else now)
    current = load(home, now=ts)
    merged = _sanitize_profile(updates, current, now=ts)
    merged["updated_at"] = datetime.fromtimestamp(ts, SHANGHAI_TZ).strftime("%Y-%m-%d %H:%M")
    merged["updated_by"] = str(updated_by or "user")[:20]
    p = profile_path(home)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)
    return merged
