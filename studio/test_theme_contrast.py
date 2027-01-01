"""Static checks for the opaque colors in Studio's default light and dark palettes."""
from pathlib import Path
import re
import unittest


WEB = Path(__file__).resolve().parent / 'web'


def luminance(color):
    if not re.fullmatch(r'#(?:[a-fA-F0-9]{3}|[a-fA-F0-9]{6})', color):
        raise ValueError(f'Expected an opaque hex color, got {color!r}')
    digits = color[1:]
    if len(digits) == 3:
        digits = ''.join(c * 2 for c in digits)
    channels = (byte / 255 for byte in bytes.fromhex(digits))
    linear = (c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in channels)
    return sum(weight * c for weight, c in zip((.2126, .7152, .0722), linear))


def contrast(a, b):
    low, high = sorted((luminance(a), luminance(b)))
    return (high + .05) / (low + .05)


def tokens(css, selector):
    # Read only the named root rule. Ignore comments and component overrides.
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    blocks = re.findall(r'(?:^|})\s*' + re.escape(selector) + r'\s*\{([^{}]*)(?=})', css)
    if len(blocks) != 1:
        raise ValueError(f'Expected one {selector} palette, found {len(blocks)}')
    pairs = (line.partition(':') for line in blocks[0].split(';'))
    return {name.strip()[2:]: value.strip() for name, _, value in pairs
            if name.strip().startswith('--')}


class ThemeContrast(unittest.TestCase):
    def test_threshold_uses_unrounded_srgb(self):
        self.assertEqual(contrast('#fff', '#000'), 21)
        self.assertLess(contrast('#777', '#fff'), 4.5)
        self.assertGreaterEqual(contrast('#fff', '#767676'), 4.5)
        with self.assertRaises(ValueError):
            luminance('#0000')

    def test_route_choices_follow_the_window_theme(self):
        css = (WEB / 'route-preview.css').read_text(encoding='utf-8')
        # These panels combine inherited labels with locally styled outcomes.
        self.assertNotRegex(css, r'(?:color|background)\s*:\s*#[0-9a-fA-F]')
        for token in ('canvas', 'ok', 'warning', 'warning-bg', 'error'):
            self.assertIn('var(--' + token + ')', css)
        self.assertRegex(css, r'\.rpWarning\s*,[^{}]*\{\s*color:var\(--warning\)')

    def test_default_palettes(self):
        css = (WEB / 'themes.css').read_text(encoding='utf-8')
        light = tokens(css, ':root')
        dark = {**light, **tokens(css, ':root[data-theme=dark]')}
        pairs = [(fg, bg) for fg in ('text', 'muted') for bg in ('surface', 'canvas', 'subtle')]
        pairs.extend((state, state + '-bg') for state in ('ok', 'warning', 'error'))
        pairs.extend((state, 'surface') for state in ('ok', 'warning', 'error'))
        accents = ('orange', 'cobalt', 'lagoon', 'iris', 'rose')
        for accent in accents:
            pairs.extend([(accent, 'surface'), ('on-accent', accent)])
        for mode, palette in [('light', light), ('dark', dark)]:
            with self.subTest(mode=mode, token='blue'):
                self.assertIn(palette['blue'], [f'var(--{name})' for name in accents])
            for fg, bg in pairs + [('wire', 'canvas'), ('wire', 'surface'), ('edge', 'subtle')]:
                with self.subTest(mode=mode, foreground=fg, background=bg):
                    self.assertGreaterEqual(contrast(palette[fg], palette[bg]),
                                            3 if fg in ('wire', 'edge') else 4.5)


if __name__ == '__main__':
    unittest.main()
