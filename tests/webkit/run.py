"""Start a private Studio fixture and check its saved graph against the WebKit editor."""
import argparse
import json
import os
from pathlib import Path
import secrets
import signal
import struct
import subprocess
import sys
import tempfile
import threading

HERE = Path(__file__).resolve().parent
ALLOWED = frozenset(('updates', 'parse', 'validate', 'save', 'inbox', 'pin',
                     'draft-list', 'draft-save', 'draft-load', 'draft-delete'))


CASES = {
    'file-label.js': (),
    'run-setup.js': (),
    'cycle-review.js': ('review-cycle', 'comments-load', 'resource-inventory', 'services'),
    'run-here.js': ('rehearse', 'run-to-plan', 'start', 'read'),
    'reserve.js': (),
    'hold-review.js': (),
    'unknown.js': (),
    'rehearsal.js': ('rehearse',),
    'graph.js': ('save',),
    'command.js': (),
    'empty.js': (),
    'library-repair.js': (),
    'copy.js': ('save', 'copy-graph'),
    'json-draft.js': (),
    'composer.js': (),
    'connect.js': (),
    'gate-form.js': ('form',),
    'form-prefill.js': ('form',),
    'form-option.js': ('form', 'save'),
    'form-repair.js': ('form', 'save'),
    'form-types.js': ('decision', 'preview-answers', 'defer'),
    'manual.js': ('decision','preview-answers'),
    'result.js': ('read',),
    'human-return.js': ('decision', 'defer'),
    'document.js': ('decision', 'comments-load'),
    'loop.js': (),
    'layout.js': (),
    'schedule.js': ('schedule-list', 'schedule-preview'),
}


def prepare(path):
    path = path.resolve(strict=True)
    if path.parent == HERE and path.name in CASES:
        return path.name, (HERE / 'common.js').read_text() + '\n' + path.read_text()
    return None, path.read_text()


def restricted(app, home, refused, case=None):
    allowed = ALLOWED if case is None else (ALLOWED - {'save'}) | set(CASES[case])

    def deny(*args, **kwargs):
        refused.append('provider')
        raise ValueError('No provider in the fixture')

    if case == 'unknown.js':
        import webkit_unknown
        return webkit_unknown.fixture(app, home, refused, deny)
    if case == 'hold-review.js':
        import webkit_hold_review
        return webkit_hold_review.fixture(app, home, refused, deny)
    if case == 'reserve.js':
        import webkit_reserve
        return webkit_reserve.fixture(app, home, refused, deny)

    class Fixture(app.Studio):
        def request(self, op, data, **kwargs):
            # The editor can finish its read-only startup check while the reader opens.
            if (case == 'document.js' and op == 'resource-inventory' and kwargs.get('local_log') is True
                    and data == {'graph': app.examples.library()[0]}):
                return super().request(op, data, **kwargs)
            if op not in allowed:
                refused.append(op)
                raise ValueError('Operation unavailable in the fixture')
            return super().request(op, data, **kwargs)

    return Fixture(home / 'studio', invoke=deny)


