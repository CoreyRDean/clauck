"""Inspect legacy Markdown definitions without importing the scheduler."""
import argparse
import base64
import json
import os
from pathlib import Path
import re

from intake import sha
import privacy


def inspect_job(data):
    raw = data.decode('utf-8-sig')
    lines = raw.splitlines()
    if not lines or lines[0] != '---' or '---' not in lines[1:]:
        raise ValueError('Start the job with --- and add a second --- line after the settings.')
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
    if type(record) is not dict or type(record.get('original')) is not str:
        raise ValueError('Use an inspection record that includes the original Markdown.')
    data = base64.b64decode(record['original'], validate=True)
    if inspect_job(data) != record or record['disabled'] is not True:
        raise ValueError('Changed inspection record')
    return data


def inspect_file(path):
    # Keep v1 archive reconstruction independent of new file-selection limits.
    with path.open('rb') as handle:
        data = handle.read(512_001)
    if len(data) > 512_000:
        raise ValueError('Choose a Markdown job of at most 512,000 bytes.')
    if b'\0' in data:
        raise ValueError('Remove binary data from the Markdown file.')
    try:
        return inspect_job(data)
    except UnicodeDecodeError:
        raise ValueError('Save a copy as UTF-8 Markdown and inspect that copy.') from None


def archive(record, path):
    text = restore(record).decode('utf-8-sig')
    privacy.screen(text)
    # A credential label and its default can be separate fields.
    header = text.splitlines()
    block = '\n'.join(header[1:header.index('---', 1)])
    if re.search(r"""\binputs["']?\s*:""", block) and re.search(r"""\bdefault["']?\s*:""", block):
        for name in re.findall(r"""\bname["']?\s*:\s*["']?([A-Za-z0-9_-]+)""", block):
            privacy.screen({name: None})
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w') as handle:
        json.dump(record, handle)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('job', type=Path)
    parser.add_argument('--archive', type=Path)
    args = parser.parse_args()
    try:
        report = inspect_file(args.job)
        if args.archive:
            archive(report, args.archive)
    except ValueError as error:
        parser.error(str(error))
    except FileExistsError:
        parser.error('Choose a new archive name. The existing file was left in place.')
    except OSError:
        parser.error('Check the Markdown file, destination folder and available space.')
    print(json.dumps(dict(disabled=True, sha256=report['sha256'],
                          counts={k: len(report[k]) for k in ('producers','consumers','triggers','diagnostics')})))
