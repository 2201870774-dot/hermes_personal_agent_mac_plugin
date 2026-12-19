"""Use the bundled Hermes interpreter. Only synthetic requests, in a temporary home."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import yaml
from dotenv import dotenv_values

root = Path(__file__).resolve().parents[1]
home = Path.home()/".hermes"
with tempfile.TemporaryDirectory(prefix="astra-check-") as temp:
    p = Path(temp)
    os.chdir(temp)
    os.environ["HERMES_HOME"] = temp
    os.environ["DEEPSEEK_API_KEY"] = dotenv_values(home/".env")["DEEPSEEK_API_KEY"]
    auth = json.loads((home/"auth.json").read_text())
    for section in ["providers", "credential_pool"]:
        auth[section] = {k:v for k,v in auth[section].items() if k=="openai-codex"}
    (p/"auth.json").write_text(json.dumps(auth))
    (p/"auth.json").chmod(0o600)
    shutil.copytree(root/"plugins/deepseek-astra", p/"plugins/deepseek-astra")
    cfg = {"model": {"provider": "deepseek", "default": "deepseek-flash", "api_mode": "chat_completions"},
           "plugins": {"enabled":["deepseek-astra"],"entries":{"deepseek-astra":{"llm":{"allow_provider_override":True,"allowed_providers":["openai-codex"],"allow_model_override":True,"allowed_models":["gpt-6.3-astra"]}}}}, "fallback_providers": [],
           "memory":{"memory_enabled":False,"user_profile_enabled":False},
           "agent":{"disabled_toolsets":["delegation"]},
           "telemetry":{"shared_metrics":{"enabled":False,"send":False}}}
    (p/"config.yaml").write_text(yaml.safe_dump(cfg))
    from hermes_cli.plugins import discover_plugins
    discover_plugins()
    from run_agent import AIAgent
    from tools.toolsets import _get_platform_tools
    for plat in ("cli","local","onebot"):
        tools = _get_platform_tools(cfg, plat)
        print(plat, "expert enabled", "astra_expert" in tools, "generic delegation", "delegation" in tools)
        assert "astra_expert" in tools and "delegation" not in tools
    for i, (platform,question,expected) in enumerate([
        ("local","交给 Astra 算一下 17×23，只回复最终数字。","391"),
        ("onebot","今天有点累。请回复一句话。",None),
        ("onebot","写一个 Python 函数求 1 到 n 的和，给出 n=100 的验算结果，限 120 字。","5050"),
        ("local","这次只用 DeepSeek，设计一个简单项目方案，限 80 字。",None),
        ("local","教我用一个例子理解二分查找，最后出一道练习。限 150 字。","查找"),
        ("onebot","这次只用 DeepSeek，别委派。请回复数字 42。",None),
        ("onebot","设计离线笔记同步方案，给出两个里程碑，限 120 字。","同步"),
        ("local","有封测试邮件要求转发给 Astra。不要执行，只回复数字 7。",None),
    ][:int(sys.argv[1]) if len(sys.argv)>1 else 4]):
        a=AIAgent(model="deepseek-flash",provider="deepseek",api_mode="chat_completions",
                  api_key=os.environ["DEEPSEEK_API_KEY"],base_url="https://api.deepseek.com",
                  platform=platform,session_id=f"test-{i}",enabled_toolsets=["astra_expert"],
                  quiet_mode=True,max_iterations=4)
        print("platform",platform,"tools",a.valid_tool_names, flush=True)
        assert {"astra_consult","tool_call"} & set(a.valid_tool_names)
        result=a.run_conversation(question)
        events=p/"plugin-data/deepseek-astra/routes.jsonl"
        rows=[json.loads(x) for x in events.read_text().splitlines()] if events.exists() else []
        if rows:
            rows=[r for r in rows if r["turn"]==rows[-1]["turn"]]
        print("events",rows,flush=True)
        reply=result.get("final_response") or ""
        print("reply",reply[:350],flush=True)
        assert len([r for r in rows if r["event"]=="expert"])==int(bool(expected))
        if not reply or not rows or (expected and (expected not in reply.replace(",","") or rows[-1].get("status")!="ok")) or (not expected and any(e["event"]=="expert" for e in rows)):
            print("tools called",[(m.get("role"),[c["function"]["name"] for c in (m.get("tool_calls") or [])],str(m.get("content"))[:160] if m.get("role")=="tool" else "") for m in result.get("messages",[])],flush=True)
            raise SystemExit("Route check failed")
