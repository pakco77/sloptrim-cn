#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sloptrim-cn 检测器测试：纯标准库，python -m unittest 或直接运行。"""
import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
import detect  # noqa: E402


def score_of(report):
    return report["_metrics"]["ai_tell_score"]


# 一段刻意叠满 AI 腔的文本
SLOPPY = """## 普通人如何在 AI 时代逆袭

本文将从三个维度带你深度解析个人成长的底层逻辑。

在 AI 时代，未来已来。这是一场新的革命，一次生产力的跃迁。重新定义工作的时刻到了。超级个体的机会就在眼前。

第一，流量逻辑变了。第二，供给逻辑变了。第三，心智逻辑变了。

真正的问题不是你不够努力，而是你没有看清本质。你以为差距在技能，其实差距在认知。归根结底，所有的成长本质上都是认知升级。更重要的是，这背后其实是思维模型的差异。

看见的是机会，看不见的是风险。得到的是流量，失去的是信任。

选择比努力更重要。

**普通人逆袭的窗口期已经打开。**

**行动永远比完美更重要。**

他停了下来。看着屏幕。数字在跳。他没有说话。

所以我们必须行动。因此认知决定一切。于是改变开始了。总之这就是答案。可见机会属于行动者。这就是这个时代的真相。

越来越多的人已经觉醒。众所周知，机会稍纵即逝。

希望这篇文章对你有帮助。让我们一起拥抱变化！

未来可期，共勉。"""

# 一段干净的人写文本：节奏不齐、有具体事实、无套话
CLEAN = """老张的面馆开在望京，第十二年了。

去年三月，他把营业时间从晚上九点延长到十一点。原因很简单：附近的互联网公司加班的人多了，九点半以后还有一波。我数过一次，十点一刻，店里坐着九个人，八个在吃牛肉面。

变化不止这一处。他今年把菜单从四十三道砍到了十九道。

砍菜单的过程比他想的难。有一道酸汤肥牛，点单率不高，但有个老太太每周三来点，吃了四年。老张犹豫了半个月，最后留下了这道菜。

「她来了没得吃，我心里过不去。」

房租今年涨了两千。老张没涨价，把碗筷从消毒柜换成了一次性的，省下一个服务员的工时。这笔账他算得很细：一个月省四千一，覆盖房租涨幅还有富余。

味道有没有变？我周三去吃了一碗。汤还是那个汤。"""


class TestDensityPatterns(unittest.TestCase):
    def test_not_but_fires(self):
        r = detect.detect(SLOPPY)
        self.assertIn("not_but", r)
        self.assertGreaterEqual(r["not_but"]["count"], 2)

    def test_free_quota(self):
        # 只出现一次「不是…而是…」的长文不应命中
        text = ("他去了一趟市场，看了看价格，没说什么。回来以后把库存清了一半。" * 20
                + "真正的问题不是价格，而是周转。" + "他没再多想，第二天照常开门。" * 10)
        r = detect.detect(text)
        self.assertNotIn("not_but", r)

    def test_fake_insight(self):
        r = detect.detect(SLOPPY)
        self.assertIn("fake_insight", r)

    def test_ai_era(self):
        r = detect.detect(SLOPPY)
        self.assertIn("ai_era", r)
        self.assertGreaterEqual(r["ai_era"]["count"], 4)

    def test_chatbot_tone(self):
        r = detect.detect(SLOPPY)
        self.assertIn("chatbot_tone", r)

    def test_empty_transition(self):
        text = "综上所述，我们做了一个决定。" + "他去了市场，看了价格，回来了。" * 15 \
            + "值得注意的是，价格变了。总而言之，事情就是这样。"
        r = detect.detect(text)
        self.assertIn("empty_transition", r)

    def test_ai_disclaimer(self):
        r = detect.detect("作为一个 AI，我没有个人观点，但我认为这件事值得讨论。" * 3)
        self.assertIn("ai_disclaimer", r)


