"""Check visual PR requirements against the maintained examples."""
from pathlib import Path
import re
import unittest

from tools.check_pr import check

ROOT = Path(__file__).resolve().parents[1]


class VisualPullRequest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        examples = ROOT / 'docs' / 'pr-examples'
        cls.guide = (examples / 'guide.md').read_text(encoding='utf-8')
        cls.spacing = (examples / 'spacing.md').read_text(encoding='utf-8')

    def rejects(self, body):
        errors = check(body)
        self.assertIsInstance(errors, list)
        self.assertTrue(errors, 'Checker accepted incomplete evidence')
        self.assertTrue(all(isinstance(e, str) and e.strip() for e in errors))

    def test_published_examples(self):
        self.assertEqual(check(self.guide), [])
        self.assertEqual(check(self.spacing), [])

    def test_fenced_heading_cannot_replace_a_real_heading(self):
        heading = '## Decision'
        self.assertEqual(self.guide.count(heading), 1)
        for fence in ('```', '~~~'):
            with self.subTest(fence=fence):
                example = f'{fence}markdown\n{heading}\n{fence}\n'
                self.rejects(self.guide.replace(heading, example))
                self.assertEqual(check(self.guide + '\n' + example), [])
                self.rejects(self.guide.replace(heading, example.replace('markdown', 'text')))

    def test_why_follows_the_first_visible_block(self):
        self.rejects('Read this first.\n' + self.spacing)
        self.rejects(self.spacing.replace('## Why', 'A caption intervenes.\n## Why'))
        self.assertEqual(check('<!-- hidden instruction -->\n' + self.spacing), [])

    def test_mermaid_needs_a_description_even_with_a_title(self):
        body, count = re.subn(r'(?m)^ *accDescr:.*\n', '', self.guide)
        self.assertEqual(count, 1)
        self.assertIn('accTitle:', body)
        self.rejects(body)

    def test_image_alt_text(self):
        image, _, rest = self.spacing.partition('\n')
        self.assertTrue(image.startswith('!['))
        for alt in ('', 'Screenshot', 'Image'):
            with self.subTest(alt=alt):
                self.rejects(f'![{alt}](spacing.svg)\n' + rest)
        html = '<img src="spacing.svg" alt="Gap between the Recheck copy and All runs buttons">'
        self.assertEqual(check(html + '\n' + rest), [])
        self.rejects('<img src="spacing.svg">\n' + rest)

    def test_decision_must_contain_more_than_a_placeholder(self):
        prefix, heading, _ = self.spacing.partition('## Decision\n')
        self.assertTrue(heading)
        for placeholder in ('TODO', 'TBD', '<!-- Ask for a decision here. -->'):
            with self.subTest(placeholder=placeholder):
                self.rejects(prefix + heading + '\n' + placeholder + '\n')
