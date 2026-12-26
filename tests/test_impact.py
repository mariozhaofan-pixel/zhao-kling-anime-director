"""Contact, visible result and the sound decision refer to one concrete beat."""

import sys
import unittest
from pathlib import Path

import test_chain as fixture

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import chain_contract as contract

JOB = {"order": fixture.ORDER, "focus": ["dense"], "assets": {}}
IMPACT = {"unit": 1, "hit": "铜铃落下", "result": "挨到指尖", "source": "铜铃", "hear": "铜铃碰指一声轻响"}
BODY = fixture.BODY.replace("两声轻响", "铜铃碰指一声轻响，余音断掉")


class Impact(unittest.TestCase):
    def compare(self, sound, body=BODY):
        return contract.compare(JOB, fixture.LOCK, fixture.PLAN, {**fixture.SCENE, "sound": sound}, body)

    def test_ambiguous_visual_marker_cannot_be_impact_evidence(self):
        text = fixture.BODY.replace("轻晃。", "轻晃。两根绳子一长一短。")
        with self.assertRaisesRegex(ValueError, "接触"):
            self.compare("一长一短", text)

    def test_sound_belongs_to_chosen_contact(self):
        self.assertTrue(self.compare(IMPACT))
        with self.assertRaisesRegex(ValueError, "接触"):
            self.compare({**IMPACT, "unit": 2})
        with self.assertRaisesRegex(ValueError, "接触"):
            self.compare({**IMPACT, "source": "马蹄", "hear": "马蹄响"})
        with self.assertRaisesRegex(ValueError, "受力"):
            self.compare({**IMPACT, "result": "抬手"})

    def test_same_noise_elsewhere_cannot_fix_missing_close_sound(self):
        draft = fixture.BODY.replace("向门外看。", "向门外看。铜铃碰指一声轻响。")
        with self.assertRaisesRegex(ValueError, "声音"):
            self.compare(IMPACT, draft)
        self.assertTrue(self.compare(IMPACT, fixture.BODY.replace("轻晃。", "轻晃。铜铃碰指一声轻响。")))

    def test_chosen_silence_and_sound_bridges_are_allowed(self):
        quiet = {**IMPACT, "silence": "主观听觉在这一击后暂时中断", "hear": "风声也停了"}
        del quiet["source"]
        self.assertTrue(self.compare(quiet, fixture.BODY.replace("两声轻响", "风声也停了")))
        self.assertTrue(self.compare({**IMPACT, "result": "松手", "through": 2}))
        with self.assertRaisesRegex(ValueError, "接触"):
            self.compare({**IMPACT, "through": 3})

    def test_an_ordinary_story_keeps_the_general_sound_option(self):
        self.assertTrue(
            contract.compare({**JOB, "focus": []}, fixture.LOCK, fixture.PLAN, fixture.SCENE, fixture.BODY)
        )
