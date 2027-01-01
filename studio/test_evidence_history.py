"""Synthetic Studio receipts only. No service calls, selections or filesystem grants."""
import copy
import json
import unittest
from unittest.mock import patch

import agent_files
import evidence_history
import ref_tools
import source_checks


DOCS = {'S1/a.md': b'hello unseen text', 'S1/b.md': b'other'}
POLICY = dict(web=True, files=True, calls=40, kib=32)


def fixture(count=2):
    unit = dict(name='Local-references.md', text='The operator selected %s local documents. More.' % count)
    return dict(reference='private-grant', inputs=dict(source=dict(units=[unit])),
                events=[dict(event='created', seq=1, node='')])


def emit(run, kind, node='draft', attempt=1, **data):
    run['events'].append(dict(event=kind, node=node, attempt=attempt, seq=len(run['events']) + 1, **data))


def add_attempt(run, reader, node='draft', attempt=1, legacy=False, end='inference', policy=POLICY):
    emit(run, 'started', node, attempt, versions=dict(source=str(attempt)*64), workTools=policy)
    if not legacy:
        for number, record in enumerate(reader.evidence, 1):
            emit(run, 'reference', node, attempt, ordinal=number, record=record)
    if end:
        emit(run, end, node, attempt, evidence=reader.evidence)


def work(run, replies, name='search_web', args=None, policy=POLICY, terms=('Maple',)):
    emit(run, 'started', workTools=policy)
    receipts = []
    session = agent_files.Session(None, policy, None, receipts.append, lambda: False, terms=terms)
    with patch.object(session, '_call', side_effect=replies):
        for index in range(len(replies)):
            try:
                session.call(name, args or dict(query='Maple'))
            finally:
                emit(run, 'work-tool', ordinal=index + 1, record=receipts[-1])


