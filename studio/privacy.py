"""Conservative, local credential screening at plaintext material boundaries.

This recognizes some common credential shapes, not personal contents,
obfuscated data or rights to disclose. Review the exact material separately.
"""
import re


class Sensitive(ValueError):
    code = 'sensitive_material'
    attempted = False

    def __init__(self):
        super().__init__('Possible credential or unreadable material. Remove sensitive values and try again.')


_LABEL = (r'(?:api[_ -]?key|access[_ -]?token|refresh[_ -]?token|auth[_ -]?token|'
          r'client[_ -]?secret|private[_ -]?key|secret[_ -]?access[_ -]?key|password|passwd)')
_KEY = re.compile(r'(?:[a-z0-9]+[_-])*' + _LABEL, re.I | re.ASCII)
_PATTERN = re.compile(
    r'-----BEGIN (?:[A-Z0-9 ]{1,40} )?PRIVATE KEY-----'
    r'|(?<![a-z0-9])(?:gh[pousr]_|github[_]pat_|sk[-]|xox[baprs]-)[a-z0-9_-]{16,}'
    r'|\b(?:A[K]IA|ASIA)[A-Z0-9]{16}\b'
    r'|\b(?:authorization|proxy-authorization)\s*[:=]\s*["\']?(?:basic|bearer)\s+\S+'
    r'|\bbearer\s+[a-z0-9._~+/-]{12,}'
    r'|\b(?:https?|postgres(?:ql)?|mysql|redis)://[^\s/:@"\']+:[^\s/@"\']+@'
    r'|(?:^|[^a-z0-9])' + _LABEL + r'["\']?\s*[:=]\s*'
    r'(?:"[^"]|\'[^\']|["\']?[^\s"\'}\],]{2,})',
    re.I | re.ASCII)
_ESCAPES = re.compile(r'\\u([a-fA-F0-9]{4})|\\(["\\/])')


# Every _PATTERN alternative requires at least one of these ASCII fragments.
# Use fast substring search to skip the full expression on long plain text.
_MARKERS = ('private', 'gh', 'github', 'sk-', 'xox', 'akia', 'asia', 'authorization',
            'bearer', '://', 'key', 'token', 'secret', 'password', 'passwd')


def _matches(value):
    if len(value) >= 8192 and value.isascii():
        lower = value.lower()
        if not any(fragment in lower for fragment in _MARKERS):
            return False
    return _PATTERN.search(value)


def _decode(match):
    return match[2] or chr(int(match[1], 16))


def _text(value):
    # Also inspect common escaped JSON values inside document maps, fixture
    # definitions and serialized replies. Limit work on nested encodings.
    for _ in range(5):
        if _matches(value):
            raise Sensitive()
        if '\\' not in value:
            return
        decoded = _ESCAPES.sub(_decode, value)
        if decoded == value:
            return
        value = decoded
    # Inspect the fifth result. Reject any remaining encoded layer.
    if _matches(value) or _ESCAPES.search(value):
        raise Sensitive()


def screen(value):
    todo = [value]
    while todo:
        part = todo.pop()
        if type(part) is dict:
            for key, item in part.items():
                if type(key) is not str or _KEY.fullmatch(key):
                    raise Sensitive()
                _text(key)
                todo.append(item)
        elif type(part) in (list, tuple):
            todo.extend(part)
        elif type(part) is str:
            _text(part)
        elif part is not None and type(part) not in (int, float, bool):
            raise Sensitive()
