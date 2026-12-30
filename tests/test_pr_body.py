"""Exercise the PR checker with small edits to a checked-in example."""
from pathlib import Path
import re
import unittest

from tools.check_pr import check


ROOT = Path(__file__).resolve().parents[1]


class PullRequestBody(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.body = (ROOT / 'docs/pr-examples/guide.md').read_text(encoding='utf-8')

    def change(self, pattern, replacement):
        body, count = re.subn(pattern, replacement, self.body, flags=re.MULTILINE)
        self.assertGreater(count, 0, pattern)
        self.assertNotEqual(body, self.body)
        return body

    def test_example_and_unfilled_template(self):
        self.assertEqual(check(self.body), [])
        template = (ROOT / '.github/PULL_REQUEST_TEMPLATE.md').read_text(encoding='utf-8')
        self.assertTrue(check(template))

    def test_each_heading_is_required(self):
        for heading in ('Why', 'What changed', 'Risk', 'How to test', 'Decision'):
            with self.subTest(heading=heading):
                self.assertTrue(check(self.change(r'^## ' + heading + '$', '')))

    def test_each_label_needs_visible_content(self):
        for label in ('Boundary', 'Privacy', 'Compatibility', 'Rollback',
                      'Expected', 'Verified', 'Limits'):
            pattern = r'^(- \*\*' + label + r'\*\*).*$'
            for replacement in ('', r'\1 TODO', r'\1 <!-- hidden answer -->'):
                with self.subTest(label=label, replacement=replacement):
                    self.assertTrue(check(self.change(pattern, replacement)))

    def test_sections_need_answers(self):
        for heading in ('Why', 'What changed', 'Decision'):
            pattern = r'^(## ' + heading + r'\n)[\s\S]*?(?=^## |\Z)'
            for answer in ('', 'TODO', '<!--\nHidden answer.\n-->'):
                with self.subTest(heading=heading, answer=answer):
                    self.assertTrue(check(self.change(pattern, r'\1' + answer + '\n\n')))

    def test_steps_must_be_numbered(self):
        self.assertTrue(check(self.change(r'^\d+\. +', '- ')))

    def test_unverified_work_can_be_disclosed(self):
        body = self.change(r'^- \*\*Limits\*\*.*$',
                           '- **Limits** I did not run the Mac app because this check uses source files only.')
        self.assertEqual(check(body), [])

    def test_usage_errors_do_not_repeat_private_arguments(self):
        from contextlib import redirect_stderr
        from io import StringIO
        from unittest.mock import patch
        from tools.check_pr import main

        marker = 'sample-sensitive-text'
        diagnostics = StringIO()
        with patch('sys.argv', ['check_pr.py', '-', marker]), redirect_stderr(diagnostics):
            with self.assertRaises(SystemExit) as result:
                main()
        self.assertEqual(result.exception.code, 2)
        self.assertNotIn(marker, diagnostics.getvalue())
