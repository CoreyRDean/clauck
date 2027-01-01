"""Check a local PR draft's structure. Never fetch images or execute example commands."""
import argparse
import re
import sys
from pathlib import Path

HEADINGS = ('Why', 'What changed', 'Risk', 'How to test', 'Decision')
FIELDS = {'Risk': ('Boundary', 'Privacy', 'Compatibility', 'Rollback'),
          'How to test': ('Expected', 'Verified', 'Limits')}
PLACEHOLDER = re.compile(r'\b(?:todo|tbd|fixme|lorem ipsum|fill this in|replace me)\b', re.I)
FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})(.*)$')


def specific(text):
    """Catch missing answers and obvious filler. A reviewer still evaluates the claim."""
    words = re.findall(r'\w+', re.sub(r'<[^>]*>', '', text).casefold())
    return len(words) >= 2 and ' '.join(words) not in {
        'n a', 'no risk', 'not applicable', 'not tested', 'not run', 'it works',
        'before after', 'image here', 'add description', 'test passed', 'see above',
        'describe the visible change', 'why this matters', 'your answer here'}


def blocks(text):
    """Keep code fences opaque so an example cannot supply a missing heading."""
    lines = iter(text.splitlines())
    for line in lines:
        match = FENCE.match(line)
        if not match:
            if line.strip():
                yield 'text', line
            continue
        marker, language = match.groups()
        closing = re.compile(r' {0,3}' + marker[0] + '{' + str(len(marker)) + r',}\s*')
        code = []
        for line in lines:
            if closing.fullmatch(line):
                yield 'mermaid' if language.strip().lower() == 'mermaid' else 'code', '\n'.join(code)
                break
            code.append(line)
        else:
            yield 'unclosed', ''


def visual(kind, body):
    if kind == 'mermaid':
        title = re.search(r'(?mi)^\s*accTitle:[ \t]*(.+)$', body)
        description = re.search(r'(?mi)^\s*accDescr:[ \t]*(.+)$', body)
        content = [line for line in body.splitlines() if line.strip()
                   and not line.strip().startswith(('%%', 'accTitle:', 'accDescr:'))]
        return title and title[1].strip() and description and specific(description[1]) and len(content) >= 2
    if kind != 'text':
        return False
    image = re.fullmatch(r'!\[([^\]]+)\]\((\S+)\)', body.strip())
    if image:
        alt, link = image.groups()
    elif re.fullmatch(r'<img\s+[^>]+>', body.strip(), re.I):
        attrs = {k.lower(): v for k, _, v in re.findall(r"""\s(alt|src)\s*=\s*(["'])(.*?)\2""", body, re.I)}
        alt, link = attrs.get('alt', ''), attrs.get('src', '')
    else:
        return False
    return (specific(alt) and link and link.lower() not in {'image-url', 'url', '#'}
            and not link.lower().startswith(('file:', 'data:', 'javascript:', '/users/', '~/')))


def check(text):
    errors = []
    text = re.sub(r'<!--.*?(?:-->|\Z)', '', text, flags=re.S)
    parts = list(blocks(text.lstrip('\ufeff')))
    if not parts or not visual(*parts[0]):
        errors.append('Start with an image with descriptive alt text, or Mermaid with accTitle and accDescr.')
    else:
        parts.pop(0)
    if not parts or parts[0][0] != 'text' or parts[0][1].strip() != '## Why':
        errors.append('Place ## Why immediately after the visual.')
    sections = {}
    current = None
    for kind, line in parts:
        if kind == 'unclosed':
            errors.append('Close the code fence.')
        if kind != 'text':
            continue
        heading = re.fullmatch(r' {0,3}##[ \t]+(.+)', line.rstrip())
        if heading:
            current = heading[1]
            if current in sections:
                errors.append('Remove duplicate section headings.')
            sections[current] = []
        elif current and not line.startswith(('    ', '\t', '#', '>')):
            sections[current].append(line.strip())
    if [key for key in sections if key in HEADINGS] != list(HEADINGS):
        errors.append('Use these sections in order — ' + ', '.join(HEADINGS) + '.')
    for heading, lines in sections.items():
        if heading in FIELDS:
            for name in FIELDS[heading]:
                pattern = re.compile(r'^[-*+]\s+\*\*' + name + r':?\*\*\s*:?(.*)$', re.I)
                if not any(specific(m[1]) for m in map(pattern.match, lines) if m):
                    errors.append(f'Add a specific **{name}** bullet under ## {heading}.')
            if heading == 'How to test' and not any(
                    re.match(r'^1[.)]\s+', line) and specific(line[2:]) for line in lines):
                errors.append('Give numbered test steps starting at 1.')
        elif heading in HEADINGS and not specific(' '.join(lines)):
            errors.append(f'Explain ## {heading} in your own words.')
    if PLACEHOLDER.search(text) or 'A[Before] --> B[After]' in text:
        errors.append('Replace unfinished prompts in the visible draft.')
    return errors


class DraftParser(argparse.ArgumentParser):
    def error(self, message):
        # Unexpected arguments can contain copied draft text.
        self.exit(2, 'Supply one Markdown file or - for standard input.\n')


def main():
    parser = DraftParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('file', help='UTF-8 Markdown file or - for standard input')
    path = parser.parse_args().file
    try:
        raw = sys.stdin.buffer.read() if path == '-' else Path(path).read_bytes()
        errors = check(raw.decode('utf-8'))
    except (OSError, UnicodeError):
        print('Cannot read the draft. Check the file and its UTF-8 encoding.', file=sys.stderr)
        return 2
    if errors:
        for message in errors:
            print(message, file=sys.stderr)
        return 1
    print('Structure looks complete. Review the visual, privacy, claims and evidence yourself.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
