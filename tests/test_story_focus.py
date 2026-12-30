"""Focused tests for story direction. All examples are local text or synthetic colors."""

import copy
import unittest

import test_chain as base
import test_dual_board as dual


# Giving actors a specific result need not specify the camera path.
ARC = {"setup": "背着包", "turn": 2, "payoff": ["背包留在门里", "包还在门里"],
       "free": "保留手与绳的接触，其余景别和切点交给现场动作。"}
LOCK = {**base.LOCK, "choice": "先以为他急着走，看见他放下包才知道他决定留下。", "arc": ARC}
STORY = {
    "lead": "【叙事与视点】\n先跟学徒走，托绳时留下看他的手。切点跟着手走。\n"
            "【画风与空间】\n二维手绘，蓝灰硬影。学徒穿灰衣，门口在右。",
    "events": [
        ["接住", "学徒背着包，抬手，托住细绳。" + base.LINE + "铜铃落下，挨到指尖，轻晃。"],
        ["留下", "学徒侧头，松手，向门外看。背包留在门里。无配乐，只有两声轻响。"],
    ],
}
REVIEW = {**base.REVIEW, "viewer": ["背包留在门里", "人还在朝外看，包却放下了"]}


class StoryFocus(unittest.TestCase):
    setUp = base.Chain.setUp
    tool = base.Chain.tool
    put = base.Chain.put
    raw = base.Chain.raw
    call = base.Chain.call
    start = base.Chain.start
    step = base.Chain.step
    staged = base.Chain.staged
    deliver = base.Chain.deliver

    def test_one_spoken_line_is_not_repeated_in_the_audio_section(self):
        self.staged({**base.ORDER, "closed_lines": True})
        doubled = base.BODY.replace("无配乐，", "无配乐。" + base.LINE)
        self.step("compile", doubled, fail="重复")
        self.step("compile", base.BODY)
        self.step("review", base.REVIEW)
        self.assertEqual(self.deliver().count(base.LINE), 1)

    def test_dialogue_in_audio_alone_is_still_valid(self):
        self.staged({**base.ORDER, "closed_lines": True})
        audio_only = base.BODY.replace(base.LINE, "").replace("无配乐，", "无配乐。" + base.LINE)
        self.step("compile", audio_only)

    def test_the_directors_overview_is_not_an_audio_track_or_a_shot(self):
        self.staged({**base.ORDER, "mode": "story"})
        wrong = copy.deepcopy(STORY)
        wrong["lead"] = wrong["lead"].replace("先跟学徒走", base.LINE + "先跟学徒走")
        wrong["events"][0][1] = wrong["events"][0][1].replace(base.LINE, "")
        self.step("compile", wrong, "--parts", fail="台词")
        self.step("compile", STORY, "--parts")

    def test_single_take_cannot_show_the_outcome_only_before_the_turn(self):
        self.start({**base.ORDER, "mode": "story"})
        self.step("lock", LOCK)
        plan = copy.deepcopy(base.PLAN)
        plan["beats"][1]["unit"] = 1
        self.step("plan", plan)
        self.step("stage", base.SCENE)
        text = "".join(pair[1] for pair in STORY["events"])
        wrong = "背包留在门里。" + text.replace("背包留在门里。", "")
        for version, error in [(wrong, "落幅"), (text, None)]:
            self.step("compile", {"lead": STORY["lead"], "events": [["告别", version]]}, "--parts", fail=error)

    def test_authorized_repetition_stays_in_the_dialogue(self):
        self.start({**base.ORDER, "brief": base.ORDER["brief"] + base.LINE, "closed_lines": True})
        self.step("lock", {**base.LOCK, "lines": base.LOCK["lines"] * 2})
        plan = copy.deepcopy(base.PLAN)
        plan["beats"][0].update(lines=[1, 2], speech=[0.9, 0.9])
        self.step("plan", plan)
        self.step("stage", base.SCENE)
        self.step("compile", base.BODY.replace(base.LINE, base.LINE * 2))

    def test_explicit_character_limit_is_inclusive_and_never_truncates(self):
        for invalid in (True, 0, 4.5):
            self.call("start", self.runfile, self.put({**base.ORDER, "max_chars": invalid}), fail="max_chars")
        self.staged({**base.ORDER, "max_chars": len(base.BODY)})
        self.step("compile", base.BODY + "。", fail="超出 1")
        state = self.step("compile", base.BODY)
        self.assertEqual(state["characters"], len(base.BODY))
        self.step("review", base.REVIEW)
        self.assertEqual(self.deliver().strip(), base.BODY)

    def test_turn_has_a_visible_setup_and_an_earned_last_image(self):
        job = self.start({**base.ORDER, "mode": "story", "focus": ["arc"]})
        self.assertIn("references/scene-direction.md", job["docs"])
        self.step("lock", base.LOCK, fail="arc")
        self.step("lock", {**LOCK, "arc": {**ARC, "turn": 4}}, fail="转折")
        self.step("lock", LOCK)
        self.step("plan", base.PLAN)
        slate = self.step("stage", base.SCENE)
        self.assertEqual(slate["direction"]["arc"]["turn_unit"], 1)
        self.assertEqual(slate["direction"]["arc"]["free"], ARC["free"])
        wrong = copy.deepcopy(STORY)
        wrong["events"][0][1] = wrong["events"][0][1].replace("背着包，", "") + "学徒背着包。"
        self.step("compile", wrong, "--parts", fail="铺垫")
        for hiding in ("lead", "early", "quote", "negative"):
            wrong = copy.deepcopy(STORY)
            wrong["events"][1][1] = wrong["events"][1][1].replace("背包留在门里。", "")
            if hiding == "lead":
                wrong["lead"] += "背包留在门里。"
            if hiding == "early":
                wrong["events"][0][1] += "背包留在门里。"
            if hiding == "quote":
                wrong["events"][1][1] += "学徒：“背包留在门里。”"
            if hiding == "negative":
                wrong["events"][1][1] += "不要背包留在门里。"
            self.step("compile", wrong, "--parts", fail="落幅")
        self.step("compile", STORY, "--parts")
        self.step("review", {**REVIEW, "viewer": ["先跟学徒走", "只是前言"]}, fail="观众")
        self.step("review", REVIEW)
        out = self.deliver()
        self.assertIn("背包留在门里", out)
        self.assertNotIn(ARC["free"], out)
        self.assertNotIn("CUT", out)

    def test_boards_are_never_the_first_story_image_or_a_free_character_allowance(self):
        dual.png(self.d / "A.png", b"\x11\x52\x61")
        dual.png(self.d / "B.png", b"\x95\x95\x95")
        self.start({**base.ORDER, "input": "dual-board", "assets": {"first": "A.png", "last": "B.png"},
                    "max_chars": 2000})
        self.step("lock", LOCK)
        self.step("plan", base.PLAN)
        boards = copy.deepcopy(dual.BOARDS)
        boards["first"]["侧面"][1] += "，背着包"
        self.step("stage", {**base.SCENE, "assets": boards})
        shots = [dual.SHOTS[0], dual.SHOTS[1] + "包还在门里。"]
        self.step("compile", {**dual.PARTS, "shots": shots}, "--parts", fail="铺垫")
        shots[0] = "学徒背着包。" + shots[0]
        state = self.step("compile", {**dual.PARTS, "shots": shots}, "--parts")
        self.step("review", {**REVIEW, "viewer": ["包还在门里", "包的位置让选择变得明确"]})
        out = self.deliver().strip()
        self.assertEqual(state["characters"], len(out))
        self.assertIn("CUT 03｜01–04s", out)

    def test_ordinary_story_keeps_its_existing_shape(self):
        self.staged({**base.ORDER, "mode": "story"})
        minimal = {"events": copy.deepcopy(STORY["events"])}
        minimal["events"][0][1] = "二维手绘，门口在右，蓝灰硬影。" + minimal["events"][0][1]
        self.step("compile", minimal, "--parts")
        self.step("review", base.REVIEW)
        self.assertTrue(self.deliver().startswith("【剧情】"))

    def test_ferry_example_links_the_turn_to_an_actual_performance(self):
        guide = (base.ROOT / "references/story-flow.md").read_text(encoding="utf8")
        sample = guide.split("### 同一只手的两种意思")[1].split("```text\n")[1].split("```")[0].strip()
        events = ["按住箱盖", "翻过手掌", "把护指套上", "船离岸", "回敲两下"]
        self.start({
            "unit": "渡口", "brief": "师父按住箱盖，翻过手掌，把护指套上徒弟阿禾的手。师父：“走吧。”船离岸，阿禾回敲两下。",
            "mode": "story", "duration": 10, "input": "text", "closed_lines": True,
            "required": events, "focus": ["arc", "performance"], "max_chars": 500,
        })
        self.step("lock", {
            "roles": ["师父", "阿禾"], "events": [[e, e] for e in events], "ban": [],
            "lines": [["师父", "走吧。"]], "choice": "先疑心他要拦船，翻手才知他想再照料徒弟一次。",
            "criteria": ["两个人用同样的节拍告别"],
            "arc": {"setup": "一掌按住箱盖", "turn": 2, "payoff": "指尖还贴着箱盖",
                    "free": "允许改变船边景别，翻手到戴好须同框"},
            "acting": {"role": "阿禾", "intent": "用学过的手势回答师父",
                       "cue": {"line": 1, "word": "走吧"}, "response": 5, "view": "回敲两下"},
        })
        self.step("plan", {"beats": [
            {"unit": 1, "end": 3, "events": [1], "lines": [], "serial": [0.8, 0.7, 1], "speech": [],
             "pause": 0.5, "tail": 0},
            {"unit": 2, "end": 7, "events": [2, 3], "lines": [1], "serial": [0.7, 1.4, 0.7],
             "speech": [0.8], "pause": 0.4, "tail": 0},
            {"unit": 3, "end": 10, "events": [4, 5], "lines": [], "serial": [0.5, 0.7, 0.7],
             "speech": [], "pause": 0.4, "tail": 0.7},
        ]})
        self.step("stage", {
            "space": "左侧石阶与右侧船舷齐平", "camera": "翻过手掌", "light": "晨光只擦亮手指",
            "roles": {"师父": ["按住箱盖", "轻叩两下"], "阿禾": ["攥着提带", "回敲两下"]},
            "props": {"护指": ["皮护指", "戴着护指"]}, "assets": {}, "sound": "声音发闷",
        })
        state = self.step("compile", sample)
        self.assertEqual(state["characters"], len(sample))
        self.assertEqual(len(state["warnings"]), 1)
        self.assertIn("场景声", state["warnings"][0])
        self.step("review", {
            "verdict": "pass", "warnings": ["水声压低，让石阶与木箱的两组敲击成为应答，保留这层声差。"],
            "viewer": ["师父翻过手掌，露出一枚磨白了边的皮护指", "阻拦的手里藏着临别礼物"],
            "continuity": ["用戴着护指的食指", "护指过渡到离岸后仍在手上"],
            "criteria": [["在箱盖上回敲两下", "用箱盖上两声闷响回应石阶上的两声脆响"]],
            "acting": ["在箱盖上回敲两下", "不说话，以同一个节拍作答"],
        })
        self.assertEqual(self.deliver().strip(), sample)
