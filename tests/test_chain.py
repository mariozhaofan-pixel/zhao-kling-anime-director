"""Run the actual entry point in fresh processes. These tests never use a real project."""

import copy
import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

from test_nine_support import TEXT

ROOT = Path(__file__).resolve().parents[1]
LINE = "学徒：“慢点，别踩边上。”"
BODY = TEXT.replace("屈肘。", "屈肘。" + LINE).replace("仅两声轻响", "学徒的轻声叮嘱和两声轻响")
ORDER = {
    "unit": "铜铃/E01/S02",
    "mode": "timed",
    "duration": 5,
    "input": "text",
    "brief": "学徒先抬手，再托住细绳，最后松手。原词不改：" + LINE + "不许有红伞。",
    "required": ["抬手", "托住细绳", "松手"],
    "forbidden": ["红伞"],
    "focus": ["drama"],
}
LOCK = {
    "roles": ["学徒"],
    "events": [["抬手", "抬手"], ["托住细绳", "托住细绳"], ["松手", "松手"]],
    "lines": [["学徒", "慢点，别踩边上。"]],
    "ban": ["红伞"],
    "choice": "让放手发生在听见铃响以后",
    "criteria": ["能看到手和绳分开"],
}
PLAN = {
    "beats": [
        {
            "unit": 1,
            "end": 3,
            "events": [1, 2],
            "lines": [1],
            "serial": [0.4, 0.5],
            "speech": [1.4],
            "pause": 0.2,
            "tail": 0,
        },
        {
            "unit": 2,
            "end": 5,
            "events": [3],
            "lines": [],
            "serial": [1],
            "speech": [],
            "pause": 0.25,
            "tail": 0.75,
        },
    ]
}
SCENE = {
    "space": "门口在右",
    "camera": "向门外看",
    "roles": {"学徒": ["抬手", "松手"]},
    "props": {"铜铃": ["落下", "轻晃"]},
    "assets": {},
    "light": "蓝灰硬影",
    "sound": "两声轻响",
}
REVIEW = {
    "verdict": "pass",
    "viewer": ["学徒侧头，松手", "视线跟手离开细绳，第二响才转向门口"],
    "continuity": ["托住细绳", "手指先承重，下一镜松开，铃仍有余势"],
    "criteria": [["侧头，松手", "手先托住再放开，前后两幅可比"]],
    "warnings": [],
}


