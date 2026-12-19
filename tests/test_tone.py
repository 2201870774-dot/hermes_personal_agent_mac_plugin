"""Synthetic dialogue contrasts. No model, real chat, or delivery."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from shared.tone import decide, HINTS
from peliane_learn import load
from layout import PLUGINS

core=load(PLUGINS/"peliane-growth").core


class Tone(unittest.TestCase):
    def test_contrast(self):
        cases={
            "真好，忙了三个小时，成功证明了最开始的方案就是对的":"contrast",
            "真好，忙了三个小时，终于跑通了。谢谢你！":"thanks",
            "真棒，你又把这题算错了":"repair",
            "哈哈，又改错了":"contrast",
            "今天好累，但终于做完了":"mixed",
            "终于交了，怎么还有点高兴不起来":"mixed",
            "今天累了，想吐槽":"listen",
            "想发会儿呆，不想聊了":"quiet",
            "我今天累了":"care",
            "行吧……":"uncertain",
            "没什么帮助":"uncertain",
            "真好":"uncertain",
            "你讲得好，能不能继续讲解？":"",
        }
        for text,mode in cases.items():
            with self.subTest(text=text):self.assertEqual(decide(text),mode)

    def test_explicit_task(self):
        for text in ["今天很累，直接给我结果","别安慰，先看代码","紧急，处理「下班了」这个字符串",
                     "我想休息，先只返回数字","哈哈又报错了，赶紧修复"]:
            self.assertEqual(decide(text),"task")

    def test_nonpersonal(self):
        for text in ["翻译：我累了","同事说他今天好累","这句“我很累”怎么说","不是很累","不想休息",
                     "我没加班","我并不难过","读一下这段\n哈哈"]:
            self.assertEqual(decide(text),"external")

    def test_no_profile_effect(self):
        with tempfile.TemporaryDirectory() as tmp,core.dbopen(Path(tmp)) as db:
            with patch.object(core,"component",side_effect=AssertionError("unexpected mood update")):
                for i,msg in enumerate(["我不累，没加班","谢谢你，又失败了","哈哈，又改错了","好累但成功了",
                                        "帮我翻译“我累了”","别安慰，代码出问题了","没什么帮助","真好"]):
                    self.assertIsNone(core.observe(Path(tmp),db,"a",msg,str(i),10000+i))
            self.assertEqual(core.mood(db,"a",10100),list(core.BASE))
            self.assertEqual(db.execute("SELECT count(*) FROM signals").fetchone()[0],0)

    def test_no_user_text_in_guidance(self):
        for text in ["我想吐槽","真棒，又失败了","好累","真好","我想休息"]:
            self.assertNotIn("小松鼠",HINTS[decide("小松鼠"+text if text!="真好" else text)])
