"""Check a reviewed release note twice. Keep the note and raw reports out of CI logs."""
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
CLI = HERE.parents[2] / 'studio' / 'cli.py'
COMMAND = [sys.executable, '-B', str(CLI), 'run', '--stable', '--json-errors',
           '--graph', str(HERE / 'cycle.json'), '--input', '-', '--max-nodes', '4', '--call-limit', '0']


def check():
    path = HERE / 'note.md'
    if path.is_symlink() or not path.is_file():
        sys.exit('Supply a regular note.md file.')
    with path.open('rb') as source:
        data = source.read(65537)
    if len(data) > 65536:
        sys.exit('Keep note.md at or below 64 KiB.')
    text = data.decode('utf-8').replace('\r\n', '\n').replace('\r', '\n')
    # Allow the first and last lines to match the same literal markers.
    note = '\n' + text + '\n'
    payload = json.dumps({'note': note}).encode()
    previous = None
    for _ in range(2):
        run = subprocess.run(COMMAND, input=payload, capture_output=True, timeout=30)
        if run.returncode:
            if run.returncode == 3:
                issues = json.loads(run.stdout).get('issues', [])
                for issue in issues:
                    label = {'verify': 'Verification', 'rollback': 'Rollback'}.get(issue.get('node'))
                    if label and issue.get('status') == 'failed':
                        print('Check the line ## ' + label + ' in note.md.', file=sys.stderr)
                        return 3
            print('Cycle stopped. CLI exit', run.returncode, file=sys.stderr)
            return run.returncode if run.returncode > 0 else 1
        report = json.loads(run.stdout)
        if (report.get('status') != 'completed' or report.get('callLimit') != 0 or
                report.get('retained') is not False or report.get('issues') != [] or
                report.get('outputs') != {'characters': len(note)} or 'id' in report):
            sys.exit('Unexpected release note report.')
        if previous is not None and previous != run.stdout:
            sys.exit('The two stable reports differ.')
        previous = run.stdout
    print('Release note passed. Both stable reports match.')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(check())
    except (OSError, ValueError, subprocess.TimeoutExpired):
        sys.exit('Check the UTF-8 note, the checkout and the CLI response.')
