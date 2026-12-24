import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))
from classify import classify_next_move

CONTACT = (0, 0)


class ClassifyNextMove(unittest.TestCase):
    def test_stayed_on_angle(self):
        samples = [(0.0, 0, 0), (2.0, 100, 40), (5.0, -60, 80)]
        self.assertEqual(classify_next_move(CONTACT, samples)["class"], "stayed")

    def test_moved_short_is_fallback_candidate(self):
        samples = [(0.0, 0, 0), (3.0, 700, 200), (6.0, 900, 300)]
        result = classify_next_move(CONTACT, samples)
        self.assertEqual(result["class"], "moved_short")
        self.assertEqual(result["first_move_after_seconds"], 3.0)

    def test_moved_far_is_rotate_candidate(self):
        samples = [(0.0, 0, 0), (4.0, 2000, 0), (8.0, 3200, 500)]
        self.assertEqual(classify_next_move(CONTACT, samples)["class"], "moved_far")

    def test_death_before_leaving(self):
        samples = [(0.0, 0, 0), (1.0, 120, 0)]
        result = classify_next_move(CONTACT, samples, death_after_seconds=1.4)
        self.assertEqual(result["class"], "death")

    def test_death_after_rotating_is_not_death_class(self):
        samples = [(0.0, 0, 0), (5.0, 2600, 0)]
        result = classify_next_move(CONTACT, samples, death_after_seconds=6.0)
        self.assertEqual(result["class"], "moved_far")

    def test_no_samples_is_unknown_not_invented(self):
        self.assertEqual(classify_next_move(CONTACT, [])["class"], "unknown")

    def test_samples_outside_window_ignored(self):
        # Only the t=0 contact sample inside the window is not
        # evidence of staying; the class must be unknown.
        samples = [(0.0, 0, 0), (30.0, 5000, 0)]
        self.assertEqual(classify_next_move(CONTACT, samples)["class"], "unknown")

    def test_round_end_clips_post_round_movement(self):
        samples = [(1.0, 80, 0), (5.0, 4000, 0)]
        result = classify_next_move(CONTACT, samples,
                                    round_end_after_seconds=2.0)
        self.assertEqual(result["class"], "stayed")

    def test_round_end_before_any_sample_is_unknown(self):
        samples = [(3.0, 4000, 0)]
        result = classify_next_move(CONTACT, samples,
                                    round_end_after_seconds=1.0)
        self.assertEqual(result["class"], "unknown")


if __name__ == "__main__":
    unittest.main()
