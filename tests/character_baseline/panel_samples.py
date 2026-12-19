"""Extend frozen public examples with a display-only profile, never load a live home."""
from pathlib import Path
import json
import sys
from dashboard.bridge import character, profile_config, scoped_contact
from fixtures import c, T

dest = Path(sys.argv[1])
dest.mkdir(exist_ok=True)
card = profile_config(Path("config/character.json"))
profile = dict(status="verified", version=card["character_version"], summary=card["summary"],
               traits=card["optional_traits"], avatar_asset="monogram")
for name in ("empty", "paused", "legacy", "project", "trial", "share", "recall", "partial", "normal"):
    base = name if name in ("empty", "paused") else "normal"
    data = json.loads((Path(__file__).parent / "frozen" / (base + ".json")).read_text())
    if name == "trial":
        data["trials"] = [dict(start=T-3600, until=T+3600, first=5, last=9, task="教学", method="先举例")]
        data["goals"] = [dict(id=3, seed=1, opened="2026-12-14", due="2026-12-19",
                              reason="比较负载差异", state="跟进中", articles=[1], versions=[])]
    if name != "legacy":
        sc = "name:example" if name == "project" else "personal"
        data["character"] = character(data, c, sc, "示例项目", T, profile)
        data["character"]["runtime"] = dict(feishu="configured", qq="fresh", contact="ready")
    if name in ("share", "recall", "project"):
        kind = "阅读" if name == "share" else "回顾"
        if name == "recall":
            data["evidence"] = [dict(id=1, task="教学", method="举例", at=T-200, outcome="肯定")]
        item = dict(kind=kind, refs=[1], body="示例候选内容", details="示例依据")
        data["contact"]["sharing"] = item.copy()
        data["contact"]["history"] = [dict(item, id=1, time="12:00", status="preview", source="local")]
        scoped_contact(data["contact"], data, name != "project")
    if name == "partial":
        data.update(community=None, portrait=None, contact=None)
        data["character"]["runtime"].update(qq="stale", contact="unbound")
    (dest / (name+".json")).write_text(json.dumps(data))
