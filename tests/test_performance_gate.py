"""The acting decision is consumed by the budget, the camera and the review."""

import copy
import hashlib
import json
import sqlite3
import unittest
from contextlib import closing

import test_chain as base

ACT = {
    "role": "学徒",
    "intent": "用叮嘱拖住来人，自己不敢直看",
    "cue": {"line": 1, "word": "边上"},
    "response": 3,
    "view": "侧头",
}
REQUEST = {**base.ORDER, "brief": "表演决策要落到手上。" + base.ORDER["brief"]}
DECIDED = {**base.LOCK, "acting": ACT}
PERFORMED = {**base.REVIEW, "acting": ["学徒侧头，松手", "说完还不肯直视，手先放开，脸只给侧面"]}


class Direction(unittest.TestCase):
    setUp = base.Chain.setUp
    tool = base.Chain.tool
    put = base.Chain.put
    raw = base.Chain.raw
    call = base.Chain.call
    start = base.Chain.start
    step = base.Chain.step
    deliver = base.Chain.deliver

    def test_turn_is_routed_and_requires_a_real_speaker_or_visible_event(self):
        state = self.start(REQUEST)
        self.assertIn("performance", state["focus"])
        self.assertIn("references/mario-rehearsal.md", state["docs"])
        self.step("lock", base.LOCK, fail="表演")
        for wrong in (
            {"role": "路人"},
            {"cue": {"line": 1, "word": "快点"}},
            {"intent": ""},
            {"cue": {"event": 3}},
            {"response": 99},
            {"follow": 2},
        ):
            self.step("lock", {**DECIDED, "acting": {**ACT, **wrong}}, fail="表演")
        self.step("lock", DECIDED)

    def test_actor_may_hear_mid_sentence_but_not_before_the_cue(self):
        self.start(REQUEST)
        self.step("lock", DECIDED)
        plan = copy.deepcopy(base.PLAN)
        plan["beats"][0].update(lines=[], speech=[])
        plan["beats"].append(
            {
                "unit": 3,
                "end": 5,
                "events": [],
                "lines": [1],
                "serial": [],
                "speech": [0.5],
                "pause": 0,
                "tail": 0,
            }
        )
        plan["beats"][1].update(end=4, serial=[0.5], pause=0, tail=0)
        self.step("plan", plan, fail="表演")
        self.step("plan", base.PLAN)

    def test_draft_has_to_show_chosen_turn_here_and_prove_it(self):
        self.start(REQUEST)
        self.step("lock", DECIDED)
        self.step("plan", base.PLAN)
        slate = self.step("stage", base.SCENE)
        self.assertEqual(slate["direction"]["acting"]["unit"], 2)
        self.assertEqual(slate["direction"]["choice"], base.LOCK["choice"])
        self.step("compile", base.BODY.replace("侧头，", "").replace("抬手", "侧头，抬手"), fail="表演")
        state = self.step("compile", base.BODY)
        self.assertEqual(state["source_check"], "matched")
        self.assertEqual(state["semantic"], "pending")
        self.step("review", base.REVIEW, fail="表演")
        self.step("review", {**PERFORMED, "acting": ["托住细绳", "手托着绳"]}, fail="表演")
        self.step("review", PERFORMED)
        self.assertEqual(self.deliver().strip(), base.BODY)

    def test_silent_performance_can_react_and_pass_the_change_back(self):
        self.start({**base.ORDER, "brief": "学徒先抬手，再托住细绳，最后松手。", "focus": ["performance"]})
        act = {**ACT, "cue": {"event": 1}, "response": 2, "follow": 3, "view": "屈肘"}
        self.step("lock", {**DECIDED, "lines": [], "acting": act})
        plan = copy.deepcopy(base.PLAN)
        plan["beats"][0].update(lines=[], speech=[])
        self.step("plan", plan)
        self.step("stage", base.SCENE)
        self.step("compile", base.TEXT)
        self.step("review", {**PERFORMED, "acting": ["托住细绳，屈肘", "试过铃的分量才收肘，下一镜才松开"]})
        self.assertEqual(self.deliver().strip(), base.TEXT)

    def test_replayed_receipt_expiry_needs_fresh_output_not_a_new_scene(self):
        self.start()
        self.step("lock", base.LOCK)
        with closing(sqlite3.connect(self.runfile)) as db, db:
            job = json.loads(db.execute("SELECT body FROM session").fetchone()[0])["job"]
            old = db.execute("SELECT receipt FROM pages WHERE page=1").fetchone()[0]
            self.assertIn(":", old)
            text = (base.ROOT / "SKILL.md").read_text(encoding="utf8")[:2600]
            payload = [job["run"], job["catalog"], job["request"]["sha"], 1, "SKILL.md", text, 1]
            mark = hashlib.sha256(
                json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
            ).hexdigest()
            db.execute("UPDATE pages SET receipt=? WHERE page=1", ("1:" + mark,))
        info = self.call("resume", self.runfile)
        self.assertEqual(info["missing"], [1])
        self.assertEqual(info["next"], "read")
        self.step("plan", base.PLAN, fail="缺页")
        self.call("read", self.runfile, "--page", "1", raw=True)
        self.step("plan", base.PLAN)

    def test_plain_motion_does_not_require_an_emotional_arc(self):
        state = self.start({**base.ORDER, "brief": "学徒抬手，托住细绳，松手。", "focus": []})
        self.assertNotIn("performance", state["focus"])
        self.step("lock", {**base.LOCK, "lines": []})
