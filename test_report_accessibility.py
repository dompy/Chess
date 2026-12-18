"""Accessible controls in the generated HTML game review."""
from html.parser import HTMLParser
from pathlib import Path
import tempfile
import unittest

from brilliant_tool import generate_html_report


class Controls(HTMLParser):
    def __init__(self):
        super().__init__()
        self.controls = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ("button", "select", "input") and "id" in attrs:
            self.controls[attrs["id"]] = attrs


class ReportAccessibilityTest(unittest.TestCase):
    def test_generated_controls_have_accessible_names(self):
        expected = {
            "game-select": "Select game",
            "btn-start": "First position",
            "btn-prev": "Previous move",
            "btn-next": "Next move",
            "btn-end": "Last position",
            "btn-flip": "Flip board",
            "btn-theme": "Change board theme",
            "timeline": "Move position",
        }
        with tempfile.TemporaryDirectory() as td:
            output = Path(td) / "review.html"
            generate_html_report([], str(output))
            parser = Controls()
            parser.feed(output.read_text(encoding="utf-8"))
            for control_id, name in expected.items():
                self.assertEqual(parser.controls[control_id]["aria-label"], name)


if __name__ == "__main__":
    unittest.main()
