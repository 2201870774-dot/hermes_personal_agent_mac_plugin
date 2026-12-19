"""Disposable profile, synthetic sessions, real Hermes plugin registry and request middleware."""
from pathlib import Path
from hashlib import sha256
import os,sys,tempfile,shutil,yaml,json

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"scripts"))
from phase3 import plan
home=Path.home()/".hermes"
with tempfile.TemporaryDirectory(prefix="peliane-check-") as tmp:
    d=Path(tmp)
    os.chdir(d)
    os.environ["HERMES_HOME"]=tmp
    config=plan({"model":{"provider":"deepseek","default":"deepseek-flash"},
            "plugins":{"enabled":["deepseek-astra","partner-style"]},
            "display":{"personality":"none"},
            "telemetry":{"shared_metrics":{"enabled":False,"send":False}},
            "agent":{"disabled_toolsets":["delegation"]}},sha256(b"alice").hexdigest())
    (d/"config.yaml").write_text(yaml.safe_dump(config))
    for name in config["plugins"]["enabled"]:
        shutil.copytree(root/"plugins"/name,d/"plugins"/name)
    shutil.copyfile(root/"config/SOUL.baseline.md",d/"SOUL.md")
    from hermes_cli.plugins import discover_plugins
    discover_plugins()
    from hermes_cli.lifecycle import invoke_hook
    from hermes_cli.middleware import apply_llm_request_middleware
    def check(text,n,sender="",group=False):
        if sender:
            invoke_hook("post_gateway_admission",platform="onebot",text=text,message_id=str(n),
                source={"chat_type":"group" if group else "dm","user_id":sender,"chat_id":"private:"+sender})
        ctx=dict(session_id="demo"+str(n),turn_id=str(n),model="deepseek-flash",
                 platform="onebot" if sender else "local",sender_id=sender)
        data=invoke_hook("pre_llm_call",user_message=text,**ctx)
        req={"messages":[{"role":"user","content":text}]}
        wire=apply_llm_request_middleware(req,provider="deepseek",**ctx).payload
        assert req["messages"][0]["content"]==text
        invoke_hook("post_llm_call",**ctx)
        return str(data)+str(wire)
    out=check("【星图】记住：展览主题=冬日飞鸟",1)
    assert "已记下" in out,out
    assert "冬日飞鸟" in check("【星图】上次展览主题是什么？",2,"alice")
    assert "冬日飞鸟" not in check("【星图】上次展览主题是什么？",3,"bob")
    assert "冬日飞鸟" not in check("【星图】上次展览主题是什么？",4,"alice",True)
    assert "已更正" in check("【星图】更正：展览主题=北方岛屿",5,"alice")
    assert "北方岛屿" in check("【星图】展览主题是什么？",6)
    assert "已停止" in check("【星图】忘掉展览主题",7)
    assert "北方岛屿" not in check("【星图】上次展览主题是什么？",8,"alice")
    assert "先讲定义" in check("以后讲课先讲定义",9)
    assert "先讲定义" in check("教我导数",10,"alice")
    assert "先讲定义" not in check("教我导数",11,"bob")
    assert "先讲定义" not in check("教我导数",12,"alice",True)
    print("Hermes hooks, request middleware, owner binding, corrections, forgetting, style OK",flush=True)
    if "--live" in sys.argv:
        from run_agent import AIAgent
        from dotenv import dotenv_values
        key=dotenv_values(home/".env")["DEEPSEEK_API_KEY"]
        def ask(i,text):
            a=AIAgent(provider="deepseek",model="deepseek-flash",api_mode="chat_completions",
                api_key=key,base_url="https://api.deepseek.com",enabled_toolsets=[],platform="local",
                session_id=f"demo-live-{i}",max_iterations=3,quiet_mode=True)
            assert a.context_compressor.context_length == 1_000_000
            assert a.context_compressor.threshold_tokens > 32768
            out=a.run_conversation(text).get("final_response") or ""
            print(i,out[:160],flush=True)
            return out
        assert "已记下" in ask(1,"【书展】记住：展览主题=南极信箱")
        assert "南极信箱" in ask(2,"【书展】上次的展览主题是什么？只说主题。")
        assert "停止" in ask(3,"【书展】忘掉展览主题")
        assert "南极信箱" not in ask(4,"【书展】还记得展览主题吗？无法确认请直接说不知道。")
