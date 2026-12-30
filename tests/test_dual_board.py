"""The actors' clock begins one second later than the two reference boards."""
import copy
import importlib.util
import json
import sys
import subprocess
from pathlib import Path
import shutil
import struct
import unittest
import zlib

import test_chain as fixture
import test_next_frame as transfer
import test_performance_gate as performance


def png(path, color):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    header = struct.pack(">2I5B", 1280, 720, 8, 2, 0, 0, 0)
    pixels = (b"\x00" + color * 1280) * 720
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


BOARDS = {
    "first": {"A1": ["scene", "门口看作坊全景"], "窗边道具": ["prop", "铜铃缺角和绳结"],
              "侧面": ["reference", "窗台接绳的位置"]},
    "last": {"portrait": "学徒的脸", "front": "灰衣正面", "back": "后领样式"},
}
SHOTS = [
    "学徒抬手，托住细绳，屈肘。" + fixture.LINE + "铜铃落下，挨到指尖，轻晃。",
    "学徒侧头，松手，向门外看。",
]
PARTS = {
    "sections": ["二维手绘，细线平涂。", "学徒穿灰衣。", "门口在右。", "窗格投下蓝灰硬影。",
                 "小幅度收手。", "浮尘缓落。", "无配乐，学徒的叮嘱和两声轻响。", "灰衣保持原色。"],
    "shots": SHOTS,
}


class Boards(unittest.TestCase):
    tool = fixture.Chain.tool
    put = fixture.Chain.put
    raw = fixture.Chain.raw
    call = fixture.Chain.call
    start = fixture.Chain.start
    step = fixture.Chain.step
    deliver = fixture.Chain.deliver

    def setUp(self):
        fixture.Chain.setUp(self)
        png(self.d / "A.png", b"\x11\x52\x61")
        png(self.d / "B.png", b"\x95\x95\x95")
        self.order_b = {
            **performance.REQUEST, "input": "dual-board", "assets": {"first": "A.png", "last": "B.png"},
            "watch": {"铜铃": {"1": "铜铃"}}, "sync": [[1, 2.4]],
        }

    def prepare(self, mode="timed"):
        state = self.start({**self.order_b, "mode": mode})
        self.assertIn("references/dual-board.md", state["docs"])
        self.assertEqual((state["story_seconds"], state["generation_seconds"]), (5, 6))
        self.assertEqual(state["delivery"], "original")
        self.step("lock", performance.DECIDED)
        self.step("plan", fixture.PLAN)
        return state

    def test_timed_adds_two_shots_once_and_keeps_acting_sync_and_assets(self):
        self.prepare()
        self.step("stage", {**fixture.SCENE, "assets": {**BOARDS, "first": "桌面特写。"}}, fail="分格")
        self.step("stage", {**fixture.SCENE, "assets": BOARDS})
        self.step("compile", fixture.BODY, fail="--parts")
        self.step("compile", PARTS, "--parts")
        self.step("review", {**performance.PERFORMED, "viewer": ["灰衣正面", "只引用了角色板"]}, fail="引文")
        self.step("review", performance.PERFORMED)
        out = self.deliver().strip()
        self.assertEqual(self.deliver().strip(), out)
        self.assertEqual([s for s in out.splitlines() if s.startswith("【")],
                         [s for s in fixture.BODY.splitlines() if s.startswith("【")])
        self.assertIn("CUT 01｜00–00.5s\n", out)
        self.assertIn("CUT 02｜00.5–01s\n", out)
        self.assertIn("CUT 03｜01–04s\n硬切全屏", out)
        self.assertIn("CUT 04｜04–06s\n", out)
        self.assertEqual(out.count(fixture.LINE), 1)
        self.assertLess(out.index("场景道具拼图静置半秒"), out.index("角色板静置半秒"))
        self.assertLess(out.index("角色板静置半秒"), out.index(fixture.LINE))
        self.assertNotIn("A.png", out)
        self.assertNotIn("auto_trim", out)
        self.assertIn("窗边道具", out)
        self.assertIn("灰衣正面", out)
        pack = self.call("deliver", self.runfile, "--expect", self.head, "--part", "submission")
        self.assertEqual(pack["prompt"], out)
        self.assertEqual(pack["duration"], 6)
        self.assertFalse(pack["auto_trim"])
        self.assertEqual([m["role"] for m in pack["medias"]], ["start_image", "end_image"])
        self.assertEqual(pack["medias"][1]["path"], str(self.d / "B.png"))
        png(self.d / "B.png", b"\x22\x33\x44")
        self.deliver("改变")

    def test_story_offsets_events_and_rejects_missing_story_evidence(self):
        self.prepare("story")
        self.step("stage", {**fixture.SCENE, "assets": BOARDS})
        parts = {"events": [["接住", "二维手绘。灰衣学徒，门口在右，蓝灰硬影。" + SHOTS[0]],
                            ["放手", SHOTS[1] + "无配乐，只有人声和两声轻响。"]]}
        wrong = copy.deepcopy(parts)
        wrong["events"][0][1] = wrong["events"][0][1].replace(fixture.LINE, "")
        self.step("compile", wrong, "--parts", fail="台词")
        self.step("compile", parts, "--parts")
        self.step("review", performance.PERFORMED)
        out = self.deliver()
        for t in ("00:00—00:00.5", "00:00.5—00:01", "00:01—00:04", "00:04—00:06"):
            self.assertIn(t, out)

    def test_duration_limits_incompatible_inputs_and_duplicate_boards(self):
        for change, error in (
            ({"duration": 45}, "44"), ({"duration": 1}, "44"), ({"lead_in": 1}, "留头"),
            ({"mode": "one-take"}, "双板"), ({"options": {"continuous": True}}, "双板"),
            ({"assets": {"first": "A.png"}}, "首尾帧"),
            ({"assets": {"first": "A.png", "last": "A.png"}}, "不同"),
        ):
            self.call("start", self.runfile, self.put({**self.order_b, **change}), fail=error)
        state = self.start({**self.order_b, "duration": 44}, read=False)
        self.assertEqual(state["generation_seconds"], 45)

    def test_regular_pair_never_gets_a_board_or_extra_second(self):
        state = self.start({**self.order_b, "input": "pair"}, read=False)
        self.assertNotIn("references/dual-board.md", state["docs"])
        self.assertEqual(state["story_seconds"], 5)
        self.assertEqual(state.get("generation_seconds", 5), 5)