def seed(app, studio, case):
    if case == 'library-repair.js':
        import webkit_library_seed
        return webkit_library_seed.seed(app, studio)
    if case == 'form-types.js':
        import webkit_form_seed
        return webkit_form_seed.seed(app, studio)
    if case in ('manual.js', 'result.js'):
        fields = [dict(id='selected_activities', label='Which activities?', kind='multiple',
                       required=True, source='', help='', options=[
                           dict(label='Reading',value='reading_1',detail='',source=''),
                           dict(label='Workshop',value='workshop_2',detail='',source='')]),
                  dict(id='sign_text',label='Sign text',kind='text',required=False,source='/card',help='',options=[]),
                  dict(id='attendees',label='How many?',kind='number',required=True,source='',help='',options=[])]
        if case == 'result.js':
            import webkit_result_seed
            return webkit_result_seed.seed(app, studio, fields)
        form = dict(version=1,mode='manual',fields=fields,instructions='')
        n = app.examples.node
        g = app.examples.cycle('Library workshop', [
            n('card','Greeting','input',0),
            n('gate','Plan an event','human',1,out='object',prompt='Prepare the welcome sign.',form=form)
        ], [('card','gate')])
        if app.graph.effects(g):
            raise ValueError('The manual fixture must stay offline')
        key = studio.engine.create(g, dict(card='Welcome to River Library!'), [])
        if studio.engine.advance(key)['status'] != 'waiting':
            raise ValueError('The form did not open')
        return key
    if case == 'document.js':
        n = app.examples.node
        cycle = app.examples.cycle('Station guide', [
            n('guide', 'Guide', 'input', 0),
            n('gate', 'Check the timetable', 'human', 1, prompt='Review the guide.')
        ], [('guide', 'gate')])
        value = ('# Evening service\r\n## R14 — Last train\r\n'
                 '| Route | Time |\r\n| --- | --- |\r\n| Harbour | 22:48 |\r\n'
                 '~~~text\r\n## T11: A diagram only  \r\n~~~\r\n'
                 '## T14 — Check the board\r\nRequirement: R14\r\n'
                 'Status: passed\r\n<img src="not-a-file" alt="literal">')
        key = studio.engine.create(cycle, {'guide': value}, [])
        waiting = studio.engine.advance(key)
        if waiting['status'] != 'waiting':
            raise ValueError('The offline guide did not reach its decision')
        return key, waiting['states']['gate'], len(waiting['events'])
    if case == 'human-return.js':
        router = next(g for g in app.examples.library() if g['name'] == 'Review router')
        if app.graph.effects(router):
            raise ValueError('Expected an offline example')
        key = studio.engine.create(router, {'ready': True}, [])
        run = studio.engine.advance(key)
        if run['status'] != 'waiting':
            raise ValueError('Expected one manual review')
        return key


def verify_case(app, studio, case, result, pending):
    if case == 'library-repair.js':
        import webkit_library_seed
        return webkit_library_seed.verify(app, studio, result, pending)
    if case in ('rehearsal.js', 'run-setup.js', 'cycle-review.js'):
        if any(studio.runs.iterdir()) or any(studio.library.iterdir()):
            raise ValueError('The offline fixture created durable work')
        return
    if case == 'run-here.js':
        ids = {row['id'] for row in result['results']}
        if (len(ids) != 2 or ids != {p.stem for p in studio.runs.glob('*.json')}
                or any(studio.library.iterdir())):
            raise ValueError('Expected just two scoped runs and no saved graph')
        for row, word, status in zip(result['results'], ['apple', 'Apple'], ['completed', 'skipped']):
            snapshot = studio.engine.read(row['id'])
            if (snapshot['status'] != 'completed' or snapshot['states']['match']['status'] != status or
                    snapshot['states']['word']['output'] != word or
                    set(snapshot['states']) != {'word','equal','match'}):
                raise ValueError('Unexpected stored branch or scope')
        return
    if case == 'result.js':
        import webkit_result_seed
        return webkit_result_seed.verify(app, studio, result, pending)
    if case == 'unknown.js':
        return studio.verify_unknown(result)
    if case == 'hold-review.js':
        return studio.verify_hold(result)
    if case == 'reserve.js':
        return studio.verify_reserve(result)
    if case == 'form-types.js':
        import webkit_form_seed
        return webkit_form_seed.verify(app, studio, result, pending)
    if case == 'document.js':
        key, gate, count = pending
        run = studio.engine.peek(key)
        if (run['status'] != 'waiting' or run['states']['gate'] != gate
                or len(run['events']) != count or result != {'read': True}):
            raise ValueError('Reading changed the pending approval')
        return
    if case == 'human-return.js':
        ticket, = studio.request('inbox', {})['items']
        if ticket['id'] != pending or ticket['node'] != 'gate' or not pending.startswith(result['runPrefix']):
            raise ValueError('The pending review changed')
        view = studio.inbox.read(pending, 'gate', ticket['token'])
        if view['digest'] != result['digest'] or view['draft']['note'] != result['note']:
            raise ValueError('The reopened draft differs from the saved one')
    elif case == 'manual.js':
        if studio.engine.read(pending)['status'] != 'waiting' or result['answers'] != dict(
                attendees=0, sign_text='Welcome, readers!', selected_activities=['reading_1','workshop_2']):
            raise ValueError('The draft answers changed or the rehearsal submitted a decision')
    elif case == 'schedule.js':
        if studio.request('schedule-list', {})['schedules']:
            raise ValueError('Preview changed the schedule list')
    elif case == 'copy.js':
        original = app.examples.library()[0]
        copy = dict(original, name=result['copyName'], version='1.0.0')
        pins = [app.graph.digest(g) for g in (original, copy)]
        if pins != [result['originalDigest'], result['copyDigest']] or len(set(pins)) != 2:
            raise ValueError('Copy or original ID differs')
        if set(p.stem for p in studio.library.glob('*.json')) != set(pins):
            raise ValueError('Expected the original and one copy')
        if [studio.versions.read(pin) for pin in pins] != [original, copy]:
            raise ValueError('Unexpected graph on disk')
    elif case == 'connect.js':
        if result['graph'] != app.examples.library()[0] or app.graph.digest(result['graph']) != result['digest']:
            raise ValueError('Reconnecting changed the graph')


