"""Cross-project and editorial boundary tests. No library, media renderer or installed skill required."""

import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "scripts" / "resolve_handoff.py"
spec = importlib.util.spec_from_file_location("resolve_handoff", TOOL)
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Handoff(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name) / "红布 作品"
        self.root.mkdir()
        self.uid = str(uuid.uuid4())
        self.script = self.root / "第一集.md"
        self.script.write_bytes("现行稿\n".encode())
        (self.root / h.MARKER).write_text(
            json.dumps(
                {
                    "schema": "slate.director/1",
                    "id": self.uid,
                    "name": "红布",
                    "aliases": [],
                    "entries": [],
                    "paths": {},
                }
            ),
            encoding="utf-8",
        )
        self.index = self.root / h.INDEX
        self.row = f"- 第01集 · 当前 · 原稿 · SHA256 {sha(self.script.read_bytes())}"
        self.register(self.row)
        self.log = self.root / h.LEDGER
        self.log.parent.mkdir()
        self.key = "E01-S02-v1"

    def register(self, row):
        self.index.write_text(
            f"# 《红布》总目录索引\n<!-- director-entry/1 -->\n{row}\n"
            f"<!-- /director-entry/1 -->\n项目 ID　{self.uid}\n",
            encoding="utf-8-sig",
        )

    def check(self, **update):
        params = dict(root=self.root, project_id=self.uid, episode=1, segment=2, script=self.script)
        return h.resolve(**{**params, **update})

    def event(self, kind, key=None, **fields):
        with self.log.open("a", encoding="utf-8") as f:
            print(json.dumps(dict(t=kind, id=key or self.key, **fields), ensure_ascii=False), file=f)

    def send(self, version=1, episode=1, segment=2):
        key = (f"E{episode:02d}-" if episode else "") + f"S{segment:02d}-v{version}"
        self.event("send", key, version=version, episode=episode, segment=segment)
        return key

    def clip(self, key=None, name="灯箱.mp4"):
        file = self.root / name
        file.write_bytes(name.encode("utf-8"))
        self.event("clip", key, video=name, sha=sha(file.read_bytes()), seconds=6)
        return file

    def verdict(self, key=None, **update):
        self.event("verdict", key, **{"by": "用户", "result": "部分采用", "use": [[0.4, 4.2]], **update})

    def test_nothing_shot_or_not_returned_is_plan_never_acceptance(self):
        self.assertEqual(self.check()["state"], "plan")
        self.send()
        self.assertEqual(self.check()["state"], "plan")
        self.clip()
        self.assertEqual(self.check()["state"], "pending")
        self.verdict(by="导演")
        self.assertEqual(self.check()["state"], "pending")

    def test_only_the_adopted_range_of_the_right_take(self):
        self.send()
        self.clip()
        self.verdict()
        other = self.send(2)
        self.clip(other, "新版.mp4")
        self.verdict(other, result="弃用")
        foreign = self.send(1, episode=2)
        self.clip(foreign, "另集.mp4")
        self.verdict(foreign)
        found = self.check()
        self.assertEqual((found["shot"], found["use"], found["out_exclusive"]), (self.key, [0.4, 4.2], 4.2))
        for key in other, foreign, "S02", "E01-S0":
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.check(shot=key)

    def test_reversal_and_unpaired_verdict_are_not_evidence(self):
        self.send()
        self.verdict()
        self.clip()
        self.assertEqual(self.check()["state"], "pending")
        self.verdict()
        self.verdict(result="改稿")
        self.assertEqual(self.check()["state"], "pending")

    def test_replacement_clip_does_not_inherit_adoption(self):
        self.send()
        self.clip()
        self.verdict()
        self.clip(name="替换.mp4")
        self.assertEqual(self.check()["state"], "pending")

    def test_two_approved_versions_need_an_exact_choice(self):
        for v in (1, 2):
            key = self.send(v)
            self.clip(key, f"{v}.mp4")
            self.verdict(key)
        self.assertEqual(self.check()["state"], "choose_shot")
        self.assertEqual(self.check(shot=self.key)["video"], "1.mp4")

    def test_disjoint_edits_are_not_playback_order(self):
        self.send()
        self.clip()
        self.verdict(use=[[0.1, 1.2], [3, 5]])
        self.assertEqual(self.check()["state"], "choose_range")
        self.assertEqual(self.check(use=[0.1, 1.2])["out_exclusive"], 1.2)
        with self.assertRaises(ValueError):
            self.check(use=[0.1, 5])

    def test_invalid_ranges_require_manual_resolution(self):
        self.send()
        self.clip()
        for use in (
            [],
            [[1, 1]],
            [[-1, 2]],
            [[0, 7]],
            [[3, 2]],
            [[0, 2], [1, 4]],
            [[False, 2]],
            [[0, float("nan")]],
            [[0, float("inf")]],
            [[2]],
        ):
            self.verdict(use=use)
            with self.subTest(use=use), self.assertRaises(ValueError):
                self.check()

    def test_paired_file_changed(self):
        self.send()
        file = self.clip()
        self.verdict()
        file.write_bytes(b"edited")
        with self.assertRaises(ValueError):
            self.check()

    def test_wrong_project_rejected_before_any_take(self):
        with self.assertRaises(ValueError):
            self.check(project_id=str(uuid.uuid4()))
        self.index.write_text("项目 ID　" + str(uuid.uuid4()), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.check(script=None)

    def test_ledger_cannot_follow_external_files_or_subprojects(self):
        nested = self.root / "子片"
        nested.mkdir()
        (nested / h.INDEX).write_bytes(b"index")
        for rel in (
            "../other.mp4",
            "/movie.mp4",
            r"C:\folder\movie.mp4",
            r"\\server\movie.mp4",
            "子片/movie.mp4",
            r"子片\movie.mp4",
            "clip.mp4:stream",
        ):
            with self.subTest(rel=rel), self.assertRaises(ValueError):
                h.local(self.root, rel)

    def test_ambiguous_records_or_broken_json_cannot_pick_a_version(self):
        self.send()
        self.send()
        with self.assertRaises(ValueError):
            self.check()
        for data in ('{"t":"clip","id":"E01-S02-v1"}', '{"id":"a","id":"b","t":"send"}', "[", "null"):
            self.log.write_text(data, encoding="utf-8")
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.check()

    def test_stale_script_and_duplicate_registrations(self):
        self.assertTrue(self.check()["script"]["checked"])
        self.register(self.row + "\n" + self.row)
        with self.assertRaises(ValueError):
            self.check()
        self.register(self.row)
        self.script.write_bytes(b"new text")
        with self.assertRaises(ValueError):
            self.check()
        self.assertFalse(self.check(script=None)["script"]["checked"])

    def test_whole_film_and_episode_scope_do_not_mix(self):
        self.register(self.row + " · 接续、分段与提示词待复核\n- 全片 · 当前 · 剧本 · SHA256 " + "9" * 64)
        self.assertTrue(self.check()["script"]["reviewContinuity"])
        with self.assertRaises(ValueError):
            self.check(episode=2)
        self.register(self.row.replace("第01集", "全片"))
        key = self.send(episode=None)
        self.clip(key)
        self.verdict(key, result="采用", use=[[0, 6]])
        self.assertEqual(self.check(episode=None)["out_exclusive"], 6)
        self.assertEqual(self.check()["state"], "plan")

    def test_cli_is_read_only_across_directories(self):
        def snapshot():
            return {
                p.relative_to(self.root): (p.read_bytes(), p.stat().st_mtime_ns)
                for p in self.root.rglob("*")
                if p.is_file()
            }

        self.send()
        self.clip()
        self.verdict()
        before = snapshot()
        for uid, code in ((self.uid, 0), (str(uuid.uuid4()), 1)):
            p = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    "-IB",
                    TOOL,
                    self.root,
                    "--id",
                    uid,
                    "--episode",
                    "1",
                    "--segment",
                    "2",
                    "--script",
                    self.script.name,
                ],
                cwd=self.root.parent,
                encoding="utf-8",
                capture_output=True,
            )
            self.assertEqual(p.returncode, code, p.stderr)
            self.assertEqual(json.loads(p.stdout)["state"], "error" if code else "inspect")
            self.assertEqual(snapshot(), before)