@unittest.skipUnless(importlib.util.find_spec("PIL"), "local board assembly requires Pillow")
class Assembly(unittest.TestCase):
    setUp = fixture.Chain.setUp
    put = fixture.Chain.put

    def test_compose_single_sources_with_roles_and_preserve_pixels(self):
        from PIL import Image
        spec = {"size": [1280, 720], "panels": {}}
        for i, (key, role, x, y) in enumerate((("W", "scene", 0, 0), ("P", "prop", 640, 0),
                                               ("R", "reference", 0, 360), ("D", "prop", 640, 360))):
            png(self.d / (key + ".png"), bytes([20, i * 40, 90]))
            spec["panels"][key] = {"file": key + ".png", "role": role,
                                   "use": key + " 用途", "box": [x, y, 640, 360]}
        out = self.d / "A.png"
        def build():
            return subprocess.run([sys.executable, "-IB", "-X", "utf8", fixture.ROOT / "scripts/board.py",
                                  self.put(spec), out], cwd=self.d, capture_output=True, encoding="utf8")
        spec["panels"]["D"]["box"][0] = 638
        self.assertIn("重叠", build().stderr)
        self.assertFalse(out.exists())
        spec["panels"]["D"]["box"][0] = 640
        r = build()
        self.assertEqual(r.returncode, 0, r.stderr)
        info = json.loads(r.stdout)
        self.assertEqual(info["first"]["R"], ["reference", "R 用途"])
        self.assertTrue(Path(info["manifest"]).is_file())
        with Image.open(out) as im:
            self.assertEqual(im.getpixel((801, 425))[:3], (20, 120, 90))
        self.assertNotEqual(build().returncode, 0)
        out = self.d / "按行.png"
        for panel in spec["panels"].values():
            del panel["box"]
        spec["rows"] = [["W"], ["P", "D", "R"]]
        r = build()
        self.assertEqual(r.returncode, 0, r.stderr)
        layout = json.loads(Path(json.loads(r.stdout)["manifest"]).read_text(encoding="utf8"))
        self.assertLess(layout["slots"]["W"]["box"][1], layout["slots"]["P"]["box"][1])
        self.assertLess(layout["slots"]["D"]["box"][0], layout["slots"]["R"]["box"][0])


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe") and importlib.util.find_spec("PIL"),
                     "synthetic fixtures require FFmpeg and Pillow")