class TestStructuralPatterns(unittest.TestCase):
    def test_three_part(self):
        r = detect.detect(SLOPPY)
        self.assertIn("three_part", r)

    def test_header_summary(self):
        r = detect.detect(SLOPPY)
        self.assertIn("header_summary", r)

    def test_over_closure(self):
        text = ("店里的生意变了。所以老板改了菜单。\n\n"
                "客流少了三分之一。因此他裁了一个服务员。\n\n"
                "成本还在涨。于是菜品跟着缩水了。\n\n"
                "账本越来越难看。总之这就是现状。")
        r = detect.detect(text)
        self.assertIn("over_closure", r)

    def test_standalone_punch(self):
        r = detect.detect(SLOPPY)
        self.assertIn("standalone_punch", r)

    def test_duizhang(self):
        r = detect.detect(SLOPPY)
        self.assertIn("duizhang", r)

    def test_short_runs(self):
        r = detect.detect(SLOPPY)
        self.assertIn("short_runs", r)

    def test_bold_overuse(self):
        text = "**这是一个重点。** 他说了一句话，然后走了。" * 8 \
            + "**又一个重点。** 第二天照常开门，没什么特别。"
        r = detect.detect(text)
        self.assertIn("bold_overuse", r)


class TestCharLayer(unittest.TestCase):
    def test_invisible_chars(self):
        r = detect.detect("正常的一句话。​混着零宽字符。" * 10)
        self.assertIn("invisible_chars", r)
        self.assertGreater(r["_metrics"]["invisible_chars"], 0)

    def test_clean_strips(self):
        out = detect.clean_text("正常​零宽 空格  \n行尾空格  ")
        self.assertNotIn("​", out)
        self.assertNotIn(" ", out)
        self.assertNotIn("  \n", out)

    def test_fullwidth_space_kept(self):
        # 全角空格是中文合法排版，不算非标准空格
        r = detect.detect("　缩进的一句话。" * 20)
        self.assertEqual(r["_metrics"]["nonstandard_spaces"], 0)


class TestScoring(unittest.TestCase):
    def test_sloppy_scores_high(self):
        r = detect.detect(SLOPPY)
        self.assertGreaterEqual(score_of(r), 40)

    def test_clean_scores_low(self):
        r = detect.detect(CLEAN)
        self.assertLessEqual(score_of(r), 20)
        self.assertEqual(r["_metrics"]["ai_tell_band"], "clean")

    def test_bands(self):
        r = detect.detect(SLOPPY)
        self.assertIn(r["_metrics"]["ai_tell_band"],
                      ["clean", "light tells", "mixed", "heavy tells", "pervasive tells"])

    def test_short_text_confidence_none(self):
        r = detect.detect("本质上就是这样。")
        self.assertEqual(r["_metrics"]["confidence"], "none")

    def test_allowlist(self):
        text = "归根结底，这是一门手艺。" + "他做了十二年，没换过行。" * 15
        with_allow = detect.detect(text, ["归根结底"])
        without = detect.detect(text)
        self.assertNotIn("fake_insight", with_allow)
        self.assertGreater(with_allow["_metrics"]["allowlist_hits"], 0)
        self.assertLessEqual(score_of(with_allow), score_of(without))

    def test_metrics_present(self):
        r = detect.detect(CLEAN)
        m = r["_metrics"]
        for key in ["ai_tell_score", "ai_tell_band", "band_label_zh", "confidence",
                    "chars", "sentences", "paragraphs", "invisible_chars",
                    "nonstandard_spaces", "semantic_only"]:
            self.assertIn(key, m)

    def test_samples_carry_paragraph(self):
        r = detect.detect(SLOPPY)
        samples = r["not_but"]["samples"]
        self.assertTrue(all("paragraph" in s and "text" in s for s in samples))


class TestCli(unittest.TestCase):
    DETECT = os.path.join(os.path.dirname(__file__), "..", "scripts", "detect.py")

    def run_cli(self, *args, stdin=""):
        return subprocess.run([sys.executable, self.DETECT, *args],
                              input=stdin, capture_output=True, text=True, timeout=30)

    def test_stdin_json(self):
        p = self.run_cli(stdin=CLEAN)
        self.assertEqual(p.returncode, 0)
        r = json.loads(p.stdout)
        self.assertIn("_metrics", r)

    def test_pretty(self):
        p = self.run_cli("--pretty", stdin=SLOPPY)
        self.assertIn("Score:", p.stdout)
        self.assertIn("命中：", p.stdout)
        self.assertIn("建议：", p.stdout)

    def test_clean_cli(self):
        p = self.run_cli("--clean", stdin="abc​def")
        self.assertEqual(p.stdout, "abcdef")

    def test_no_network(self):
        # 检测器不得引入网络库
        src = open(self.DETECT, encoding="utf-8").read()
        for mod in ["requests", "urllib", "http", "socket", "aiohttp"]:
            self.assertNotIn("import " + mod, src)


if __name__ == "__main__":
    unittest.main()
