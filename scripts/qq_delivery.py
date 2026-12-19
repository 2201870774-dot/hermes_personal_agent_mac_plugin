"""Apply a narrow patch to the local OneBot package, never to the Hermes application."""
from pathlib import Path
from layout import ROOT

HELPER = ROOT/"integrations/onebot/peliane_delivery.py"
DISPLAY = dict(tool_progress="off", show_reasoning=False, interim_assistant_messages=False,
               streaming=False, long_running_notifications=False, suppress_warning_notifications=True,
               busy_steer_ack_enabled=False, busy_ack_detail=False)


def patch(source):
    if "async def _peliane_send_one(" not in source:
        changes = [
            ("        self._chat_interim_overrides: Dict[str, bool] = {}",
             "        self._peliane_locks = {}\n        self._chat_interim_overrides: Dict[str, bool] = {}"),
            ("    async def send(\n", """    async def send(self, chat_id, content, reply_to=None, metadata=None):
        from .peliane_delivery import deliver
        return await deliver(self, chat_id, content, reply_to, metadata, SendResult)

    async def _peliane_send_one(
"""),
            ("_loop_enabled = self._chat_interim_overrides.get(chat_id, True)",
             '_loop_enabled = kind != "private" and self._chat_interim_overrides.get(chat_id, True)'),
            ("                self._text_image_threshold > 0",
             '                kind != "private" and self._text_image_threshold > 0'),
        ]
        for old, new in changes:
            if source.count(old) != 1:
                raise ValueError("OneBot adapter changed, review before applying")
            source = source.replace(old, new)
    if "dispatch_inbound(" not in source:
        inbound_old = "            await self.handle_message(event)"
        inbound_new = (
            "            from .peliane_delivery import dispatch_inbound\n"
            "            await dispatch_inbound(self, event)"
        )
        if source.count(inbound_old) != 1:
            raise ValueError("OneBot adapter inbound dispatch changed, review before applying")
        source = source.replace(inbound_old, inbound_new)
    compile(source, "adapter.py", "exec")
    return source


def install(home, apply=False):
    import json
    import os
    from datetime import datetime
    import yaml
    from hermes_cli.config import atomic_config_replace, validate_config_structure
    from restore import write
    os.umask(0o077)
    cfg = home/"config.yaml"
    base = home/"plugins"
    onebot = base/"onebot-platform"
    adapter = onebot/"adapter.py"
    edits = {onebot/HELPER.name: HELPER.read_bytes(),
             adapter: patch(adapter.read_text()).encode()}
    for name in ("__init__.py", "plugin.yaml"):
        relative = Path("deepseek-astra")/name
        edits[base/relative] = (ROOT/"plugins"/relative).read_bytes()
    original = {f:f.read_bytes() if f.exists() else None for f in [*edits,cfg]}
    if any(f.is_symlink() for f in original):
        raise ValueError("Linked file")
    conf = yaml.safe_load(original[cfg])
    conf["display"].setdefault("platforms",{}).setdefault("onebot",{}).update(DISPLAY)
    platform = conf["platforms"]["onebot"]
    platform["gateway_restart_notification"]=False
    platform.setdefault("extra",{})["text_image_threshold"]=0
    if validate_config_structure(conf):
        raise ValueError("Invalid configuration")
    if all(original[k]==v for k,v in edits.items()) and conf==yaml.safe_load(original[cfg]):
        return "Already active"
    if not apply:
        return "Preview OK"
    status=json.loads((home/"gateway_state.json").read_text())
    if status["active_agents"] or status.get("active_work"):
        raise RuntimeError("Gateway busy")
    saved=home/"backups"/datetime.now().strftime("qq-presentation-%Y%m%d-%H%M%S-%f")
    saved.mkdir(mode=0o700)
    for f,data in original.items():
        if data is not None:
            backup=saved/f.relative_to(home)
            backup.parent.mkdir(parents=True,exist_ok=True)
            write(backup,data)
    changed=[]
    try:
        for f,data in edits.items():
            if (f.read_bytes() if f.exists() else None)!=original[f]:
                raise RuntimeError("Concurrent plugin edit")
            if data!=original[f]:
                write(f,data)
                changed.append(f)
        if cfg.read_bytes()!=original[cfg]:
            raise RuntimeError("Concurrent settings edit")
        atomic_config_replace(cfg,conf)
        changed.append(cfg)
        if yaml.safe_load(cfg.read_bytes())!=conf:
            raise RuntimeError("Settings mismatch")
        return saved
    except Exception:
        for f in reversed(changed):
            if original[f] is None:
                f.unlink()
            else:
                write(f,original[f])
        raise


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("--apply",action="store_true")
    print(install(Path.home()/".hermes",parser.parse_args().apply))
