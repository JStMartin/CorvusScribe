import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app/helpers"))
from reading_transcript import reading_copy


class ReadingTests(unittest.TestCase):
    def test_preserves_affirmation_and_price(self):
        cue = "[00:00:01.000] [speaker_0] "
        self.assertEqual(reading_copy(cue + "Uh, uh-huh, 15.50.\n"),
                         cue + "uh-huh, 15.50.\n")
