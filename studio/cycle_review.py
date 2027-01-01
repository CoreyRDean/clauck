"""Check a portable Studio draft against a separately reviewed definition, offline."""
import argparse
import json
import os
from pathlib import Path
import re
import stat
import sys

import build_id
import engine
import graph
import plan_inspection as inspection
import privacy
import result_routes


def browser_numbers(value):
    # JSON.stringify converts integral floats (including -0.0) to integers.
    # The two spellings have distinct graph digests and can change child pins.
    if isinstance(value, dict):
        for child in value.values():
            browser_numbers(child)
    elif isinstance(value, list):
        for child in value:
            browser_numbers(child)
    elif type(value) is float and value.is_integer():
        raise ValueError('Write whole numbers as integers. Check the child pins again.')


def review(raw, expected=None):
    """Run the same checks in the portable guide and the Studio import window."""
    graph.require(len(raw) <= graph.LIMIT, 'Select a Cycle file up to 2 MB')
    if expected is not None:
        graph.require(isinstance(expected, str) and re.fullmatch('[0-9a-f]{64}', expected),
                      'Use the full reviewed Cycle digest')
    definition = graph.loads(raw.decode('utf-8'))
    privacy.screen(definition)
    browser_numbers(inspection.safe_numbers(definition))
    graph.validate(definition, check_fields=True)
    report = inspection.plan_report(definition)
    if expected is not None:
        graph.require(report['digest'] == expected,
                      'This Cycle differs from the reviewed version. Check the file and digest.')
    plan = engine._Plan(definition)
    report['resources'] = inspection.resources(plan, design=True)
    # Access pins can predate needs declarations. Never open a catalog,
    # connect to a server or read originals while describing dependencies.
    report['access'] = []
    if plan.scoped:
        _, conditional, skipped, _ = result_routes.routes(plan, {})
        for key, step in plan.nodes.items():
            access = step['config'].get('access')
            if access is None:
                continue
            report['access'].append(dict(
                node=key, route='skipped' if key in skipped else 'conditional' if key in conditional else 'active',
                originals=access['tools'], instructions=[p['id'] for p in access['instructions']],
                servers=[s['server'] for s in access.get('mcp', [])],
                runTools=access.get('runTools', False)))
    report['needsOriginals'] = bool(plan.scoped and inspection.requires_originals(plan, {}))
    try:
        inspection.check_start(definition)
    except ValueError as issue:
        # A structural review can be useful while setup is still incomplete.
        report['blocker'] = str(issue)
    return definition, report


def read_file(path):
    if path.resolve() != path.absolute():
        raise ValueError('Select a direct path to a regular Cycle file')
    with open(path, 'rb', opener=lambda name, flags: os.open(
            name, flags | os.O_NOFOLLOW | os.O_NONBLOCK)) as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError('Select a regular Cycle file')
        return handle.read(graph.LIMIT + 1)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--version', action='version',
                        version=f'Clauck review {build_id.VERSION} (build {build_id.BUILD})')
    parser.add_argument('file', type=Path)
    parser.add_argument('--expect', help='Full digest from a separate review')
    args = parser.parse_args()
    try:
        _, report = review(read_file(args.file), args.expect)
    except (OSError, RuntimeError, TypeError, UnicodeError):
        parser.error('Cannot read this Cycle. Use a regular UTF-8 file and check access.')
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(report, ensure_ascii=True, sort_keys=True, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
