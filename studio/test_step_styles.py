"""Check static step editor rules. Browser layout requires a separate check."""
from pathlib import Path
import re
import unittest


class StepStyles(unittest.TestCase):
    def setUp(self):
        self.css = (Path(__file__).parent / 'web' / 'steps.css').read_text(encoding='utf-8')

    def test_file_rows_can_shrink(self):
        self.assertIn('@media(max-width:680px)', self.css)
        narrow = self.css.split('@media(max-width:680px)')[-1]
        self.assertRegex(narrow, r'\.docLine\s*\{[^}]*grid-template-columns:\s*repeat\(2,\s*minmax\(0,\s*1fr\)\)')
        self.assertRegex(self.css, r'\.docLine label\s*\{[^}]*min-width:\s*0\b')

    def test_compact_controls_and_error_state(self):
        heights = re.findall(r'min-height:\s*(\d+)px', self.css)
        self.assertTrue(heights)
        self.assertGreaterEqual(min(map(int, heights)), 28)
        self.assertRegex(self.css, r'input\[data-incomplete\]\s*\{[^}]*border-color:\s*var\(--error\)')