class Chain(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix="可灵 门禁 ")
        self.addCleanup(t.cleanup)
        self.d = Path(t.name)
        self.runfile = self.d / "S02.db"
        self.root = ROOT
        self.n = 0

    @property
    def tool(self):
        return self.root / "scripts/kling_chain.py"

    def put(self, value, name=None):
        self.n += 1
        p = self.d / (name or f"资料{self.n}.json")
        p.write_text(
            value if isinstance(value, str) else json.dumps(value, ensure_ascii=False), encoding="utf-8"
        )
        return p

    def raw(self, *args):
        return subprocess.run(
            [sys.executable, "-X", "utf8", "-IB", self.tool, *map(str, args)],
            cwd=self.d,
            encoding="utf-8",
            capture_output=True,
            timeout=45,
        )

    def call(self, *args, fail=None, raw=False):
        p = self.raw(*args)
        log = (p.stderr + p.stdout)[:1300]
        self.assertNotIn("Traceback", log)
        if fail is not None:
            self.assertNotEqual(p.returncode, 0, log)
            self.assertIn(fail, log)
            self.assertNotIn("学徒侧头，松手，向门外看。", p.stdout)
            return p
        self.assertEqual(p.returncode, 0, log)
        return p.stdout if raw else json.loads(p.stdout)

    def start(self, order=ORDER, read=True):
        self.order = self.put(order)
        r = self.call("start", self.runfile, self.order)
        self.head = r["head"]
        if read:
            self.call("read", self.runfile, "--all", raw=True)
        return r

    def step(self, action, doc, *args, fail=None):
        r = self.call(action, self.runfile, self.put(doc), "--expect", self.head, *args, fail=fail)
        if not fail:
            self.head = r["head"]
        return r

    def staged(self, order=ORDER):
        self.start(order)
        for action, doc in (("lock", LOCK), ("plan", PLAN), ("stage", SCENE)):
            self.step(action, doc)

    def deliver(self, fail=None):
        return self.call("deliver", self.runfile, "--expect", self.head, raw=True, fail=fail)

    def isolated(self):
        self.root = self.d / "skill"
        self.root.mkdir()
        for folder in ("scripts", "references"):
            shutil.copytree(ROOT / folder, self.root / folder)
        shutil.copy2(ROOT / "SKILL.md", self.root / "SKILL.md")

    def test_named_headings_and_old_numbered_drafts(self):
        # Deliver the same payload for either source format. Preserve inline text and CUT labels.
        body = BODY.replace("浮尘缓落。", "浮尘缓落。木箱上印着【01｜全局画风锁定】。")
        titles = [s for s in body.splitlines() if s.startswith("【")]
        self.assertEqual(len(titles), 9)
        numbers = {title: f"【{i:02d}｜{title[1:]}" for i, title in enumerate(titles, 1)}
        old = "\n".join(numbers.get(line, line) for line in body.splitlines())
        swapped = {titles[5]: titles[6], titles[6]: titles[5]}
        self.staged()
        for malformed in (
            old.replace("【02｜", "【03｜"),
            old.replace("【02｜", "【"),
            body.replace(titles[2], titles[3]),
            body.replace(titles[4], ""),
            "\n".join(swapped.get(line, line) for line in body.splitlines()),
        ):
            self.step("compile", malformed, fail="格式或专项检查失败")
        result = self.step("compile", old)
        self.assertEqual(result["characters"], len(body))
        self.step("review", {**REVIEW, "viewer": ["灰衣保持原色", "这句话只在禁项里出现"]}, fail="引文")
        self.step("review", REVIEW)
        self.assertEqual(self.deliver().strip(), body)
        original = self.put(old)
        permit = {"sha256": hashlib.sha256(original.read_bytes()).hexdigest(),
                  "changes": [["蓝灰硬影", "蓝紫硬影"]], "reason": "只换灯色"}
        patch = self.call("patch", original, self.put(permit), self.put(old.replace("蓝灰硬影", "蓝紫硬影")))
        self.assertEqual(patch["checked"], ["04"])

    def test_first_page_cannot_unlock_even_with_manual_read_flag(self):
        r = self.start(read=False)
        self.assertGreater(r["pages"], 1)
        page = self.call("read", self.runfile, "--page", 1, raw=True)
        self.assertIn("可灵 4.5 动漫导演", page)
        self.assertIn("MORE", page)
        self.step("lock", {**LOCK, "read": True}, fail="缺页")
        self.call("read", self.runfile, "--page", 1, raw=True)
        self.assertEqual(self.call("resume", self.runfile)["covered"], 1)
        self.step("lock", LOCK, fail="缺页")
        self.deliver("阶段")

    def test_missing_truncated_or_updated_rules(self):
        self.isolated()
        target = self.root / "references/nine-sections.md"
        target.write_text("只有开头", encoding="utf-8")
        self.call("start", self.runfile, self.put(ORDER), fail="nine-sections.md")
        target.unlink()
        self.call("start", self.runfile, self.put(ORDER), fail="nine-sections.md")
        shutil.copy2(ROOT / "references/nine-sections.md", target)
        self.start()
        target.write_text(target.read_text(encoding="utf-8") + "换版", encoding="utf-8")
        self.step("lock", LOCK, fail="nine-sections.md")
        shutil.copy2(ROOT / "references/nine-sections.md", target)
        skill = self.root / "SKILL.md"
        skill.write_text(
            skill.read_text(encoding="utf-8").replace('version: "', 'version: "9'), encoding="utf-8"
        )
        self.step("lock", LOCK, fail="SKILL.md")

    def test_user_rules_and_source_can_expire(self):
        self.put("不许有红伞。", "规则.md")
        self.put(LINE, "剧本.txt")
        self.start({**ORDER, "rules": ["规则.md"], "script": "剧本.txt"})
        self.step("lock", LOCK)
        self.put("新内容", "规则.md")
        self.step("plan", PLAN, fail="规则.md")
        self.put("不许有红伞。", "规则.md")
        self.put("新内容", "剧本.txt")
        self.step("plan", PLAN, fail="剧本.txt")

    def test_deleting_a_receipt_after_lock_is_not_a_pass(self):
        self.staged()
        with closing(sqlite3.connect(self.runfile)) as db, db:
            db.execute("DELETE FROM pages WHERE page=1")
        self.step("compile", BODY, fail="缺页")

    def test_compile_requires_concrete_predecessors(self):
        self.start()
        self.step("compile", BODY, fail="阶段")
        self.step("lock", {**LOCK, "choice": ""}, fail="choice")
        self.step("lock", {**LOCK, "lines": []}, fail="台词")
        self.step("lock", {**LOCK, "ban": []}, fail="禁项")
        self.step("lock", {**LOCK, "events": LOCK["events"][:2]}, fail="松手")
        self.step("lock", LOCK)
        self.step("compile", BODY, fail="阶段")
        self.step("plan", {"beats": []}, fail="beats")
        self.step("plan", PLAN)
        self.step("compile", BODY, fail="阶段")
        for field in ("space", "camera", "light", "sound", "roles", "assets", "props"):
            self.step("stage", {k: v for k, v in SCENE.items() if k != field}, fail=field)

    def test_budget_and_real_time_order_are_consumed(self):
        self.start()
        self.step("lock", LOCK)
        for key, value, error in [
            ("serial", [1, 1], "预算"),
            ("speech", [], "对白"),
            ("events", [2, 1], "事件"),
            ("tail", 2, "预算"),
            ("pause", -1, "pause"),
            ("overlap", 9, "overlap"),
        ]:
            bad = copy.deepcopy(PLAN)
            bad["beats"][0][key] = value
            self.step("plan", bad, fail=error)
        self.step("plan", PLAN)
        self.step("stage", SCENE)
        self.step("compile", BODY.replace("00–03", "00–02").replace("03–05", "02–05"), fail="时间")

    def test_structurally_valid_forgery_is_rejected(self):
        self.staged()
        for a, b, word in [
            (LINE, "", "台词"),
            ("抬手，托住细绳", "托住细绳，抬手", "事件"),
            ("松手，", "", "事件"),
            ("松手，", "没有松手，", "事件"),
            ("松手，向门外看。", "向门外看。", "事件"),
            ("灰衣", "灰衣持红伞", "红伞"),
            ("蓝灰硬影", "暖光", "light"),
            ("学徒：“", "路人：“", "台词"),
        ]:
            with self.subTest(remove=a):
                self.step("compile", BODY.replace(a, b), fail=word)
        self.step(
            "compile", BODY.replace("松手，", "").replace("灰衣保持原色", "松手，灰衣保持原色"), fail="事件"
        )
        self.deliver("阶段")

    def test_formal_delivery_requires_evidence_and_only_emits_payload(self):
        self.staged()
        result = self.step("compile", BODY)
        self.assertEqual(result["format"], "passed")
        self.assertEqual(result["semantic"], "pending")
        self.deliver("阶段")
        self.step("review", {"verdict": "pass"}, fail="viewer")
        self.step("review", {**REVIEW, "viewer": ["不存在的画面", "不是原文"]}, fail="引文")
        done = self.step("review", REVIEW)
        self.assertEqual(
            (done["workflow"], done["semantic"], done["footage"]), ("passed", "director_attested", "unverified")
        )
        self.assertEqual(self.deliver().strip(), BODY)
        self.put("换掉委托", self.order.name)
        self.deliver("委托")

    def test_resume_is_scoped_and_cannot_reuse_another_unit(self):
        self.staged()
        head = self.head
        old = self.runfile
        self.runfile = self.d / "S03.db"
        self.start({**ORDER, "unit": "铜铃/E01/S03"}, read=False)
        self.assertNotEqual(self.head, head)
        self.assertEqual(self.call("resume", self.runfile)["covered"], 0)
        self.call("compile", self.runfile, self.put(BODY), "--expect", head, fail="任务")
        self.step("lock", LOCK, fail="缺页")
        self.call("start", old, self.order, fail="存在")
        self.assertEqual(self.call("resume", old)["next"], "compile")

    def test_concurrent_transition_has_one_winner(self):
        self.start()
        args = ("lock", self.runfile, self.put(LOCK), "--expect", self.head)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: self.raw(*args), range(2)))
        self.assertEqual(sum(p.returncode == 0 for p in results), 1)
        self.assertEqual(self.call("resume", self.runfile)["next"], "plan")

    def test_micro_is_exact_and_light(self):
        old = self.put(BODY, "采用稿.txt")
        permit = self.put(
            {
                "sha256": hashlib.sha256(old.read_bytes()).hexdigest(),
                "changes": [["蓝灰硬影", "蓝紫硬影"]],
                "reason": "只调这一处影色",
            }
        )
        new = BODY.replace("蓝灰硬影", "蓝紫硬影")
        r = self.call("patch", old, permit, self.put(new))
        self.assertEqual(r["scope"], "local")
        self.assertEqual(r["workflow"], "not_run")
        self.call("patch", old, permit, self.put(new.replace(LINE, "")), fail="授权")
        self.assertFalse(self.runfile.exists())

    def test_route_consult_and_local_never_create_state(self):
        for kind in ("consult", "local", "mj"):
            r = self.call("start", self.runfile, self.put({"kind": kind, "brief": "只改灯色"}))
            self.assertEqual(r["scope"], "light")
            self.assertFalse(self.runfile.exists())

    def test_specialties_follow_the_request_without_loading_everything(self):
        for i, (brief, need) in enumerate(
            [
                ("两个人的安静文戏", ["acting-and-sound"]),
                ("三人群戏", ["staging-and-animation"]),
                ("跨屋顶追逐坠落", ["action-readability"]),
                ("高密度战斗", ["combat-workflow", "feature-combat", "object-review"]),
                ("参考图只作色彩依据", ["input-and-delivery"]),
                ("精确续写上一段", ["mario-rehearsal"]),
                ("翻唱，按原轨对口型", ["song-timing", "acting-and-sound"]),
            ]
        ):
            self.runfile = self.d / f"route{i}.db"
            r = self.start({**ORDER, "brief": brief, "focus": [], "required": [], "forbidden": []}, read=False)
            self.assertTrue(all(f"references/{key}.md" in r["docs"] for key in need), r)
            self.assertLess(len(r["docs"]), 18)
            if i == 0:
                self.assertNotIn("combat", r["focus"])

    def test_all_seven_preserve_the_selected_delivery(self):
        acting = "工匠拉绳，木铃撞墙。"
        setup = "二维手绘，窗在左，斜光。"
        sound = "无配乐，听见咔响。"
        camera = "固定近景"
        modes = ("timed", "story", "bomb", "causal", "one-take", "audio-driven", "json")
        for mode in modes:
            with self.subTest(mode=mode):
                self.runfile = self.d / (mode + ".db")
                self.start(
                    {
                        "unit": "门/" + mode,
                        "input": "text",
                        "mode": mode,
                        "duration": 3,
                        "brief": "工匠拉绳，木铃撞墙。",
                    }
                )
                self.step(
                    "lock",
                    {
                        "roles": ["工匠"],
                        "events": [["拉绳", "拉绳"], ["撞墙", "撞墙"]],
                        "lines": [],
                        "ban": [],
                        "choice": "手在铃的左边，绳子先直",
                        "criteria": ["看清谁在拉"],
                    },
                )
                self.step(
                    "plan",
                    {
                        "beats": [
                            {
                                "unit": 1,
                                "end": 3,
                                "events": [1, 2],
                                "lines": [],
                                "serial": [1, 0.8],
                                "speech": [],
                                "pause": 0.2,
                                "tail": 1,
                            }
                        ]
                    },
                )
                self.step(
                    "stage",
                    {
                        "roles": {"工匠": ["拉绳", "撞墙"]},
                        "props": {"木铃": ["木铃", "撞墙"]},
                        "assets": {},
                        "camera": camera,
                        "light": "斜光",
                        "space": "窗在左",
                        "sound": "咔响",
                    },
                )
                prose = setup + camera + "。" + acting + sound
                extra = []
                if mode == "timed":
                    draft = {
                        "sections": [
                            setup,
                            "工匠，灰袖，手牵木铃。",
                            "窗在左。",
                            "斜光。",
                            "绳子抽紧。",
                            "尘屑飘。",
                            sound,
                            "保持灰袖。",
                        ],
                        "shots": [camera + "。" + acting],
                    }
                    extra = ["--parts"]
                elif mode == "story":
                    draft = {"events": [["绳直", prose]]}
                    extra = ["--parts"]
                elif mode == "json":
                    draft = {
                        "meta": {"duration_seconds": 3, "input_mode": "text"},
                        "world": {"layout": setup},
                        "characters": {"角色": "工匠"},
                        "shots": [{"time": "0-3s", "camera": camera, "action_chain": acting}],
                        "audio": sound,
                        "constraints": [],
                    }
                else:
                    draft = ("一镜到底。" if mode == "one-take" else "") + prose
                summary = self.step("compile", draft, *extra)
                self.assertFalse(summary["warnings"])
                self.step(
                    "review",
                    {
                        "verdict": "pass",
                        "viewer": ["拉绳", "先见手，视线被绳引向铃"],
                        "continuity": ["撞墙", "拉力导致木铃摆碰墙面"],
                        "criteria": [["工匠拉绳", "工匠与绳在一处"]],
                        "warnings": [],
                    },
                )
                out = self.deliver().strip()
                if mode == "timed":
                    self.assertIn("CUT 01｜00–03s", out)
                elif mode == "story":
                    self.assertIn("00:00—00:03｜绳直", out)
                elif mode == "json":
                    self.assertEqual(json.loads(out), draft)
                else:
                    self.assertEqual(out, draft)

    def test_rewind_keeps_earlier_evidence_but_invalidates_downstream(self):
        self.staged()
        self.step("compile", BODY)
        self.step("review", REVIEW)
        old = self.head
        r = self.call("rewind", self.runfile, "--to", "stage", "--expect", old)
        self.assertEqual(r["next"], "stage")
        self.assertEqual(r["pages"], r["covered"])
        self.head = r["head"]
        self.step("stage", SCENE)
        self.call("deliver", self.runfile, "--expect", old, fail="任务")
        self.deliver("阶段")

    def test_unavailable_means_no_fallback_and_no_overwrite(self):
        self.staged()
        self.step("compile", BODY)
        self.step("review", REVIEW)
        out = self.put("原件", "交付稿.txt")
        p = self.raw("deliver", self.runfile, "--expect", self.head, "--out", out)
        self.assertNotEqual(p.returncode, 0)
        self.assertEqual(out.read_text(encoding="utf-8"), "原件")
        self.assertFalse(p.stdout)

    def test_actual_reference_and_file_replacement(self):
        import struct

        frame = self.d / "首帧.png"
        frame.write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", 1600, 900))
        pic = {**ORDER, "input": "first", "assets": {"first": "首帧.png"}}
        self.start(pic)
        self.step("lock", LOCK)
        self.step("plan", PLAN)
        self.step("stage", SCENE, fail="assets")
        self.step("stage", {**SCENE, "assets": {"first": "首帧锁定学徒的灰衣与窗格"}})
        self.step("compile", BODY.replace("学徒穿灰衣", "承接提供的首帧，学徒穿灰衣"))
        frame.write_bytes(b"changed")
        self.step("review", REVIEW, fail="首帧.png")

    def test_quoted_lines_cannot_move_between_cuts_or_hide_in_notes(self):
        self.staged()
        self.step("compile", BODY.replace(LINE, "").replace("学徒侧头", LINE + "学徒侧头"), fail="台词")
        self.step("compile", BODY.replace(LINE, "").replace("学徒穿灰衣", LINE + "学徒穿灰衣"), fail="台词")
        self.step(
            "compile", BODY.replace("松手，", "").replace("向门外看。", "说着“松手”，向门外看。"), fail="事件"
        )

    def test_declared_locks_need_actual_coverage_not_glosses(self):
        self.start()
        self.step(
            "lock",
            {**LOCK, "events": [["抬手", "学徒"], ["托住细绳", "托住细绳"], ["松手", "松手"]]},
            fail="抬手",
        )
        self.step("lock", {**LOCK, "events": list(reversed(LOCK["events"]))}, fail="顺序")
        self.step("lock", LOCK)
        self.step("plan", PLAN)
        self.step("stage", SCENE)
        self.step("compile", BODY.replace("松手，", "并没有松手，"), fail="事件")

    def test_repetition_in_one_script_cannot_collapse_to_one_line(self):
        self.start({**ORDER, "brief": ORDER["brief"] + "\n" + LINE})
        self.step("lock", LOCK, fail="台词")

    def test_exposed_pages_and_stale_receipt_have_task_identity(self):
        self.start(read=False)
        self.call("read", self.runfile, "--page", "1", raw=True)
        info = self.call("resume", self.runfile)
        self.assertEqual(info["coverage"]["SKILL.md"]["seen"], [1])
        self.assertEqual(
            info["coverage"]["SKILL.md"]["sha256"],
            hashlib.sha256((ROOT / "SKILL.md").read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        )
        with closing(sqlite3.connect(self.runfile)) as db:
            receipt = db.execute("SELECT * FROM pages WHERE page=1").fetchone()
        self.runfile = self.d / "other.db"
        self.start(read=False)
        with closing(sqlite3.connect(self.runfile)) as db, db:
            db.execute("INSERT INTO pages VALUES (?,?)", receipt)
        self.call("resume", self.runfile, fail="凭据")

    def test_missing_page_cancels_completed_status(self):
        self.staged()
        self.step("compile", BODY)
        self.step("review", REVIEW)
        with closing(sqlite3.connect(self.runfile)) as db, db:
            db.execute("DELETE FROM pages WHERE page=1")
        r = self.call("resume", self.runfile)
        self.assertNotEqual(r["workflow"], "passed")
        self.assertEqual(r["next"], "read")
        self.deliver("缺页")

    def test_no_spare_lines_and_plain_screenplay_cues(self):
        self.put("学徒：慢点，别踩边上。", "台本.txt")
        self.start(
            {**ORDER, "brief": "学徒先抬手，再托住细绳，最后松手。", "script": "台本.txt", "closed_lines": True}
        )
        self.step("lock", {**LOCK, "lines": []}, fail="台词")
        self.step("lock", {**LOCK, "lines": LOCK["lines"] + [["学徒", "等等。"]]}, fail="台词")
        self.step("lock", LOCK)
        self.step("plan", PLAN)
        self.step("stage", SCENE)
        self.step("compile", BODY.replace(LINE, LINE + "学徒：“等等。”"), fail="台词")
        self.step("compile", BODY.replace(LINE, LINE + LINE), fail="台词")
        self.step("compile", BODY)

    def test_project_only_key_object_must_remain_identifiable_in_selected_cuts(self):
        watch = {"铜铃": {"1": "铜铃", "2": ["缺角", "铜铃"]}}
        order = {**ORDER, "watch": watch}
        r = self.start(order)
        self.assertIn("references/production-continuity.md", r["docs"])
        self.step("lock", LOCK)
        self.step("plan", PLAN)
        self.step("stage", {**SCENE, "props": {}}, fail="铜铃")
        self.step("stage", SCENE)
        self.step("compile", BODY, fail="铜铃")
        self.step("compile", BODY.replace("灰衣保持原色", "缺角不变，灰衣保持原色"), fail="铜铃")
        self.step("compile", BODY.replace("向门外看。", "向门外看。缺角还在窗前摆。"))

    def test_reserved_reference_seconds_are_not_playable_story_time(self):
        first = self.put(b"".hex() + "inline", "母图.png")
        order = {**ORDER, "input": "first", "assets": {"first": first.name}, "lead_in": 1, "duration": 6}
        r = self.start(order)
        self.assertEqual(r["story_seconds"], 5)
        self.step("lock", LOCK)
        wrong = copy.deepcopy(PLAN)
        wrong["beats"][-1]["end"] = 6
        self.step("plan", wrong, fail="留头")
        plan = copy.deepcopy(PLAN)
        for b in plan["beats"]:
            b["end"] += 1
            b["unit"] += 1
        plan["beats"].insert(
            0,
            {"unit": 1, "end": 1, "events": [], "lines": [], "serial": [], "speech": [], "pause": 1, "tail": 0},
        )
        self.step("plan", plan)

    def test_local_patch_checks_changed_boundary_and_ignores_unrelated_legacy_issues(self):
        base = self.put(BODY, "old.txt")

        def edit(old, new, fail=None):
            permit = {
                "sha256": hashlib.sha256(base.read_bytes()).hexdigest(),
                "changes": [[old, new]],
                "reason": "局部修改",
            }
            return self.call("patch", base, self.put(permit), self.put(BODY.replace(old, new)), fail=fail)

        edit("00–03s", "00–04s", fail="时间")
        edit("【色彩与光影设计】", "新段", fail="结构")
        out = edit("蓝灰硬影", "蓝紫硬影")
        self.assertEqual(out["checked"], ["04"])
        self.assertEqual(out["workflow"], "not_run")

    def test_story_preface_does_not_turn_a_story_patch_into_nine_sections(self):
        before = "【声音设计】\n无配乐。\n【剧情】\n00:00—00:05｜收手\n学徒松手。"
        base = self.put(before)
        permit = {"sha256": hashlib.sha256(base.read_bytes()).hexdigest(),
                  "changes": [["学徒松手", "学徒抬手"]], "reason": "改动作"}
        result = self.call("patch", base, self.put(permit), self.put(before.replace("松手", "抬手")))
        self.assertEqual(result["checked"], ["正文"])

    def test_generic_self_attestation_and_duplicate_passes_do_not_unlock(self):
        self.staged()
        result = self.step("compile", BODY)
        self.assertEqual(result["review_against"]["choice"], LOCK["choice"])
        self.assertEqual(result["review_against"]["criteria"], LOCK["criteria"])
        self.step("review", {**REVIEW, "continuity": REVIEW["viewer"]}, fail="复读")
        self.step("review", {**REVIEW, "criteria": [["灰衣保持原色", "观众懂了"]]}, fail="复读")
        self.deliver("阶段")

    def test_scope_selected_from_the_real_markdown_without_a_retyped_script(self):
        first = "### 5-1　木桥"
        next_scene = "### 5-2　门口"
        source = (
            first
            + "\n**同伴**　我在这里。\n"
            + next_scene
            + "\n学徒抬手，托住细绳，松手。\n**学徒**（心声，咬着牙）　慢点，别踩边上。\n### 5-3　院子\n**门卫**　迟了。"
        )
        self.put(source, "整集.md")
        order = {
            **ORDER,
            "brief": "排原剧本门口一场，其他不改。",
            "script": "整集.md",
            "section": next_scene,
            "closed_lines": True,
        }
        self.call("start", self.runfile, self.put({**order, "section": "### 5-8"}), fail="范围")
        r = self.start(order)
        self.assertIn("drama", r["focus"])
        packet = self.call("resume", self.runfile, "--context")
        self.assertNotIn("我在这里", packet["source"])
        self.assertNotIn("迟了", packet["source"])
        self.assertIn("慢点", packet["source"])
        self.step("lock", {**LOCK, "lines": [], "roles": []}, fail="台词")
        self.step("lock", LOCK)
        self.step("plan", PLAN)
        self.step("stage", SCENE)
        self.step("compile", BODY.replace("学徒：“", "学徒（心声）：“"))
        self.put(source.replace("慢点", "慢一点"), "整集.md")
        self.step("review", REVIEW, fail="整集.md")

    def test_non_story_markdown_is_not_dialogue(self):
        self.put("**人物小传：**\n**学徒：** 学过木工，穿灰色短衫。\n学徒抬手，托住细绳，松手。", "场景.md")
        self.start({**ORDER, "brief": "只演动作", "script": "场景.md", "closed_lines": True})
        self.step("lock", {**LOCK, "lines": []})

    def test_plan_cannot_hide_actions_in_an_empty_pause(self):
        self.start()
        self.step("lock", LOCK)
        plan = copy.deepcopy(PLAN)
        plan["beats"][0]["serial"] = []
        self.step("plan", plan, fail="动作")

    def test_advertised_example_is_a_real_complete_handoff(self):
        import re

        data = (ROOT / "references/chain.md").read_text(encoding="utf-8")
        order, lock, plan, stage, parts, review = [
            json.loads(v) for v in re.findall(r"```json\n(.*?)\n```", data, re.S)
        ]
        self.start(order)
        for name, doc in (("lock", lock), ("plan", plan), ("stage", stage)):
            self.step(name, doc)
        self.step("compile", parts, "--parts")
        self.step("review", review)
        out = self.deliver().strip()
        self.assertIn("CUT 02｜03–05s", out)
        self.assertIn(parts["shots"][0], out)
        self.assertNotIn("criteria", out)

    def test_cover_timing_keeps_the_original_recording_out_of_the_payload(self):
        self.put("时点由委托人提供，1 秒开始，2.4 秒收。", "原声时间表.txt")
        order = {
            **ORDER,
            "brief": ORDER["brief"] + "按原声对口型，翻唱动画。",
            "assets": {"track": "原声时间表.txt"},
            "sync": [[1, 2.4]],
        }
        self.start(order)
        self.step("lock", LOCK)
        self.step("plan", PLAN)
        self.step("stage", {**SCENE, "assets": {"track": "只定位节拍，不挂载"}})
        self.step("compile", BODY)
        self.step("review", REVIEW)
        text = self.deliver().strip()
        self.assertEqual(text, BODY)
        self.assertNotIn("时间表", text)

    def test_definite_negative_does_not_request_battle_fight_or_acting(self):
        r = self.start(
            {**ORDER, "focus": [], "brief": "清晨一片枯叶，无对白，沒有打戲，不加特效，无配乐。"}, read=False
        )
        self.assertFalse(set(r["focus"]).intersection({"drama", "combat", "fx"}), r)

    def test_unreadable_pipe_cannot_register_a_read(self):
        self.start(read=False)
        p = subprocess.Popen(
            [sys.executable, "-X", "utf8", "-IB", str(self.tool), "read", str(self.runfile), "--all"],
            cwd=self.d,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        p.stdout.close()
        try:
            self.assertNotEqual(p.wait(timeout=20), 0)
        finally:
            p.stderr.close()
        self.assertEqual(self.call("resume", self.runfile)["covered"], 0)

    def test_traditional_group_and_joint_landmarks(self):
        order = {**ORDER, "brief": "兩個小修理工和一隻灰雀，三個都要演。鏡頭跟前一段，無對白。", "focus": []}
        r = self.start(order, read=False)
        self.assertIn("group", r["focus"])
        self.assertNotIn("drama", r["focus"])
        self.runfile = self.d / "joint.db"
        self.staged({**ORDER, "watch": {"铜铃": {"1": {"all": ["铜铃", ["缺角", "擦痕"]]}}}})
        self.step("compile", BODY, fail="铜铃")
        self.step("compile", BODY.replace("铜铃落下", "带缺角的铜铃落下"))

    def test_provided_vocal_windows_constrain_the_actual_beat(self):
        self.start({**ORDER, "sync": [[1, 2.4]]})
        self.step("lock", LOCK)
        plan = copy.deepcopy(PLAN)
        plan["beats"][0]["speech"] = [1.0]
        self.step("plan", plan, fail="声窗")
        self.step("plan", PLAN)
        self.runfile = self.d / "late.db"
        self.start({**ORDER, "sync": [[2, 3.4]]})
        self.step("lock", LOCK)
        self.step("plan", PLAN, fail="声窗")

    def test_multiple_scenes_per_segment_keep_original_order_and_scope(self):
        self.put(
            "### 夜\n不涉及的开场\n### 门口\n学徒先抬手，托住细绳。\n### 门内\n学徒松手。"
            + LINE
            + "\n### 白天\n路人：“后天见。”",
            "本集.md",
        )
        order = {
            **ORDER,
            "brief": "只编委托中的两场。",
            "script": "本集.md",
            "section": ["### 门口", "### 门内"],
        }
        for bad in ([], ["### 门内", "### 门口"], ["### 门口", "### 门口"], ["### 缺失"]):
            self.call("start", self.runfile, self.put({**order, "section": bad}), fail="范围")
        self.staged(order)
        r = self.call("resume", self.runfile, "--context")
        self.assertNotIn("后天见", r["source"])
        self.assertNotIn("不涉及的开场", r["source"])
        self.step("compile", BODY)

    def test_mj_and_video_are_delivered_separately_and_rechecked(self):
        from test_house_format import mj

        artifact = mj.compose("学徒穿灰衣，门口在右，窗格在左。").strip()
        frame = self.put(artifact, "首帧词.txt")
        self.staged(
            {
                **ORDER,
                "input": "design",
                "options": {"mj_style": "A", "shared_pair": [["学徒穿灰衣", "学徒穿灰衣"]]},
            }
        )
        self.step("compile", BODY, fail="--mj")
        video = BODY.replace("学徒穿灰衣", "承接首帧，学徒穿灰衣")
        result = self.step("compile", video, "--mj", str(frame))
        self.step("review", {**REVIEW, "warnings": ["原文有明确首帧承接"] * len(result["warnings"])})
        self.assertEqual(self.deliver().strip(), video)
        text = self.call("deliver", self.runfile, "--expect", self.head, "--part", "mj", raw=True)
        self.assertEqual(text.strip(), artifact)
        self.put("不同的内容", frame.name)
        self.deliver("首帧词.txt")

    def test_bound_pair_consumes_both_original_headers_and_duties(self):
        import struct

        for name in ("开.png", "收.png"):
            (self.d / name).write_bytes(b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", 900, 1600))
        self.start({**ORDER, "input": "pair", "assets": {"first": "开.png", "last": "收.png"}})
        self.step("lock", LOCK)
        self.step("plan", PLAN)
        self.step("stage", {**SCENE, "assets": {"first": "只负责起点"}}, fail="assets")
        self.step("stage", {**SCENE, "assets": {"first": "起点灰衣", "last": "终点转头"}})
        video = BODY.replace("学徒穿灰衣", "承接首帧，学徒穿灰衣").replace("向门外看。", "向门外看，停在尾帧。")
        result = self.step("compile", video)
        self.step("review", {**REVIEW, "warnings": ["已核对两端的姿势安排"] * len(result["warnings"])})
        self.assertEqual(self.deliver().strip(), video)
        self.put("changed", "收.png")
        self.deliver("收.png")

    def test_structured_json_dialogue_is_scoped_to_the_shot(self):
        self.staged({**ORDER, "mode": "json", "closed_lines": True})
        cue = {"speaker": "学徒", "line": "慢点，别踩边上。"}
        data = {
            "meta": {"duration_seconds": 5, "input_mode": "text"},
            "world": {"layout": "门口在右，蓝灰硬影。"},
            "characters": ["学徒"],
            "shots": [
                {
                    "time": "0-3s",
                    "camera": "近景",
                    "action_chain": "学徒抬手，托住细绳，铜铃落下。",
                    "dialogue": cue,
                },
                {"time": "3-5s", "camera": "向门外看", "action_chain": "学徒侧头，松手，铜铃轻晃。"},
            ],
            "audio": "无配乐，两声轻响。",
            "constraints": [],
        }
        wrong = copy.deepcopy(data)
        wrong["shots"][1]["dialogue"] = wrong["shots"][0].pop("dialogue")
        self.step("compile", wrong, fail="台词")
        self.step("compile", data)

    def test_no_manual_bypass_of_mandatory_route_instructions(self):
        self.isolated()
        (self.root / "references/chain.md").unlink()
        self.call("start", self.runfile, self.put(ORDER), fail="chain.md")

    def test_traditional_sound_locks_and_real_footsteps(self):
        cases = [
            ("無對白，無配樂。帆布繃出一聲脆響。", []),
            ("無配樂，別處的腳步聲漸遠。", []),
            ("无配乐，散场的脚步声渐远。", []),
            ("无配乐。车头传来一声汽笛，列车仍停在原地。", []),
            ("無配樂。輪軌聲漸遠。", []),
            ("無背景音樂。只聽現場聲。", []),
            ("全程無聲。光線靜止。", []),
            ("全程無聲。汽笛響起。", ["静默"]),
        ]
        for text, alerts in cases:
            with self.subTest(text=text):
                p = subprocess.run(
                    [
                        sys.executable,
                        "-X",
                        "utf8",
                        "-IB",
                        ROOT / "scripts/check_kling45_anime_prompt.py",
                        self.put(text),
                        "--mode",
                        "bomb",
                        "--duration",
                        "3",
                        "--scene-type",
                        "drama",
                    ],
                    capture_output=True,
                    encoding="utf-8",
                    timeout=30,
                )
                self.assertEqual(p.returncode, 0, p.stdout)
                data = json.loads(p.stdout)
                self.assertEqual(data["workflow"], "not_run")
                self.assertEqual(len(data["warnings"]), len(alerts), data["warnings"])
                for alert in alerts:
                    self.assertIn(alert, str(data["warnings"]))
        p = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                "-IB",
                ROOT / "scripts/check_kling45_anime_prompt.py",
                self.put("無對白，加入交響配樂。"),
                "--mode",
                "bomb",
                "--duration",
                "3",
            ],
            capture_output=True,
            encoding="utf-8",
            timeout=30,
        )
        self.assertNotEqual(p.returncode, 0, p.stdout)
        self.assertIn("BGM", str(json.loads(p.stdout)["errors"]))

    def test_plain_speaker_cannot_vanish_with_the_cast(self):
        self.put("地点：木栈桥。\n林婆：慢点，别踩边上。\n学徒抬手，托住细绳，松手。", "戏.txt")
        r = self.start({**ORDER, "brief": "按剧本拍。", "script": "戏.txt", "focus": []})
        self.step("lock", {**LOCK, "roles": [], "lines": []}, fail="台词")
        self.step("lock", {**LOCK, "roles": ["学徒", "林婆"], "lines": [["林婆", "慢点，别踩边上。"]]})
        self.assertIn("drama", r["focus"])

    def test_local_deletion_is_exact_and_cut_labels_are_structural(self):
        base = self.put(BODY, "adopted.txt")

        def act(old, new, fail=None):
            permit = {
                "sha256": hashlib.sha256(base.read_bytes()).hexdigest(),
                "changes": [[old, new]],
                "reason": "只按原话修改这句",
            }
            return self.call("patch", base, self.put(permit), self.put(BODY.replace(old, new)), fail=fail)

        self.assertTrue(act("屈肘。", "")["byte_match"])
        act("CUT 02", "CUT 04", fail="结构")

    def test_non_mj_first_frame_design_does_not_require_mj_or_fake_an_image(self):
        hint = "自定画幅，灰衣学徒站在门口，窗格在左。"
        frame = self.put(hint, "已定画面.txt")
        order = {**ORDER, "input": "design", "assets": {"design": frame.name}}
        r = self.start(order)
        self.assertNotIn("references/mj-style-lock.md", r["docs"])
        self.step("lock", LOCK)
        self.step("plan", PLAN)
        self.step("stage", {**SCENE, "assets": {"design": "用户指定自定义首帧设计，锚定灰衣"}})
        body = BODY.replace("学徒穿灰衣", "承接首帧，学徒穿灰衣")
        result = self.step("compile", body)
        self.assertEqual(result["frame"], "design_unbound")
        self.step("review", {**REVIEW, "warnings": ["承接设计起点"] * len(result["warnings"])})
        self.assertEqual(self.deliver().strip(), body)
        self.assertEqual(
            self.call("deliver", self.runfile, "--part", "frame", "--expect", self.head, raw=True).strip(), hint
        )

    def test_ambiguous_dialogue_in_a_different_speakers_line_is_not_proof(self):
        self.staged()
        self.step("compile", BODY.replace(LINE, "学徒在旁。师父：“慢点，别踩边上。”"), fail="台词")
        self.step("compile", BODY.replace(LINE, "学徒望着师父，师父：“慢点，别踩边上。”"), fail="台词")

    def test_an_entirely_held_image_can_be_an_event_without_an_added_gesture(self):
        self.start(
            {
                "unit": "站台/尾声",
                "mode": "bomb",
                "input": "text",
                "duration": 3,
                "brief": "车离开，最后只剩他一个人。",
            }
        )
        self.step(
            "lock",
            {
                "roles": ["他"],
                "events": [["车离开", "车离开"], ["只剩他一个人", "只剩他一个人"]],
                "lines": [],
                "ban": [],
                "choice": "留在站台看",
                "criteria": ["空处不追车"],
            },
        )
        self.step(
            "plan",
            {
                "beats": [
                    {
                        "unit": 1,
                        "end": 1.9,
                        "events": [1],
                        "lines": [],
                        "serial": [1.9],
                        "speech": [],
                        "pause": 0,
                        "tail": 0,
                    },
                    {
                        "unit": 2,
                        "end": 3,
                        "events": [2],
                        "lines": [],
                        "serial": [],
                        "speech": [],
                        "pause": 0.8,
                        "tail": 0.3,
                    },
                ]
            },
        )

    def test_an_explicit_action_is_not_a_hold(self):
        self.start()
        self.step("lock", LOCK)
        plan = copy.deepcopy(PLAN)
        plan["beats"][-1].update(serial=[], pause=2, tail=0)
        self.step("plan", plan, fail="动作")

    def test_edit_points_can_bisect_a_scene_without_retyping_or_moving_a_line(self):
        script = "### 第一场\n**师傅**　等等。\n### 第二场\n学徒抬手，托住细绳，松手。\n**学徒**　慢点，别踩边上。\n**同伴**　快走。"
        self.put(script, "台本.md")
        order = {
            **ORDER,
            "brief": "从上一句之后开始，止于本句。",
            "script": "台本.md",
            "script_lines": [3, 5],
            "closed_lines": True,
        }
        for bad in ([3, 0], [4, 2], [2, 7], [3, False], [0, 2], [1]):
            self.call("start", self.runfile, self.put({**order, "script_lines": bad}), fail="范围")
        self.call("start", self.runfile, self.put({**order, "section": "### 第二场"}), fail="范围")
        self.staged(order)
        ctx = self.call("resume", self.runfile, "--context")
        self.assertNotIn("等等", ctx["source"])
        self.assertNotIn("快走", ctx["source"])
        self.step("compile", BODY)
        self.put(script.replace("等等", "稍等"), "台本.md")
        self.step("review", REVIEW, fail="台本.md")

    def test_named_inner_voice_is_not_a_different_performer(self):
        self.staged({**ORDER, "closed_lines": True})
        self.step("compile", BODY.replace("学徒：“", "师父的心声压得很低：“"), fail="台词")
        self.step("compile", BODY.replace("学徒：“", "学徒的心声压得很低：“"))

    def test_unavailable_entry_never_emits_payload(self):
        self.isolated()
        self.staged()
        (self.root / "scripts/check_kling45_anime_prompt.py").unlink()
        self.step("compile", BODY, fail="check_kling45_anime_prompt.py")
        self.deliver("check_kling45_anime_prompt.py")