class History(unittest.TestCase):
    def test_web_without_originals(self):
        run = fixture(47)
        work(run, [dict(text='https://example.invalid'), dict(text=''), ValueError('hidden error'), dict(text='other')])
        emit(run, 'error', evidence=[], error='hidden error')
        before = copy.deepcopy(run)
        result = evidence_history.summarize(run)
        self.assertEqual(run, before)
        self.assertEqual(result['web'], dict(attempted=4, succeeded=3, failed=1))
        self.assertEqual(result['originals']['attempted'], 0)
        self.assertEqual(result['selected'], 47)
        self.assertEqual(result['coverage']['excerpted'], 0)
        self.assertEqual([e['ok'] for e in result['events']], [True, True, False, True])
        self.assertIn('URLs', str(result['omissions']))
        for token in ('example.invalid', 'hidden', 'private-grant'):
            self.assertNotIn(token, json.dumps(result))

    def test_every_unapproved_call_is_a_denial(self):
        run = fixture()
        work(run, [dict(text='not sent')] * 4, terms=())
        self.assertEqual(evidence_history.summarize(run)['web'], dict(attempted=4, succeeded=0, failed=4))

    def test_interruption_without_attempt_number(self):
        run = fixture()
        del run['reference']
        work(run, [dict(text='')])
        run['events'].append(dict(event='interrupted', node='draft', seq=4, status='uncertain'))
        result = evidence_history.summarize(run)
        self.assertEqual(result['events'][0]['outcome'], 'interrupted')
        self.assertEqual(result['selected'], 0)

    def test_operation_before_delivery(self):
        run = fixture()
        with self.assertRaises(ValueError):
            work(run, [dict(text='x'*2048)], 'read_file', dict(path='hidden.md'), dict(POLICY, kib=1))
        result = evidence_history.summarize(run)
        self.assertEqual(result['files'], dict(attempted=1, succeeded=0, failed=1))
        row, = result['events']
        self.assertFalse(row['operationOk'])
        # Older operations used ok=True even if the reply was never delivered.
        run['events'][-1]['record']['ok'] = True
        old = evidence_history.summarize(run)
        self.assertTrue(old['events'][0]['operationOk'])
        self.assertFalse(old['events'][0]['ok'])
        self.assertEqual(row['bytes'], 0)
        self.assertNotIn('hidden', str(result))

    def test_listing_empty_search_and_rejection(self):
        run = fixture()
        reader = ref_tools.Reader(DOCS)
        reader.call('list_sources', {})
        reader.call('search_sources', dict(query='absent'))
        reader.call('read_source', dict(id='S1/missing'))
        add_attempt(run, reader, end='interrupted')
        result = evidence_history.summarize(run)
        self.assertEqual(result['originals'], dict(attempted=3, succeeded=2, failed=1))
        self.assertEqual(result['coverage'], dict(selectedKnown=True, listed=2, excerpted=0, bytes=0, full=0))
        self.assertEqual(result['events'][1]['results'], [])

    def test_revisions_and_identical_passages(self):
        run = fixture()
        reader = ref_tools.Reader(DOCS)
        for offset in [0, 0, 4]:
            reader.call('read_source', dict(id='S1/a.md', start=offset, limit=8))
        add_attempt(run, reader, end='error')
        emit(run, 'invalidated', previous=dict(evidence=reader.evidence))
        add_attempt(run, reader, attempt=2, end=None)
        reader = ref_tools.Reader(DOCS)
        reader.call('search_sources', dict(query='hello'))
        add_attempt(run, reader, node='sub/draft', legacy=True)
        result = evidence_history.summarize(run, 'draft')
        self.assertEqual(result['originals']['attempted'], 6)
        self.assertEqual(result['coverage']['bytes'], 12)
        self.assertEqual(result['events'][3]['versions'], dict(source='2'*64))
        self.assertEqual(result['events'][0]['outcome'], 'error')
        self.assertEqual(result['events'][3]['outcome'], 'unknown')
        self.assertEqual(result['events'][2]['results'][0]['start'], 4)
        result = evidence_history.summarize(run)
        self.assertEqual(result['originals']['attempted'], 7)
        self.assertTrue(result['events'][-1]['terminalOnly'])
        self.assertGreater(result['events'][-1]['passageBytes'], 0)
        self.assertNotIn('unseen', str(result))
        self.assertNotIn('hello', str(result))

    def test_verified_inventory_not_read(self):
        run = fixture()
        initial = source_checks.measure(DOCS, b'example request', initial=True, full=True)
        run['events'][0]['initialEvidence'] = initial
        self.assertEqual(evidence_history.summarize(run)['originals']['attempted'], 0)
        reader = ref_tools.Reader(DOCS)
        reader.call('read_source', dict(id='S1/a.md'))
        add_attempt(run, reader)
        self.assertEqual(evidence_history.summarize(run)['coverage']['full'], 1)
        initial['text'] += '\n"bad.md" 3 ' + '0'*64
        self.assertEqual(evidence_history.summarize(run)['coverage']['full'], 0)

    def test_malformed_and_untrusted(self):
        run = fixture()
        run['inputs'] = {}
        reader = ref_tools.Reader(DOCS)
        reader.call('list_sources', {})
        add_attempt(run, reader)
        run['events'][2]['record']['results'][0]['id'] = 'S1/Users/hidden'
        result = evidence_history.summarize(run)
        self.assertFalse(result['coverage']['selectedKnown'])
        self.assertEqual(result['events'], [])
        self.assertNotIn('hidden', str(result))

    def test_zero_byte_reference(self):
        run = fixture()
        reader = ref_tools.Reader(DOCS)
        reader.budget(40, 1024)
        with self.assertRaises(ValueError):
            for _ in range(40):
                reader.call('read_source', dict(id='S1/missing'))
        add_attempt(run, reader, policy=dict(POLICY, kib=1))
        result = evidence_history.summarize(run)
        self.assertEqual(result['originals']['failed'], len(reader.evidence))
        self.assertEqual(result['events'][-1]['bytes'], 0)
