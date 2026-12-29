"""Inspect legacy Markdown definitions without importing the scheduler."""
import argparse
import base64
import json
from pathlib import Path
import re

from intake import sha
import privacy


def inspect_job(data):
    raw = data.decode('utf-8-sig')
    lines = raw.splitlines()
    if not lines or lines[0] != '---' or '---' not in lines[1:]:
        raise ValueError('Expected a Markdown job with frontmatter')
    result = dict(format='legacy-inspection/1', disabled=True,
                  original=base64.b64encode(data).decode(), sha256=sha(data),
                  producers=[], consumers=[], triggers=[], diagnostics=[])
    section = None
    seen = set()
    for line in lines[1:lines.index('---', 1)]:
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        if line.strip().startswith('- ') and section in ('producers', 'consumers', 'external_triggers', 'semantic_hooks'):
            result['triggers' if section in ('external_triggers', 'semantic_hooks') else section].append(line)
            continue
        key, sep, value = line.partition(':')
        section = key.strip() if sep and not value.strip() else None
        if not sep or key in seen or not re.fullmatch('[A-Za-z_]+', key):
            result['diagnostics'].append('Review malformed or duplicate line ' + line)
        elif key in ('name', 'description'):
            result[key] = value.strip()
        elif key in ('cron', 'external_triggers', 'semantic_hooks'):
            if value.strip():
                result['triggers'].append(line)
        elif section not in ('producers', 'consumers'):
            result['diagnostics'].append('No automatic conversion for ' + key)
        seen.add(key)
    return result


def restore(record):
    data = base64.b64decode(record['original'], validate=True)
    if inspect_job(data) != record or record['disabled'] is not True:
        raise ValueError('Changed inspection record')
    return data


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job', type=Path)
    parser.add_argument('--archive', type=Path)
    args = parser.parse_args()
    report = inspect_job(args.job.read_bytes())
    if args.archive:
        privacy.screen(restore(report).decode('utf-8-sig'))
        import os
        with os.fdopen(os.open(args.archive, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w') as handle:
            json.dump(report, handle)
    print(json.dumps(dict(disabled=True, sha256=report['sha256'],
                          counts={k: len(report[k]) for k in ('producers','consumers','triggers','diagnostics')})))
