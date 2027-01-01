"""Check the assets that the Studio window actually requests."""
from html.parser import HTMLParser
from pathlib import Path
import unittest


WEB = Path(__file__).resolve().parent / 'web'


class Page(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.styles = []
        self.scripts = []
        self.ids = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        row = dict(attrs)
        if 'id' in row:
            self.ids.append(row['id'])
        if tag == 'link' and row.get('rel') == 'stylesheet' and 'disabled' not in row:
            self.styles.append(row.get('href'))
        if tag == 'script' and 'async' not in row:
            self.scripts.append(row.get('src'))


class StudioDesign(unittest.TestCase):
    def test_entry_page_loads_the_design_system(self):
        page = Page((WEB / 'index.html').read_text(encoding='utf-8'))
        for assets, names in [(page.styles, ('studio.css', 'themes.css', 'cards.css')),
                              (page.scripts, ('themes.js', 'cards.js', 'studio.js'))]:
            for name in names:
                with self.subTest(asset=name):
                    self.assertTrue((WEB / name).is_file(), name)
                    self.assertEqual(assets.count(name), 1, name)
        for assets, before, after in [(page.styles, 'studio.css', 'themes.css'),
                                      (page.scripts, 'themes.js', 'studio.js'),
                                      (page.scripts, 'cards.js', 'studio.js')]:
            if before in assets and after in assets:
                self.assertLess(assets.index(before), assets.index(after))
        self.assertEqual(page.ids.count('inbox'), 1, 'Appearance needs its toolbar anchor.')
