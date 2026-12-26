"""Both supported archive layouts must remain usable and cannot be mixed within one ZIP."""

import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path


class Package(unittest.TestCase):
    def prepare(self, mixed):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        folder = Path(temp.name)
        names = ["kling45-anime-director", "zhao-kling-anime-director"]
        packs = []
        for i, root in enumerate(names):
            path = folder / f"{i}.zip"
            with zipfile.ZipFile(path, "x") as z:
                z.writestr(root + "/SKILL.md", f'---\nmetadata:\n  version: "4.{i}.0"\n---\n')
                z.writestr((names[0] if mixed else root) + "/README.md", "example")
            packs.append(path)
        source = folder / "tasks.json"
        source.write_text(
            json.dumps({f"{n:02d}": {"title": "示例", "body": "45 秒"} for n in [1, 2, 3]}), encoding="utf8"
        )
        tool = Path(__file__).resolve().parents[1] / "scripts/combat_trial.py"
        p = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                "-IB",
                tool,
                "prepare",
                folder / "work",
                folder / "save",
                *packs,
                source,
            ],
            capture_output=True,
            encoding="utf8",
        )
        return folder, p

    def test_new_and_prior_root_accepted(self):
        folder, p = self.prepare(False)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(len(list((folder / "work").glob("writer-*/zhao-kling-anime-director/SKILL.md"))), 6)

    def test_one_archive_may_not_mix_both_roots(self):
        folder, p = self.prepare(True)
        self.assertNotEqual(p.returncode, 0)
        self.assertFalse((folder / "work").exists())
