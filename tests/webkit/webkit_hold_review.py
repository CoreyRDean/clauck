"""Read a compound failure in a fresh private workspace with an inert marker."""
from contextlib import ExitStack
import os
from pathlib import Path
from unittest.mock import Mock, patch


class Failure(Exception):
    def __init__(self, code, attempted):
        self.code, self.attempted = code, attempted


def seed(app, runs):
    # Only this test engine sees the fake outcomes. The UI engine rejects all calls.
    fake = Mock(side_effect=[Failure('timeout', True), Failure('trial_stopped', False)])
    engine = app.engine.Engine(runs, fake)
    node = app.examples.node
    graph = app.examples.cycle('Seed label review', [
        node('seed', 'Seed', 'input', 0),
        node('label', 'Label seed', 'agent', 1, out='object', prompt='Describe', fields=['name'])
    ], [('seed', 'label')])
    key = engine.create(graph, {'seed': 'Mint'}, ['inference'], call_limit=3)
    first = engine.advance(key)['states']['label']
    if first['status'] != 'uncertain':
        raise ValueError('Expected an unresolved first attempt')
    engine.action(key, 'retry', 'label', first['token'], 'Historical synthetic retry')
    run = engine.advance(key)
    state = run['states']['label']
    if (fake.call_count != 2 or run['status'] != 'failed' or state['error'] != 'trial_stopped'
            or state['retries'] != 1 or run['callBudget']['used'] != 2
            or app.engine.replay_locks(run) != {'label'}):
        raise ValueError('Unexpected synthetic history')
    return key, len(run['events'])


def fixture(app, home, refused, deny):
    if any(home.resolve() != Path(os.environ[k]).resolve() for k in ('HOME', 'TMPDIR', 'CFFIXED_USER_HOME')):
        raise ValueError('Use the isolated WebKit root')
    folder = home / 'studio'
    folder.mkdir(mode=0o700)
    marker = home / 'synthetic-marker.json'
    with marker.open('xb') as stream:
        stream.write(app.graph.encode(dict(version=1, id='f' * 32, status='pending', at=1700000000)))
    stack = ExitStack()
    reads = []

    def snapshot():
        return {p.name: p.read_bytes() for p in [marker, *(folder / 'runs').iterdir()]}

    class ReviewFixture(app.Studio):
        def request(self, op, data, **kwargs):
            if op in ('updates', 'inbox', 'draft-list', 'draft-load', 'validate'):
                return super().request(op, data, **kwargs)
            if op != 'read' or data != dict(id=key, display=True) or not kwargs.get('local_log'):
                refused.append(op)
                raise ValueError('Expected a read-only review')
            view = super().request(op, data, **kwargs)
            summary = view.get('recoveryReview', {})
            expected = dict(candidate=True, reason='candidate', revision=revision, attempts=2,
                            uncertainFailures=1, guardRefusals=1, disposition='unknown', holdBinding='unbound')
            if (view.get('providerHold') != 'prior_attempt' or view.get('replayBlocked') != ['label']
                    or any(summary.get(k) != v for k, v in expected.items())):
                raise ValueError('Expected an unknown original result and an unbound pending marker')
            reads.append(view['frame'])
            return view

        def verify_hold(self, result):
            if (result != dict(id=key, node='label', reviewed=True) or len(reads) != 2
                    or len(set(reads)) != 1 or before != snapshot() or self.active):
                raise ValueError('The review changed state or did not reopen the same run')

        def stop(self):
            try:
                super().stop()
            finally:
                stack.close()

    try:
        # The test has no account, real guard store or provider process.
        stack.enter_context(patch.object(app.trial_state, 'STORE', home / 'unused-guard'))
        stack.enter_context(patch.object(app.trial_state, 'inspect_pending',
                                         lambda: app.graph.loads(marker.read_bytes())))
        stack.enter_context(patch.object(app.codex_adapter, 'description', lambda: dict(adapter='offline')))
        for owner, names in (
                (app.trial_state, ('locked', 'inspect_locked')),
                (app.codex_adapter, ('invoke', '_invoke', '_process', '_run', '_probe', 'status')),
                (app.provider_review, ('_read_account', '_compare', '_verify')),
                (app.provider, ('read', 'remember', 'forget'))):
            for name in names:
                stack.enter_context(patch.object(owner, name, deny))
        key, revision = seed(app, folder / 'runs')
        before = snapshot()
        return ReviewFixture(folder, invoke=deny)
    except BaseException:
        stack.close()
        raise
