"""Transient response choices only. No storage, network, or user text in returned cues."""
import re

# Keep explicit instructions above all defaults. The ordinary dialogue model has
# the conversation; these are attention cues, never claims about a person's mind.
HINTS = {
    "task": "先按当前要求处理正事，直接给最有用的结果。省去情绪分析、玩笑和寒暄。",
    "listen": "语气放缓。对方还没讲经过时，简单应一声，给对方留话头。已讲了就回应具体那件事。省去复述、建议、追问和对倾听方式的宣告。",
    "quiet": "语气放缓。告别就轻轻道别，想安静就留出安静。无需补总结、劝告或追问。",
    "care": "语气放缓，回应具体困难。省去玩笑、打气口号和对感受的推断。有明确任务就直接帮忙。",
    "mixed": "两面的感受可以并存。给对方自己解释的空间。",
    "contrast": "结合前文核对表面赞扬和结果的反差。由你判断是否适合接这个玩笑，别取笑对方。",
    "repair": "先核对自己哪里做错或没讲清，能改就直接改。不辩解，不开玩笑，不揣测对方情绪。",
    "thanks": "注意分辨分享、肯定和新的请求。有任务就先完成它。",
    "uncertain": "结合前文判断这句短话的语气。线索不足就按字面简短回应，不替对方断言感受。",
}
RESTRAINED = {"task","listen","quiet","care","mixed","repair","uncertain","thanks"}
# Quoted dialogue, examples and forwarded messages are not feedback.
QUOTED = re.compile(r'[“「『"‘\x60]|(?:朋友|同事|他|她|对方|别人|客户|学生|小王)(?:刚才|刚刚|跟我)?(?:说|问|写|发来|觉得|很累|累了)|^(?:翻译|改写|润色|分析这句|模拟|假如|假设|台词|转述|转发|引用|例句|邮件|故事里)')
URGENT = re.compile(r"救急|紧急|火急|来不及了|马上(?:要|给|就|处理|帮)|赶紧|急用|线上.{0,5}(?:宕机|崩了|故障)|只(?:要|给|回|输出|返回|说)(?:我|一个|最终|这)?(?:答案|结论|结果|命令|代码|数字|步骤|表格)|别安慰|不用安慰|直接(?:给|改|处理|做|告诉|回答|修)|别开玩笑|严肃点")
STRAIN = re.compile(r"累了|好累|很累|有点累|累坏|累死|疲惫|没精神|下班了|烦透了|难过|压力好大|崩溃|受不了|撑不住|心里很乱|不想动|怕来不及|加班|好烦|太难了")
NEGATED = re.compile(r"并不累|不累|不怎么累|不太累|没觉得累|没那么累|没说.{0,3}累|并不难过|没有难过|不是很累|不想休息|不需要休息|不用加班|没加班|不开玩笑|不是在开玩笑")
POSITIVE = re.compile(r"真好|太好了|真棒|真厉害|真不错|真行|真是天才|可真|真聪明|太聪明|真有我的|干得漂亮|好极了|又成功|谢谢|多亏|完美|太棒|讲得好|有帮助|👍")
SUCCESS = re.compile(r"成功了|解决了|终于.{0,8}(?:好了|搞定|通过|完成|跑通|做完)|开心|高兴|很值得|松了口气|挺满意|很有成就感|如释重负")
SETBACK = re.compile(r"白忙|白干|白折腾|白费|浪费|回到原点|绕了.{0,4}圈|一场空|搞砸|弄坏|失败|没解决|又.{0,8}(?:错|崩|坏|挂|出问题|报错|重来|宕机)|改错|写错|忘了保存|啥也没|什么都没|一点.{0,4}没有|还得重来|越改越|不如不|毫无|忙活了个寂寞")
RETURN = re.compile(r"(?:最开始|最初|一开始|原来|第一版|原版|原先).{0,14}(?:才是|就是|是对的|最好|正确|没错|能用)|回到了?.{0,6}(?:起点|原点|第一版)")
COST = re.compile(r"折腾|忙了|熬了|熬夜|花了|耗了|小时|一晚上|半天|通宵|整晚|一整天")
AMBIGUOUS = re.compile(r"(?:行吧|呵呵|嗯|哦|好吧|随便|真好|真棒|好好好|好家伙|哈哈|算了|没事|挺好)[。！!？?…~～.， ]*")


