"""Offline replay. Give an empty output directory, never a Hermes profile."""
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import json
import sys
import yaml
from dashboard.bridge import respond
from layout import PLUGINS
from peliane_learn import load
from peliane_tick import load as contact

T = 1797307200
g = load(PLUGINS / "peliane-growth")
style = load(PLUGINS / "partner-style")
c = g.core
owner = c.digest("synthetic-owner")
cases = {
    "闲聊": ["哈哈，这个有趣", "谢谢", "我有点累了", "同事说他累了", "我不累", "先听我说"],
    "教学": ["为什么", "教我推导这个公式", "举例说明", "怎么理解递归", "这次先讲定义", "讲得好"],
    "纠错": ["没懂", "理解错了", "这里算错了", "再解释一次", "不对，换个例子", "他说‘你说错了’"],
    "项目": ["项目进展如何", "修复代码", "部署前先检查", "只报告结果", "验收通过", "【甲】这个项目怎么实现"],
    "安静": ["想休息", "别追问", "先不聊了", "安静一会儿", "今天不想说话", "不用回复"],
}


@contextmanager
def profile():
    with TemporaryDirectory() as tmp:
        h = Path(tmp)
        (h / "plugins").mkdir()
        for p in PLUGINS.iterdir():
            if p.is_dir():
                (h / "plugins" / p.name).symlink_to(p)
        for name in ("mood-engine", "dreamer"):
            (h / "plugins" / name).symlink_to(Path.home() / ".hermes/plugins" / name)
        entries = {k: {"settings": {"qq_owner_hash": owner}} for k in
                   ("peliane-growth", "partner-style", "peliane-memory", "peliane-contact")}
        (h / "config.yaml").write_text(yaml.safe_dump({"plugins": {"entries": entries, "enabled": list(entries)}}))
        with c.dbopen(h) as db:
            c.setflag(db, "owner", owner)
        yield h


def hook(plugin, home, cwd="", feishu=None):
    hooks, store = {}, {}
    config = {"qq_owner_hash": owner}
    if feishu:
        config["feishu_owner_hash"] = c.digest(feishu)
    ctx = SimpleNamespace(register_hook=hooks.__setitem__, session_cwd=lambda: cwd,
                          session_source=lambda: "desktop", turn_origin=lambda: "",
                          fork_origin=lambda: "", in_delegated_child=lambda: False,
                          get_config=config.get,
                          state=SimpleNamespace(data_dir=home / "plugin-data/test",
                                                get=store.get, set=store.__setitem__))
    plugin.register(ctx)
    return hooks["pre_llm_call"]


def replay():
    rows = []
    for group, inputs in cases.items():
        for text in inputs:
            with profile() as h, patch("time.time", return_value=T):
                args = dict(session_id="fixture", turn_id="1", platform="desktop", user_message=text)
                a, b = hook(style, h)(**args), hook(g, h)(**args)
                sc, message = c.scope(text, "")
                with c.dbopen(h) as db:
                    tags = [r[0] for r in db.execute("SELECT tag FROM signals WHERE scope=?", (sc,))]
                    rows.append(dict(group=group, text=text, mode=g._tone.decide(message), tags=tags,
                                     mood=c.mood(db, sc, T), style=a, growth=b))
    return rows


def snapshots():
    with profile() as h, patch("time.time", return_value=T):
        d = contact(h)
        with d.connect(h) as db, db:
            d.setv(db, owner=owner, mode="preview", start=T-3600, until=T+86400,
                   water=T-3600, floor=T-3600, account="mock", seq=0, mail=False, social=True)
        def read():
            return respond(h, g, dict(scope="个人", action=""))
        yield "empty", read()
        with c.dbopen(h) as db:
            for i, text in enumerate(("为什么", "项目进展如何", "讲得好")):
                c.observe(h, db, "personal", text, str(i), T-3600*(3-i))
            db.execute("INSERT INTO reading(day,topic,title,url,summary,question) VALUES(?,?,?,?,?,?)",
                       (c.day(T), "能源", "储能实验（演示）", "https://example.org/demo",
                        "不同工况下的实验结果有差异。", "哪些工况适合储能？"))
        normal = read()
        assert normal["contact"] and normal["community"] and normal["signals"]
        yield "normal", normal
        with c.dbopen(h) as db:
            c.setflag(db, "pause", "1")
        yield "paused", read()
        (h / "config.yaml").write_text("plugins: {}")
        try:
            read()
        except PermissionError:
            yield "invalid", None  # Swift passes an empty payload on bridge failure
        else:
            raise AssertionError("Invalid binding accepted")


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for name, data in [("replay", replay()), *snapshots()]:
        if isinstance(data, dict):
            data.pop("character", None)  # reproduce only the original frozen wire fields
        with (out / (name + ".json")).open("x") as f:
            json.dump(data, f, indent=2, ensure_ascii=False, sort_keys=True)
