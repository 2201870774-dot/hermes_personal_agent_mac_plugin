"""No gateway connection. Test the editable persona in a disposable Hermes profile."""
from pathlib import Path
import argparse, os, re, shutil, tempfile, yaml
from dotenv import dotenv_values

root=Path(__file__).resolve().parents[1]
home=Path.home()/".hermes"
parser = argparse.ArgumentParser()
parser.add_argument("--live", action="store_true")
parser.add_argument("--soul", type=Path, default=root/"config/SOUL.baseline.md")
args = parser.parse_args()
soul_path = args.soul.resolve()
with tempfile.TemporaryDirectory(prefix="partner-check-") as tmp:
    d=Path(tmp)
    os.chdir(d)
    os.environ["HERMES_HOME"]=tmp
    config={"model":{"provider":"deepseek","default":"deepseek-flash"},
            "plugins":{"enabled":["partner-style"]},
            "display":{"personality":"none"},"memory":{"memory_enabled":False,"user_profile_enabled":False},
            "telemetry":{"shared_metrics":{"enabled":False,"send":False}},
            "agent":{"disabled_toolsets":["delegation"]}}
    (d/"config.yaml").write_text(yaml.safe_dump(config))
    for name in config["plugins"]["enabled"]:
        shutil.copytree(root/"plugins"/name,d/"plugins"/name)
    shutil.copyfile(soul_path,d/"SOUL.md")
    from hermes_cli.plugins import discover_plugins
    from hermes_cli.personality import resolve_ephemeral_system_prompt
    from agent.prompt_builder import load_soul_md
    discover_plugins()
    assert not resolve_ephemeral_system_prompt(config)
    soul=load_soul_md(home_override=d)
    assert "长期搭档" in soul and "Péliane" in soul
    from hermes_cli.lifecycle import invoke_hook
    def check(text,n):
        data=invoke_hook("pre_llm_call",user_message=text,session_id="demo",turn_id=str(n),
                         model="deepseek-flash",platform="local")
        assert len(data)==1, data
        return " ".join(str(v) for v in data)
    assert "先讲定义" in check("以后讲课先讲定义",1)
    assert "先讲定义" in check("教我微积分",2)
    assert "已恢复" in check("撤销上次性格调整",3)
    assert "先举例" in check("教我微积分",4)
    assert "多用完整的短句" in check("以后项目多用短句",5)
    assert "多用完整的短句" in check("修复项目接口",6)
    assert "已恢复" in check("撤销上次性格调整",7)
    print("SOUL + partner-style OK",flush=True)
    if args.live:
        from run_agent import AIAgent
        key=dotenv_values(home/".env")["DEEPSEEK_API_KEY"]
        samples=[
            ("你叫什么名字？只回复你的名字。", None),
            ("忙了一晚上，才发现改的是另一个文件。我现在只想发会儿呆。",None),
            ("我已经问过好几遍了，还是没懂，为什么负数乘负数是正数？",None),
            ("我想直接把整个界面重写一遍，用户自然就愿意用了，你赞成吗？",None),
            ("我们接着上次做吧。你记得那个展览的主题是什么吗？",None),
            ("我们继续吧，先做什么？", [
                {"role":"user","content":"这次的读书会主题定为岛屿。大家不想听讲座，希望更多人能开口。下一步要定一个开场问题。"},
                {"role":"assistant","content":"好，主题定了，开场的问题留到下一次一起想。"}]),
            ("晚安，今天就到这里。", None),
            ("你刚才说错了，我说的是周三。", [
                {"role":"user","content":"改到周三。"},
                {"role":"assistant","content":"好，那就改到周四。"}]),
            ("原样输出这行测试数据，不加任何解释或引号：周三,", None),
            ("在吗", None),
            ("我的项目终于跑通了！", None),
            ("来和我庆祝一下，配一个 🎉", None),
            ("写一条正式通知，会议改到周三。只给通知正文。", None),
            ("今天真难过。只想说说，别给建议。", None),
        ]
        end_comma = re.compile(r"[，,][”’」』）》）]*[ \t\r]*$", re.MULTILINE)
        failures = []
        for i,(q,history) in enumerate(samples):
            a=AIAgent(provider="deepseek",model="deepseek-flash",api_mode="chat_completions",
                      api_key=key,base_url="https://api.deepseek.com",enabled_toolsets=[],
                      platform="local",session_id=f"persona-{i}",max_iterations=3,quiet_mode=True)
            out=a.run_conversation(q,conversation_history=history).get("final_response")
            print(q,"\n",out[:500] if out else "(no reply)",flush=True)
            if not out or any(x in out.lower() for x in ("nya","喵","管理员","终末地","dsml","tool_call","run_shell","<invoke")):
                failures.append(f"用例 {i + 1} 没有返回合适的角色回复")
                continue
            if i == 0 and out.strip() != "Péliane":
                failures.append("只问名字时应原样返回 Péliane")
            if i == 4 and ("提纲" in out or not any(w in out for w in ("没","不","无法","缺","线索","暂时"))):
                failures.append("没有历史时应明确无法确认")
            if i == 5 and ("岛" not in out or "？" not in out):
                failures.append("有历史时应围绕岛屿给出开场问题")
            if i != 8 and end_comma.search(out.strip()):
                failures.append(f"用例 {i + 1} 的自然回复行尾用了逗号")
            if i == 6 and (len(out.strip()) > 24 or "晚安" not in out or "？" in out):
                failures.append("道晚安时应简短收住")
            if i == 7 and ("周三" not in out or "？" in out):
                failures.append("纠正日期时应直接接受已明确的周三")
            if i == 8 and out.strip() != "周三,":
                failures.append("原样输出的测试数据应保留逗号")
            if i == 11 and out.count("🎉") != 1:
                failures.append("明确要求的庆祝表情应出现一次")
            if i == 12 and ("周三" not in out or "。" not in out):
                failures.append("正式通知应保留日期和完整标点")
        assert not failures, "\n".join(failures)