def decide(text):
    """Return a bounded cue name. 'external' inhibits learning without adding advice."""
    text = re.sub(r"^【[^】]{1,40}】\s*", "", text.strip())
    if not text or len(text)>320 or "\n" in text:
        return "external"
    if re.match(r"^(?:紧急|救急|只输出|只返回|直接给)",text):
        return "task"
    if QUOTED.search(text):
        return "external"
    if URGENT.search(text):
        return "task"
    if re.search(r"只想(?:说说|吐槽|聊聊|发发牢骚)|想吐槽|听我说|不用.{0,4}建议|别给.{0,4}建议|不要.{0,4}建议|不想听建议|别讲道理|陪我一会",text):
        return "listen"
    if NEGATED.search(text):
        return "external"
    if re.search(r"想休息|想睡了|先睡了|先歇|想静静|想发呆|想发会儿呆|不想聊|别追问|不用回复|晚安",text):
        return "quiet"
    if re.search(r"(?:你|刚才|这次|这里).{0,8}(?:又错了|搞错|理解错|算错|弄错|答错|讲错|说错|没听懂我的|没解决)|你.{0,6}又.{0,8}(?:错|坏|丢|漏|没解决)|不对[，,]|根本没帮",text):
        return "repair"
    if re.fullmatch(r"(?:这次|还是|完全|依然|仍然)*(?:没用|不对|没解决|不管用|测试失败了?|没通过)[。！! ]*",text):
        return "repair"
    if AMBIGUOUS.fullmatch(text):
        return "uncertain"
    strained=STRAIN.search(text)
    praise=POSITIVE.search(text)
    setback=SETBACK.search(text)
    if re.search(r"不是.{0,4}(?:表扬|夸你)|没什么帮助|没啥帮助|不好笑|没觉得好笑|哪里有帮助|不觉得有趣|没帮助|没用",text):
        return "uncertain"
    if strained and (SUCCESS.search(text) or praise) and not setback:
        return "mixed"
    if strained:
        return "care"
    if (praise and setback) or (RETURN.search(text) and (COST.search(text) or praise)) or (
        re.search(r"哈哈|笑死|我真是|真有我的|漂亮",text) and (setback or COST.search(text))
    ):
        return "contrast"
    if re.search(r"委屈|心酸|又想笑又想哭|哭笑不得|高兴不起来|百感交集|五味杂陈|也不知道该高兴",text):
        return "mixed"
    if praise and not re.search(r"但是|不过|可是|为什么|怎么|[?？]|请|继续|帮我|能否|还需要|能不能|开始|下一步|讲解|代码",text):
        return "thanks"
    return ""


# Descriptive features for retrospective learning and the local draft filter.
PICTOGRAPH = re.compile(r"[🌀-🫿☀-➿🇦-🇿]")
_URL_RE = re.compile(r"https?://\S+")


def has_question(text):
    """Return True if an assistant reply contains a real question (ignoring URL query strings)."""
    cleaned = _URL_RE.sub("", str(text or ""))
    return ("？" in cleaned) or ("?" in cleaned)


def question_cooldown_hint(streak):
    """Transient rhythm cue to prevent back-to-back interrogation-style questioning in casual chat."""
    if streak >= 2:
        return "\n[节奏提示] 已经连续发问两轮了，这一轮请直接用陈述、细节回应或留白自然收尾，不要再提问（处理正事确缺关键信息时除外）。"
    if streak == 1:
        return "\n[节奏提示] 上一轮已经发过问了，这一轮先用陈述、共鸣、轻猜测或留白接住，不要再以问句收尾（处理正事确缺关键信息时除外）。"
    return ""
