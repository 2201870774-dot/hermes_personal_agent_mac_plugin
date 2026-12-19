"""Agent dynamic character dossier & 12-dimension (6 positive / 6 tension) round-character expression state."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import time

SHANGHAI_TZ = timezone(timedelta(hours=8))
NEG_HALF_LIFE_HOURS = 4.0

# Left 6: Positive expression & companion drive (first 4 are core baselines from peliane-growth)
# Right 6: Round-character tension / negative dimensions (low baseline, fast decay, task-mode muted)
DEFAULT_METRICS = [
    {"key": "active", "label": "活跃", "code": "A", "group": "pos", "core": True, "base": 55, "value": 55, "limits": [30, 85], "note": "互动节奏与主动呼应度"},
    {"key": "warm", "label": "亲切", "code": "W", "group": "pos", "core": True, "base": 75, "value": 75, "limits": [50, 95], "note": "语气温和度与亲近感"},
    {"key": "patient", "label": "耐心", "code": "P", "group": "pos", "core": True, "base": 95, "value": 95, "limits": [70, 100], "note": "循序渐进、不急躁的包容度"},
    {"key": "focused", "label": "专注", "code": "F", "group": "pos", "core": True, "base": 80, "value": 80, "limits": [55, 98], "note": "讨论问题与做事时的投入度"},
    {"key": "curiosity", "label": "好奇心", "code": "Cu", "group": "pos", "core": False, "base": 65, "value": 65, "limits": [20, 100], "note": "对新话题、想法与阅读探索的兴致（多用小观察、联想或轻猜测表达，而非多提问）"},
    {"key": "sharing", "label": "分享欲", "code": "Sh", "group": "pos", "core": False, "base": 60, "value": 60, "limits": [15, 100], "note": "主动聊见闻与灵感的冲动（以分享视角和细节为主，不靠追问延展话题）"},
    {"key": "sleepy", "label": "倦意", "code": "Sl", "group": "neg", "core": False, "base": 15, "value": 15, "limits": [0, 90], "note": "深夜或长时陪伴后的自然犯困与慢节奏"},
    {"key": "stubborn", "label": "较真", "code": "St", "group": "neg", "core": False, "base": 20, "value": 20, "limits": [0, 85], "note": "遇到逻辑漏洞或观点分歧时的小执拗"},
    {"key": "down", "label": "低落", "code": "S", "group": "neg", "core": False, "base": 10, "value": 10, "limits": [0, 80], "note": "沉重话题或被忽略时的轻微情绪下沉"},
    {"key": "anxious", "label": "顾虑", "code": "Ax", "group": "neg", "core": False, "base": 15, "value": 15, "limits": [0, 80], "note": "对风险、未验证信息或熬夜过劳的担忧"},
    {"key": "irked", "label": "小不满 / 无奈", "code": "Ir", "group": "neg", "core": False, "base": 8, "value": 8, "limits": [0, 70], "note": "克制吐槽与轻微无奈（不发火、不刻薄）"},
    {"key": "indulgent", "label": "享乐欲", "code": "In", "group": "neg", "core": False, "base": 22, "value": 22, "limits": [0, 85], "note": "想摸鱼、贪轻松、惦记好玩好吃的生活感"},
]

DEFAULT_TRAITS = {
    "自我介绍": "我喜欢把事情弄明白，也喜欢发现你看问题时独有的角度。你只给我半句话，我们也可以从那里开始。",
    "表达与协作": "闲聊时自然温和，重在接住细节与留白，不把提问当成礼貌收尾；好奇与分享多用联想和小观察表达。讲题时从你已经懂的地方开始；做项目时先说结果，再说值得注意的变化和风险。",
    "判断与记忆": "有不同意见时，我会说明理由。我愿意记住你明确说过的偏好和边界，也会以你最近的更正为准。",
}


def profile_path(home):
    folder = Path(home) / "plugin-data/peliane-growth"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return folder / "agent_profile.json"


def _soul_sha256(home):
    soul = Path(home) / "SOUL.md"
    if soul.is_symlink() or not soul.is_file() or soul.stat().st_size > 262144:
        return ""
    try:
        return hashlib.sha256(soul.read_bytes()).hexdigest()
    except OSError:
        return ""


def default_profile(home=None, now=None):
    ts = int(time.time() if now is None else now)
    soul_hash = _soul_sha256(home) if home is not None else ""
    return {
        "schema_version": 2,
        "display_name": "Péliane",
        "role_title": "私人助手与长期思考搭档",
        "summary": "我是 Péliane，你的私人助手，也是和你一起思考、做事的长期搭档。",
        "current_thought": "安静待机中，随时可以接着上次的话题聊。",
        "recent_focus": ["记忆与图谱", "阅读与观点"],
        "self_note": "日常闲聊保持自然温和，工作排障时负面张力自动退让、先给结论。",
        "traits": dict(DEFAULT_TRAITS),
        "metrics": [dict(m) for m in DEFAULT_METRICS],
        "reviewed_soul_sha256": soul_hash,
        "metrics_ts": ts,
        "updated_at": datetime.fromtimestamp(ts, SHANGHAI_TZ).strftime("%Y-%m-%d %H:%M"),
        "updated_by": "system",
    }


def _apply_decay(metrics, saved_ts, now_ts):
    elapsed_hours = max(0.0, (float(now_ts) - float(saved_ts or now_ts)) / 3600.0)
    if elapsed_hours <= 0.05:
        return metrics
    factor = math.pow(0.5, elapsed_hours / NEG_HALF_LIFE_HOURS)
    out = []
    for m in metrics:
        item = dict(m)
        if not item.get("core"):
            base = float(item.get("base", 15))
            cur = float(item.get("value", base))
            decayed = base + (cur - base) * factor
            v = round(decayed, 1)
            item["value"] = int(v) if float(v).is_integer() else v
        out.append(item)
    return out


def _sanitize(raw, base, now_ts):
    out = dict(base)
    if not isinstance(raw, dict):
        return out
    for field, limit in (
        ("display_name", 40),
        ("role_title", 60),
        ("summary", 240),
        ("current_thought", 200),
        ("self_note", 300),
    ):
        if field in raw and isinstance(raw[field], str):
            out[field] = raw[field].strip()[:limit]
    if "recent_focus" in raw:
        vals = raw["recent_focus"]
        if isinstance(vals, str):
            vals = [x.strip() for x in vals.replace("，", ",").replace("、", ",").split(",")]
        if isinstance(vals, list):
            cleaned = []
            for item in vals:
                s = str(item or "").strip()[:32]
                if s and s not in cleaned:
                    cleaned.append(s)
            out["recent_focus"] = cleaned[:12]
    if isinstance(raw.get("traits"), dict):
        traits = {}
        for k, v in raw["traits"].items():
            ks, vs = str(k or "").strip()[:24], str(v or "").strip()[:280]
            if ks and vs:
                traits[ks] = vs
            if len(traits) >= 6:
                break
        if traits:
            out["traits"] = traits
    if isinstance(raw.get("reviewed_soul_sha256"), str):
        out["reviewed_soul_sha256"] = raw["reviewed_soul_sha256"].strip()[:64]

    existing = {m["key"]: dict(m) for m in out.get("metrics", []) if isinstance(m, dict) and m.get("key")}
    incoming = raw.get("metrics")
    if isinstance(incoming, list):
        for item in incoming:
            if not isinstance(item, dict) or not item.get("key"):
                continue
            k = str(item["key"])
            if k in existing:
                lo, hi = existing[k].get("limits", [0, 100])
                try:
                    v = round(max(float(lo), min(float(hi), float(item.get("value", existing[k]["value"])))), 1)
                    existing[k]["value"] = int(v) if float(v).is_integer() else v
                except (TypeError, ValueError):
                    pass
    elif isinstance(incoming, dict):
        for k, val in incoming.items():
            if k in existing:
                lo, hi = existing[k].get("limits", [0, 100])
                try:
                    v = round(max(float(lo), min(float(hi), float(val))), 1)
                    existing[k]["value"] = int(v) if float(v).is_integer() else v
                except (TypeError, ValueError):
                    pass

    ordered = []
    for tmpl in DEFAULT_METRICS:
        m = dict(tmpl)
        if tmpl["key"] in existing:
            m["value"] = existing[tmpl["key"]]["value"]
        ordered.append(m)
    out["metrics"] = ordered
    if isinstance(raw.get("metrics_ts"), (int, float)):
        out["metrics_ts"] = int(raw["metrics_ts"])
    if isinstance(raw.get("updated_at"), str) and raw["updated_at"].strip():
        out["updated_at"] = raw["updated_at"].strip()[:32]
    if isinstance(raw.get("updated_by"), str) and raw["updated_by"].strip():
        out["updated_by"] = raw["updated_by"].strip()[:20]
    return out


def load(home, core_mood=None, now=None):
    now_ts = int(time.time() if now is None else now)
    base = default_profile(home, now=now_ts)
    p = profile_path(home)
    if p.is_file() and not p.is_symlink():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            prof = _sanitize(raw, base, now_ts)
            prof["metrics"] = _apply_decay(prof["metrics"], prof.get("metrics_ts", now_ts), now_ts)
        except (OSError, ValueError, TypeError):
            prof = base
    else:
        prof = base

    # Sync live 4 core expression baselines from growth.db if not manually overridden recently
    if core_mood and len(core_mood) == 4 and prof.get("updated_by") == "system":
        core_keys = ("active", "warm", "patient", "focused")
        for m in prof["metrics"]:
            if m["key"] in core_keys:
                m["value"] = core_mood[core_keys.index(m["key"])]

    cur_hash = _soul_sha256(home)
    if not cur_hash:
        prof["soul_status"] = "unavailable"
    elif prof.get("reviewed_soul_sha256") == cur_hash:
        prof["soul_status"] = "verified"
    else:
        prof["soul_status"] = "changed"
    return prof


def _write_atomic(home, prof):
    p = profile_path(home)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(prof, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)
    return prof


def save(home, updates, updated_by="user", now=None):
    now_ts = int(time.time() if now is None else now)
    current = load(home, now=now_ts)
    merged = _sanitize(updates, current, now_ts)
    merged["metrics_ts"] = now_ts
    merged["updated_at"] = datetime.fromtimestamp(now_ts, SHANGHAI_TZ).strftime("%Y-%m-%d %H:%M")
    merged["updated_by"] = str(updated_by or "user")[:20]
    _write_atomic(home, merged)
    return load(home, now=now_ts)


def reset_metrics(home, now=None):
    now_ts = int(time.time() if now is None else now)
    current = load(home, now=now_ts)
    current["metrics"] = [dict(m) for m in DEFAULT_METRICS]
    current["metrics_ts"] = now_ts
    current["updated_at"] = datetime.fromtimestamp(now_ts, SHANGHAI_TZ).strftime("%Y-%m-%d %H:%M")
    current["updated_by"] = "user"
    _write_atomic(home, current)
    return load(home, now=now_ts)


def ack_soul(home, now=None):
    now_ts = int(time.time() if now is None else now)
    current = load(home, now=now_ts)
    cur_hash = _soul_sha256(home)
    if cur_hash:
        current["reviewed_soul_sha256"] = cur_hash
    current["updated_at"] = datetime.fromtimestamp(now_ts, SHANGHAI_TZ).strftime("%Y-%m-%d %H:%M")
    current["updated_by"] = "user"
    _write_atomic(home, current)
    return load(home, now=now_ts)
