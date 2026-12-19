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
    from peliane_learn import load
    core=load(root/'plugins/peliane-growth').core
    for name in ('mood-engine','dreamer'):
        (d/'plugins').mkdir(exist_ok=True)
        (d/'plugins'/name).symlink_to(home/'plugins'/name)
    config['plugins']['disabled']=['mood-engine','dreamer']
    config['plugins']['enabled'].append('peliane-growth')
    config['plugins']['entries']['peliane-growth']={'settings':{'qq_owner_hash':core.digest('alice')}}
    with core.dbopen(d) as db:
        core.setflag(db,'owner',core.digest('alice'))
        core.setflag(db,'local','1')
    (d/"config.yaml").write_text(yaml.safe_dump(config))
    for name in config["plugins"]["enabled"]:
        shutil.copytree(root/"plugins"/name,d/"plugins"/name)
    shutil.copyfile(root/"config/SOUL.baseline.md",d/"SOUL.md")
    from hermes_cli.plugins import discover_plugins
    discover_plugins()
    from hermes_cli.lifecycle import invoke_hook
    from hermes_cli.middleware import apply_llm_request_middleware
    def check(text,n,sender="",group=False,answer="",session=None):
        if sender:
            invoke_hook("post_gateway_admission",platform="onebot",text=text,message_id=str(n),
                source={"chat_type":"group" if group else "dm","user_id":sender,"chat_id":"private:"+sender})
        ctx=dict(session_id=session or "demo"+str(n),turn_id=str(n),model="deepseek-flash",
                 platform="onebot" if sender else "local",sender_id=sender)
        data=invoke_hook("pre_llm_call",user_message=text,**ctx)
        req={"messages":[{"role":"user","content":text}]}
        wire=apply_llm_request_middleware(req,provider="deepseek",**ctx).payload
        assert req["messages"][0]["content"]==text
        invoke_hook("post_llm_call",assistant_response=answer,**ctx)
        return str(data)+str(wire)

    assert '运行中' in check('成长状态',1)
    assert '仅供' in check('成长状态',2,'bob')
    assert '仅供' in check('成长状态',3,'alice',True)
    assert '本地模式' in check('成长状态',4,'alice')
    assert '语气放缓' in check('【星图】今天累了',5)
    assert '1 条近期' in check('【星图】成长状态',6,'alice')
    assert '0 条近期' in check('【个人】成长状态',7,'alice')
    check('【星图】忘掉上次内容',8)
    assert '0 条近期' in check('【星图】成长状态',9,'alice')
    assert '已暂停' in check('暂停成长',10)
    assert '总开关已暂停' in check('查看性格调整',11,'alice')
    assert '已暂停自动学习' in check('暂停学习',12,'alice')
    assert '已恢复' in check('恢复成长',13)
    assert '偏好学习已暂停' in check('查看性格调整',14)
    assert '已恢复自动学习' in check('恢复学习',15)
    check("【星图】为什么会这样",16,"alice",answer="定义是一个测试。",session="room")
    check("【星图】还是没懂，换个例子",17,"alice",answer="例如，虚构的内容。",session="room")
    check("【星图】这次我懂了",18,"alice",session="room")
    data=check("【星图】反思依据",19)
    assert "明确理解" in data and "未奏效" in data and "虚构的内容" not in data,data
    assert "明确理解" not in check("【其他】反思依据",20)
    assert "明确理解" not in check("【星图】反思依据",21,"bob")
    assert "明确理解" not in check("【星图】反思依据",22,"alice",True)
    assert "仅供" in check("阅读状态",23,"bob")
    assert "仅供" in check("阅读详情#1",24,"alice",True)
    assert "仅本地" in check("阅读状态",25,"alice")
    assert "已设置" in check("恢复深度阅读",26,"alice")
    assert "Flash" in check("阅读状态",27)
    assert "已设置" in check("仅本地阅读",28)
    assert "工程与系统" in check("你最近对什么感兴趣？",29)
    ironic="【语气】真好，忙了三个小时，成功证明了最开始的方案就是对的。"
    assert "反差" in check(ironic,30,"alice")
    assert "反差" not in check(ironic,31,"bob")
    assert "反差" not in check(ironic,32,"alice",True)
    assert "0 条近期" in check("【语气】成长状态",33,"alice")
    assert "先按当前要求" in check("【语气】我好累，紧急，直接给命令",34)
    assert "0 条近期" in check("【语气】成长状态",35)
    check("【修正】项目修复",36,answer="测试结果已出。",session="reply")
    check("【修正】没用",37,session="reply")
    assert "未奏效" in check("【修正】反思依据",38)
    assert "不同日期" in check("你在研究什么？",39,"alice")
    assert "仅供" in check("当前观点",40,"bob")
    assert "仅供" in check("清除观点",41,"alice",True)
    assert "近七日" in check("成长用量",42)
    assert "暂无周校准" in check("每周校准",43)
    assert "仅供" in check("成长总览",44,"bob")
    assert "仅供" in check("仅本地成长",45,"alice",True)
    assert "近七日" in check("成长总览",46,"alice")
    assert "已暂停" in check("暂停偏好试调",47,"alice")
    assert "总开关已暂停" in check("查看性格调整",48,"alice")
    assert "已恢复" in check("恢复偏好试调",49,"alice")
    assert "已关闭" in check("仅本地成长",50)
    assert "仅本地" in check("反思状态",51)
    assert "仅供" in check("我的画像",52,"bob")
    assert "仅供" in check("设置画像：学习·历史=熟练",53,"alice",True)
    assert "已确认画像" in check("【个人】设置画像：学习·历史=熟练",54,"alice")
    assert "熟练" in check("【个人】我的画像",55)
    assert "边界条件" in check("【个人】给我讲讲历史",56,"alice")
    assert "边界条件" not in check("【项目】给我讲讲历史",57,"alice")
    assert "边界条件" not in check("【个人】给我讲讲历史",58,"bob")
    assert "已删除" in check("【个人】删除画像#1",59)
    assert "边界条件" not in check("【个人】给我讲讲历史",60,"alice")
    check("【语感】在吗",60,"alice",answer="在呀 🍃",session="casual")
    check("【语感】这样聊很自然",61,"alice",session="casual")
    assert "短回应、自然停顿、配表情" in check("【语感】反思依据",62,"alice")
    assert "短回应、自然停顿、配表情" not in check("【别处】反思依据",63,"alice")
    print("Growth integration OK")
