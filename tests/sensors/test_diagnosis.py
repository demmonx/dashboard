"""Tests of what the collector says about the sources that give nothing (usb_dashboard.sensors.diagnosis)."""

import unittest

from usb_dashboard.sensors import diagnosis


class ProblemsTest(unittest.TestCase):
    """Only the sources that gave no reading are named, with what to do about them."""

    def test_a_working_source_gives_no_message(self):
        self.assertEqual(diagnosis.problems({"afterburner": True}), {})

    def test_a_missing_source_names_what_to_start(self):
        messages = diagnosis.problems({"afterburner": False, "rtss": False})
        self.assertEqual(set(messages), {"afterburner", "rtss"})
        self.assertIn("Afterburner", messages["afterburner"])
        self.assertIn("RivaTuner", messages["rtss"])

    def test_a_source_not_mentioned_is_taken_as_working(self):
        self.assertEqual(diagnosis.problems({"brand new source": False}), {})

    def test_every_message_is_english_and_not_empty(self):
        for name, message in diagnosis.MESSAGES.items():
            with self.subTest(source=name):
                self.assertTrue(message.strip())
                self.assertTrue(message.isascii())


if __name__ == "__main__":
    unittest.main()
