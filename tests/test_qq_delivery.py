"""Exercise a staged copy of the installed OneBot adapter without connecting to QQ."""
import importlib
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from qq_delivery import HELPER, patch as adapt, DISPLAY
from gateway.display_config import resolve_display_setting
from gateway.config import PlatformConfig, Platform
from integrations.onebot.peliane_delivery import bubbles, smart_bubbles, typing_delay, InboundCoalescer, MARK

class Delivery(unittest.IsolatedAsyncioTestCase):
    def test_breaks(self):
        code="\n".join(["```python",MARK,"```"])
        self.assertEqual(bubbles(f"嗯\n{MARK}先看一下{MARK}{code}"),["嗯","先看一下",code])
        self.assertEqual(bubbles("a/b\n\nhttps://example.org/a/b"),["a/b\n\nhttps://example.org/a/b"])
        self.assertEqual(bubbles(f"`{MARK}`"),[f"`{MARK}`"])
        self.assertEqual(len(bubbles(MARK.join("123456789"))),6)

    def test_display(self):
        cfg={"display":{"platforms":{"onebot":DISPLAY}}}
        for k,v in DISPLAY.items():
            actual=resolve_display_setting(cfg,"onebot",k)
            self.assertIn(actual, [v,"off"] if v is False else [v],k)

    async def asyncSetUp(self):
        src=Path.home()/".hermes/plugins/onebot-platform"
        if not src.is_dir():
            self.skipTest("OneBot is not installed")
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root=Path(temp.name)
        folder=root/"onebot_test"
        folder.mkdir()
        (folder/"__init__.py").touch()
        shutil.copy(src/"onebot_utils.py",folder)
        shutil.copy(HELPER,folder)
        (folder/"adapter.py").write_text(adapt((src/"adapter.py").read_text()))
        with patch.object(sys,"path",[str(root),*sys.path]):
            mod=importlib.import_module("onebot_test.adapter")
            importlib.import_module("onebot_test.peliane_delivery")
            importlib.import_module("onebot_test.onebot_utils")
        with patch.object(mod,"Platform",return_value=Platform.TELEGRAM),patch.object(mod,"_hub_settings",return_value={}):
            self.a=mod.OneBotAdapter(PlatformConfig(extra={"text_image_threshold":2,"allow_from":["12345"]}))
        self.a._ws=object()
        self.actions=self.a._call_action=AsyncMock(return_value={"message_id":42})
        self.a._file_to_base64=AsyncMock(return_value="abc")
        self.sleeps=[]
        async def _rec_sleep(sec):
            self.sleeps.append(sec)
        self.a._peliane_sleep=_rec_sleep
        self.chat="private:12345"

    async def test_notices(self):
        for text in ["⏳ Working — 12 min — iteration 50, receiving stream response",
                     "⚠️ Context is over the compression threshold (~42,487 tokens)",
                     "❌ Background task failed — secret", "❌ 后台任务失败 — secret"]:
            await self.a.send(self.chat,text)
        self.actions.assert_not_called()
        await self.a.send(self.chat,"Approve command? /approve")
        self.actions.assert_called_once()
        blocked=await self.a.send("private:99999","not allowed")
        self.assertFalse(blocked.success)
        self.assertFalse(blocked.retryable)
        self.actions.assert_called_once()

    async def test_wire(self):
        await self.a.send(self.chat,"我来看看【换条】得稍等一会儿",metadata={"_interim_send":True})
        await self.a.send(self.chat,"修好了\n【换条】\n"+"测试"*100,metadata={"media_files":["test.png"]})
        rows=[c.args[1]["message"] for c in self.actions.call_args_list]
        self.assertEqual([r[0]["data"]["text"] for r in rows],["我来看看","得稍等一会儿","修好了","测试"*100])
        self.assertEqual([len(r) for r in rows],[1,1,1,2])
        self.assertEqual(rows[-1][-1]["type"],"image")
        self.assertFalse(self.a._loop_buffer)

    async def test_partial_failure(self):
        self.actions.side_effect=[{"message_id":42},RuntimeError("offline")]
        result=await self.a.send(self.chat,"A【换条】B【换条】C")
        self.assertFalse(result.success)
        self.assertFalse(result.retryable)
        self.assertEqual(self.actions.call_count,2)

    async def test_localize_hermes_approval_messages(self):
        from unittest.mock import patch
        import importlib
        delivery_mod = importlib.import_module("onebot_platform_test.peliane_delivery") if "onebot_platform_test.peliane_delivery" in __import__("sys").modules else None
        prompt = (
            "⚠️ Hermes wants to run a command that needs your OK\n\n"
            "Reply /approve to run it once, or /deny to cancel.\n"
            "Why it was flagged: Write to protected agent-instruction file(s): SOUL.md.\n"
            "┌─[代码]─\n│ <write to SOUL.md>\n└──────"
        )
        # 1. Contextual Flash rephrase succeeds (valid, no emoji, keeps /approve, /deny, target)
        async def good_rephrase(cmd, reason, ctx):
            return "刚才涉及到写入 SOUL.md，需要你点头确认一下。同意执行一次请回 /approve，取消请回 /deny，五分钟内没回复我会自动取消。"
        # 2. Bad rephrase (contains emoji or drops /deny) falls back cleanly to zero-emoji template
        async def bad_rephrase(cmd, reason, ctx):
            return "⚠️ 确认一下？回复 /approve 就行"

        import importlib
        pkg_name = self.a.__module__.rsplit(".", 1)[0]
        mod = importlib.import_module(f"{pkg_name}.peliane_delivery")
        with patch.object(mod, "_flash_rephrase_approval", side_effect=good_rephrase):
            await self.a.send(self.chat, prompt)
        with patch.object(mod, "_flash_rephrase_approval", side_effect=bad_rephrase):
            await self.a.send(self.chat, prompt)
        await self.a.send(self.chat, "✅ Command approved. The agent is resuming...")
        await self.a.send(self.chat, "❌ Command denied by user.")
        await self.a.send(self.chat, "⌛ Approval timed out after 5m — the command was NOT run.")
        texts = [c.args[1]["message"][0]["data"]["text"] for c in self.actions.call_args_list]
        self.assertIn("刚才涉及到写入 SOUL.md", texts[0])
        self.assertFalse(mod.EMOJI_RE.search(texts[0]))
        self.assertIn("SOUL.md", texts[1])
        self.assertIn("/approve", texts[1])
        self.assertIn("/deny", texts[1])
        self.assertFalse(mod.EMOJI_RE.search(texts[1]))
        self.assertEqual(texts[2], "收到，我继续处理了。")
        self.assertEqual(texts[3], "好，这个操作我先取消了。")
        self.assertEqual(texts[4], "刚才那个确认超时了，我没有执行它。")

    async def test_smart_bubbles_and_human_typing_delay(self):
        # 1. Casual multi-line & multi-space/full-width-space auto-split (capped at 4)
        self.assertEqual(smart_bubbles("刚忙完\n顺便去买了杯咖啡"), ["刚忙完", "顺便去买了杯咖啡"])
        self.assertEqual(smart_bubbles("刚忙完  顺便买了杯热美式\u3000今天风挺大"), ["刚忙完", "顺便买了杯热美式", "今天风挺大"])
        self.assertEqual(len(smart_bubbles("一\n二\n三\n四\n五\n六")), 4)
        # 2. Structured / code / list / URL / long replies stay intact
        self.assertEqual(smart_bubbles("1. 第一步\n2. 第二步"), ["1. 第一步\n2. 第二步"])
        self.assertEqual(smart_bubbles("看看这个\nhttps://example.org/a"), ["看看这个\nhttps://example.org/a"])
        self.assertEqual(smart_bubbles("```py\nprint(1)\n```"), ["```py\nprint(1)\n```"])
        # 3. Human typing delay: casual gets positive first + inter-bubble delays; structured skips first wait
        self.assertGreater(typing_delay("刚忙完", is_first=True, structured=False), 0.25)
        self.assertGreater(typing_delay("顺便买了杯热美式", is_first=False, structured=False), 0.5)
        self.assertEqual(typing_delay("结构化长回复", is_first=True, structured=True), 0.0)
        self.assertEqual(typing_delay("第二段", is_first=False, structured=True), 0.25)
        # 4. Live deliver() auto-splits casual newline reply and sleeps between bubbles
        self.sleeps.clear()
        await self.a.send(self.chat, "刚忙完手头的事\n今天天气真不错")
        sent = [c.args[1]["message"][0]["data"]["text"] for c in self.actions.call_args_list]
        self.assertEqual(sent, ["刚忙完手头的事", "今天天气真不错"])
        self.assertEqual(len(self.sleeps), 2)
        self.assertTrue(all(s > 0.25 for s in self.sleeps))

    async def test_inbound_coalescer_and_first_bubble_deduction(self):
        import asyncio, time
        from types import SimpleNamespace

        received = []
        async def _handle(ev):
            received.append(ev)

        flushed_ts = {}
        coalescer = InboundCoalescer(
            _handle,
            initial_s=0.05,
            extend_s=0.04,
            max_wait_s=0.2,
            on_flush=lambda cid, ts: flushed_ts.update({cid: ts}),
        )
        e1 = SimpleNamespace(text="刚下班", media_urls=[], media_types=[], message_type="text")
        e2 = SimpleNamespace(text="外面突然下大雨", media_urls=["file:///tmp/rain.jpg"], media_types=["image/jpeg"], message_type="photo")
        await coalescer.push("private:123", e1)
        await asyncio.sleep(0.02)
        await coalescer.push("private:123", e2)
        await asyncio.sleep(0.08)
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0].text, "刚下班\n外面突然下大雨")
        self.assertEqual(received[0].media_urls, ["file:///tmp/rain.jpg"])
        self.assertIn("private:123", flushed_ts)

        # /approve bypasses debounce immediately
        e_cmd = SimpleNamespace(text="/approve", media_urls=[], media_types=[], message_type="text")
        await coalescer.push("private:123", e_cmd)
        self.assertEqual(len(received), 2)
        self.assertEqual(received[1].text, "/approve")

        # First-bubble buffer deducts elapsed_s from inbound batch start (no double waiting)
        self.sleeps.clear()
        self.a._peliane_batch_start = {self.chat: time.time() - 4.0}
        await self.a.send(self.chat, "淋湿了没，赶紧先擦干喝点热的")
        self.assertEqual(len(self.sleeps), 1)
        self.assertLessEqual(self.sleeps[0], 0.65)