def verify(app, studio, report, image):
    result = report['result']
    graph = result['graph']
    key = app.graph.digest(graph)
    if key != result['digest'] or graph != app.examples.library()[0]:
        raise ValueError('The editor, validation and bundled graph disagree')
    if list(studio.library.glob('*.json')) != [studio.library / (key + '.json')]:
        raise ValueError('Expected exactly one saved graph')
    if app.graph.loads((studio.library / (key + '.json')).read_bytes()) != graph:
        raise ValueError('Saved graph differs from the editor')
    return dict(graph=graph['name'], digest=key, png=str(image))


def check_capture(image):
    with image.open('rb') as stream:
        header = stream.read(24)
    if header[:8] != b'\x89PNG\r\n\x1a\n' or min(struct.unpack('>II', header[16:])) < 320:
        raise ValueError('Invalid WebKit capture')


def run(args, home):
    os.environ.clear()
    os.environ.update(HOME=str(home), TMPDIR=str(home), CFFIXED_USER_HOME=str(home),
                      PATH='/usr/bin:/bin', LANG='en_US.UTF-8')
    sys.path.insert(0, str(args.studio.resolve(strict=True)))
    sys.path.insert(1, str(HERE))
    import app
    refused = []
    case, script = prepare(args.case)
    studio = restricted(app, home, refused, case)
    try:
        pending = seed(app, studio, case)
        with app.Server(('127.0.0.1', 0), app.Handler) as server:
            server.studio = studio
            server.session = secrets.token_urlsafe(32)
            payload = dict(url=f'http://127.0.0.1:{server.server_port}/#{server.session}',
                           script=script, width=args.width, height=args.height)
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                child = subprocess.run([str(args.binary.resolve(strict=True))], cwd=args.output,
                                       input=json.dumps(payload).encode(), stdout=subprocess.PIPE,
                                       timeout=50, check=True)
            finally:
                server.shutdown()
                worker.join()
        report = json.loads(child.stdout)
        image = args.output / 'view.png'
        if refused or report.get('ok') is not True:
            raise ValueError(dict(refused=refused, report=report))
        check_capture(image)
        if case == 'graph.js':
            return verify(app, studio, report, image)
        verify_case(app, studio, case, report['result'], pending)
        return dict(result=report['result'], png=str(image))
    finally:
        studio.stop()


def interrupt(*_):
    raise KeyboardInterrupt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('binary', type=Path)
    parser.add_argument('output', type=Path, help='A new directory for the screenshot')
    parser.add_argument('--studio', type=Path, default=HERE.parents[1] / 'studio')
    parser.add_argument('--case', type=Path, default=HERE / 'graph.js', help='Trusted local JS function body')
    parser.add_argument('--width', type=int, default=1342)
    parser.add_argument('--height', type=int, default=843)
    options = parser.parse_args()
    os.umask(0o077)
    options.output.mkdir(mode=0o700)
    signal.signal(signal.SIGTERM, interrupt)
    with tempfile.TemporaryDirectory(dir=options.output.resolve()) as tmp:
        print(json.dumps(run(options, Path(tmp))))