class Continuation(unittest.TestCase):
    setUp = transfer.Bridge.setUp
    tool = fixture.Chain.tool
    put = fixture.Chain.put
    raw = fixture.Chain.raw
    call = fixture.Chain.call
    start = fixture.Chain.start
    step = fixture.Chain.step
    media = transfer.Bridge.media
    command = transfer.Bridge.command
    propose = transfer.Bridge.propose
    take = transfer.Bridge.take
    finish = transfer.Bridge.finish

    def test_replace_any_scene_or_prop_slot_without_repainting_the_rest(self):
        for i, key in enumerate(("room", "prop", "hd", "board", "portrait"), 1):
            png(self.d / (key + ".png"), bytes([i * 30, 30, 90]))
        spec = {**transfer.SPEC, "at": 1.2, "layout": "dual-board", "refs": {
            "first": ["room.png", "作坊场景与道具拼图"], "last": ["portrait.png", "学徒角色板"]},
            "replace": {"panel": "A1", "role": "scene", "box": [0, 0, 640, 360], "label": [0, 0, 32, 16]}}
        self.propose({**spec, "at": 0.6}, fail="正片")
        self.propose({**spec, "replace": {**spec["replace"], "role": "character"}}, fail="角色")
        self.propose({**spec, "replace": {**spec["replace"], "box": [0, 0, 3000, 400]}}, fail="越界")
        def replace(name):
            key = spec["replace"] if isinstance(spec["replace"], str) else spec["replace"]["panel"]
            self.assertIn(key, self.propose(spec)["message"])
            self.assertFalse((self.folder / "selected.png").exists())
            self.take("不同意", fail="同意")
            request = self.take()
            self.assertIn(key, request["prompt"])
            self.assertEqual(len(request["images"]), 1)
            second = self.finish(self.d / name)
            self.assertEqual(second["state"], "need_board_review")
            checked = {**transfer.ACCEPT, "panels": ["目标格合格", "其余格与角色板未变"]}
            self.finish(self.d / "board.png", checked, fail="拼图")
            return self.finish(Path(second["board_path"]), checked)
        # A local layout permits selection by a real panel id, without coordinates in the proposal.
        import hashlib

        manual = spec["replace"]
        metadata = {"slots": {"A1": manual, "窗边道具":
                    {"panel": "窗边道具", "role": "prop", "box": [640, 360, 640, 360]}},
                    "output": {"sha": hashlib.sha256((self.d / "room.png").read_bytes()).hexdigest()}}
        self.put(metadata, "room.png.json")
        self.propose({**spec, "replace": "不存在的格"}, fail="分格")
        spec["replace"] = "A1"
        first = replace("hd.png")
        self.assertEqual(first["last"], str(self.d / "portrait.png"))
        spec["refs"]["first"][0] = first["first"]
        spec["previous"] = str(self.folder)
        spec["replace"] = "窗边道具"
        self.folder = self.d / "二次"
        final = replace("prop.png")
        pixels = subprocess.check_output(["ffmpeg", "-v", "error", "-i", final["first"],
                                          "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"])
        for x, y, red in ((0, 0, 30), (110, 90, 90), (700, 80, 30), (700, 400, 60)):
            self.assertEqual(pixels[3 * (y * 1280 + x)], red)
        order = {**fixture.ORDER, "handoff": self.folder.name, "input": "dual-board",
                 "assets": {"first": final["first"], "last": "portrait.png", "after": self.source.name}}
        self.call("start", self.runfile, self.put({**order, "input": "pair"}), fail="双板")
        self.call("start", self.runfile, self.put({**order, "assets": {**order["assets"], "last": "board.png"}}), fail="角色板")
        self.start(order)
        self.step("lock", fixture.LOCK)
        self.step("plan", fixture.PLAN)
        self.step("stage", {**fixture.SCENE, "assets": {**BOARDS, "after": "已核实的上段"}})
        self.step("compile", PARTS, "--parts")
        png(self.d / "hd.png", b"\x80\x40\x10")
        self.call("resume", self.runfile, fail="改变")
