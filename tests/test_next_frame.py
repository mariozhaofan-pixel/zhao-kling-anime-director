"""Synthetic media only. Never open a project, invoke ImageGen or submit a job."""

import copy
import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

import test_chain as base

TOOL = base.ROOT / "scripts/next_frame.py"
SPEC = {
    "source_unit": "铜铃/E01/S01",
    "unit": "铜铃/E01/S02",
    "video": "source.mkv",
    "use": [0.2, 1.8],
    "at": 0.6,
    "reason": "这一拍手未挡脸，末尾只剩背影",
    "observed": "剪点手已抬起，铃仍在下落",
    "carry": "灰衣",
    "opening": "托住细绳",
    "keep": ["细线平涂", "袖口蓝边", "右手三指朝上"],
    "change": "只补压缩掉的线端，按出点续手势",
    "layout": "single",
    "refs": {},
    "min_size": [96, 64],
}
ACCEPT = {
    "style": "外轮廓和衣褶均保持原有细线",
    "identity": "领口、袖口与母图吻合",
    "pose": "右手朝上，三指仍朝绳下方",
    "space": "木门仍在右侧，光从左入",
    "verdict": "pass",
}


@unittest.skipUnless(
    shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg unavailable for synthetic fixture"
)
class Bridge(unittest.TestCase):
    tool = base.Chain.tool
    put = base.Chain.put
    raw = base.Chain.raw
    call = base.Chain.call
    step = base.Chain.step
    start = base.Chain.start
    deliver = base.Chain.deliver

    def setUp(self):
        base.Chain.setUp(self)
        self.folder = self.d / "决策"
        self.source = self.d / SPEC["video"]
        self.media(self.source, "testsrc2=size=160x90:rate=5:duration=2", "-c:v", "ffv1")

    def media(self, out, pattern, *args):
        subprocess.run(
            ["ffmpeg", "-v", "error", "-nostdin", "-f", "lavfi", "-i", pattern, *args, str(out)],
            check=True,
            timeout=20,
            capture_output=True,
        )

    def sample(self, name="hd.png", color="blue", size="1280x720"):
        p = self.d / name
        self.media(p, f"color={color}:s={size}", "-frames:v", "1")
        return p

    def command(self, action, *args, fail=None):
        r = subprocess.run(
            [sys.executable, "-IB", "-X", "utf8", TOOL, action, self.folder, *map(str, args)],
            cwd=self.d,
            capture_output=True,
            encoding="utf8",
            timeout=30,
        )
        self.assertNotIn("Traceback", r.stderr)
        if fail:
            self.assertNotEqual(r.returncode, 0)
            self.assertIn(fail, r.stderr)
            self.assertFalse(r.stdout)
            return
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def propose(self, spec=SPEC, fail=None):
        s = self.command("propose", self.put(spec), fail=fail)
        if s:
            self.ticket = s["ticket"]
        return s

    def take(self, reply="同意", ticket=None, fail=None):
        r = self.command("take", "--expect", ticket or self.ticket, "--reply", reply, fail=fail)
        if r:
            self.ticket = r["ticket"]
        return r

    def finish(self, img, review=ACCEPT, fail=None):
        r = self.command("finish", img, self.put(review), "--expect", self.ticket, fail=fail)
        if r:
            self.ticket = r["ticket"]
        return r

    def test_proposal_explains_before_extraction_and_refuses_silence_or_negation(self):
        s = self.propose()
        self.assertIn("00:00:00.600", s["message"])
        self.assertIn(SPEC["reason"], s["message"])
        self.assertIn("ImageGen", s["message"])
        self.assertEqual(s["state"], "await_user")
        self.assertEqual([p.name for p in self.folder.iterdir()], ["proposal.json"])
        self.take("", fail="同意")
        self.take("不同意", fail="同意")
        self.take("同意，不要用 ImageGen", fail="同意")
        self.take(ticket="another", fail="方案")
        self.assertFalse(list(self.folder.glob("*.png")))

    def test_wrong_clip_end_crop_or_same_segment_do_not_start(self):
        for bad in (
            {"at": 1.8},
            {"at": 0.1},
            {"use": [1.0, 2.1]},
            {"crop": [140, 0, 30, 20]},
            {"crop": [0, 0, 0, 20]},
            {"unit": SPEC["source_unit"]},
            {"layout": "board"},
            {"reason": ""},
        ):
            self.propose({**SPEC, **bad}, fail="方案")
        self.assertFalse(self.folder.exists())

    def test_changed_clip_or_proposal_invalidates_consent(self):
        self.propose()
        saved = self.source.read_bytes()
        self.source.write_bytes(saved + b"another")
        self.take(fail="改变")
        self.source.write_bytes(saved)
        q = self.folder / "proposal.json"
        q.write_text(q.read_text(encoding="utf8").replace("背影", "眼睛"), encoding="utf8")
        self.take(fail="方案")
        self.assertFalse(list(self.folder.glob("*.png")))

    def test_targeted_crop_only_and_single_use(self):
        r = self.propose({**SPEC, "crop": [11, 6, 75, 59]})
        self.assertIn("75", r["message"])
        t = self.take()
        self.assertEqual(t["size"], [75, 59])
        self.assertEqual(t["pts"], 0.6)
        self.assertEqual(t["index"], 3)
        self.assertEqual(t["state"], "need_hd")
        self.assertIn("袖口蓝边", t["prompt"])
        self.assertIn("托住细绳", t["prompt"])
        self.assertEqual(len(list(self.folder.glob("*.png"))), 1)
        self.take(ticket=r["ticket"], fail="已")
        self.finish(Path(t["images"][0]), fail="原图")
        self.finish(self.sample("tiny.png", size="40x36"), fail="尺寸")
        self.finish(self.sample(), {**ACCEPT, "verdict": "fail"}, fail="复核")
        r = self.finish(self.d / "hd.png")
        self.assertEqual(r["state"], "ready")
        self.finish(self.d / "hd.png", fail="已")

    def prepare(self, board=False):
        spec = copy.deepcopy(SPEC)
        if board:
            self.sample("room.png", "red")
            spec.update(layout="board", refs={"门口": ["room.png", "只锁门框与光向"]})
        self.propose(spec)
        self.take()
        r = self.finish(self.sample())
        if board:
            self.assertEqual(r["state"], "need_board")
            self.assertEqual(len(r["images"]), 2)
            self.assertIn("门框", r["prompt"])
            self.assertFalse((self.folder / "ready.json").exists())
            boardfile = self.sample("board.png", "green")
            self.finish(boardfile, fail="逐格")
            r = self.finish(boardfile, {**ACCEPT, "panels": ["首格手势朝上", "次格门框朝右"]})
        self.assertEqual(r["state"], "ready")
        return {
            **base.ORDER,
            "input": "first",
            "handoff": self.folder.name,
            "assets": {"after": self.source.name, "first": r["first"]},
        }

    def staged(self, order):
        self.start(order)
        self.step("lock", base.LOCK)
        self.step("plan", base.PLAN)
        self.step("stage", {**base.SCENE, "assets": {"after": "前段实际动作", "first": "下一段首帧"}})

    def test_hd_ready_bound_to_next_segment_first_action_and_original_file(self):
        order = self.prepare()
        self.call("start", self.runfile, self.put({**order, "unit": "另一个段"}), fail="段")
        self.call(
            "start",
            self.runfile,
            self.put({**order, "assets": {**order["assets"], "first": str(self.sample("wrong.png", "red"))}}),
            fail="首帧",
        )
        self.staged(order)
        self.step(
            "compile",
            base.BODY.replace("学徒穿灰衣", "学徒穿蓝衣").replace("灰衣保持", "蓝衣保持"),
            fail="接续",
        )
        freeze = self.step("compile", base.BODY)
        self.assertEqual(freeze["warnings"], ["首帧模式下请核对第一拍与实图的姿势和取景是否衔接。"])
        self.step("review", base.REVIEW, fail="提醒")
        self.step(
            "review",
            {**base.REVIEW, "warnings": ["此测试仅用合成色块核验文件和开场约束，不代表真实画面已验证"]},
        )
        self.assertEqual(self.deliver().strip(), base.BODY)
        self.source.write_bytes(b"replacement")
        self.deliver("改变")

    def test_unfinished_and_wrong_opening_are_blocked(self):
        self.propose({**SPEC, "opening": "向门外看"})
        self.take()
        order = {
            **base.ORDER,
            "input": "first",
            "handoff": self.folder.name,
            "assets": {"after": self.source.name, "first": str(self.sample())},
        }
        self.call("start", self.runfile, self.put(order), fail="ready")
        self.finish(self.d / "hd.png")
        self.staged(order)
        self.step("compile", base.BODY, fail="接续")

    def test_numbered_board_must_reach_the_right_opening_and_cannot_masquerade_as_one_take(self):
        order = self.prepare(True)
        self.call("start", self.runfile, self.put({**order, "mode": "one-take"}), fail="拼图")
        self.staged(order)
        self.step("compile", base.BODY, fail="拼图")
        correct = base.BODY.replace(
            "学徒穿灰衣。", "首帧为编号拼图。第1格定学徒起势，学徒穿灰衣。第2格定门框与光向。"
        )
        correct = correct.replace("学徒抬手", "第0秒硬切，全屏进入第1格，分隔线与编号消失。学徒抬手")
        self.step("compile", correct.replace("进入第1格", "进入第2格"), fail="拼图")
        self.step("compile", correct)
        self.step("review", base.REVIEW)
        self.assertEqual(self.deliver().strip(), correct)
        (self.d / "room.png").write_bytes(b"changed")
        self.deliver("改变")

    def test_no_hidden_substitution_after_extraction(self):
        self.propose()
        t = self.take()
        Path(t["images"][0]).write_bytes(b"substitution")
        self.finish(self.sample(), fail="改变")

    def test_proposal_replay_cannot_take_a_second_frame(self):
        old = self.propose()
        self.take()
        self.propose(fail="已")
        self.take(ticket=old["ticket"], fail="已")
