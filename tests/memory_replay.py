"""Offline deterministic 20-turn comparison. No API traffic or production conversation data."""
import os,json,sys,tempfile,shutil,yaml,statistics
from pathlib import Path
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"scripts"))
from phase3 import plan
import re
with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    os.environ["HERMES_HOME"]=tmp
    os.chdir(d)
    config=plan({"model":yaml.safe_load((root/"config/phase1.yaml").read_text())["model"],
        "plugins":{"enabled":["deepseek-astra","partner-style"]},"display":{"personality":"none"},
        "telemetry":{"shared_metrics":{"enabled":False,"send":False}},
        "agent":{"disabled_toolsets":["delegation"]}},"")
    (d/"config.yaml").write_text(yaml.safe_dump(config))
    for name in config["plugins"]["enabled"]:
        shutil.copytree(root/"plugins"/name,d/"plugins"/name)
    shutil.copyfile(root/"config/SOUL.baseline.md",d/"SOUL.md")
    from run_agent import AIAgent
    from agent.context_compressor import ContextCompressor,estimate_messages_tokens_rough as size,estimate_tokens_rough
    from hermes_cli.config import load_config
    from tools.toolsets import _get_platform_tools
    a=AIAgent(provider="deepseek",model="deepseek-flash",api_mode="chat_completions",
        api_key="offline",base_url="https://api.deepseek.com",platform="local",
        enabled_toolsets=list(_get_platform_tools(load_config(),"cli")),session_id="synthetic",
        disabled_toolsets=config["agent"]["disabled_toolsets"],quiet_mode=True)
    cc=a.context_compressor
    tools=estimate_tokens_rough(json.dumps(a.tools,ensure_ascii=False))
    prompt=estimate_tokens_rough(a._build_system_prompt())
    fixed=prompt+tools
    print("system",prompt,"tool schemas",tools,"tool count",len(a.tools),"window",cc.context_length,
          "cap",cc.threshold_tokens,"min tail",cc.min_tail_user_messages)
    assert cc.context_length == 1_000_000 and not cc.should_compress(32768)
    assert fixed < cc.threshold_tokens * .75 and cc.threshold_tokens > 300_000
    def replay(cap,mode="lean"):
        compressor=ContextCompressor(model="deepseek-flash",provider="deepseek",quiet_mode=True,
            config_context_length=cc.context_length,threshold_tokens_cap=cap,
            protect_last_n=12 if cap else 20,min_tail_user_messages=2 if cap else 1,tail_mode=mode)
        msgs=[]
        tokens=[]
        summaries=[]
        def summarize(rows,*args,**kwargs):
            summaries.append(size(rows))
            # Extract real user instructions, preserve numerical constraints, omit verbose tool rows.
            lines=re.findall(r"约定【([^】]{1,32})】",str(rows))
            return "## 进度与约定\n"+"\n".join(f"约定【{x}】" for x in dict.fromkeys(lines))
        compressor._call_summary_llm=summarize
        constraints=["只读源文件","保留时区 UTC+8","日期用 YYYY-MM-DD","保留 3 位小数"]
        for i in range(20):
            prompt=f"核对第 {i+1} 批。" + (f"约定【{constraints[i//5]}】" if i%5==0 else "沿用约定。")
            msgs.append({"role":"user","content":prompt})
            current=fixed+size(msgs)
            if compressor.should_compress(current):
                new=compressor.compress(msgs,current_tokens=current)
                assert size(new)<size(msgs),(len(new),len(msgs),current)
                msgs=new
            tokens.append(fixed+size(msgs))
            for constraint in constraints[:1+i//5]:
                assert constraint in str(msgs),(i,constraint,str(msgs)[540:1120],summaries)
            assert prompt in str(msgs)
            if i:
                assert previous in str(msgs)
            previous=prompt
            msgs.extend([{"role":"assistant","content":"","tool_calls":[{"id":str(i),"type":"function",
                "function":{"name":"read_file","arguments":json.dumps({"path":"batch-"+str(i)})}}]},
                {"role":"tool","tool_call_id":str(i),"content":"\n".join(
                    f"line {j}: sample-{i}-{j} count={j*11} offset=+08:00 status=ok" for j in range(245))},
                {"role":"assistant","content":f"第 {i+1} 批已完成核对，无异常。"}])
        return sum(tokens),int(statistics.median(tokens)),len(summaries),sum(summaries)
    if "--tune" in sys.argv:
        for cap in (32768,36864,40960,45056):
            for mode in ("lean","legacy"):
                print(cap,mode,replay(cap,mode))
    results=[[replay(cap,cc.tail_mode) for i in range(3)] for cap in (32768,None)]
    print("sum,median,compactions,summary inputs",results)
    base,new=results[0][1],results[1][1]
    assert base[2] > 0 and new[2] == 0
