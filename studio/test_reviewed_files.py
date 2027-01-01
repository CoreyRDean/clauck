"""Read and save the selected documents through the exact final approval."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import app
import examples
import graph
import inspection
import packet


def cycle(*, wrapper=False, next_step=False):
    node = examples.node
    config = graph.encode(dict(version=1, documents={'Prompt.txt': '/request', 'Notes.md': '/brief/notes',
                                                     'Data.json': '/brief/data'})).decode()
    nodes = [node('request', 'Proposed prompt', 'input', 0),
             node('brief', 'Context', 'input', 0, 405, out='object'),
             node('packet', 'Prepare files', 'script', 1, out='object', op='documents', arg=config),
             node('accept', 'Approve these files', 'human', 2, out='object', prompt='Read each file.')]
    wires = [('request', 'packet'), ('brief', 'packet'), ('packet', 'accept')]
    if wrapper:
        nodes.append(node('allData', 'Packet and request', 'script', 2, 420, out='object', op='collect', arg=''))
        wires.pop()
        wires.extend([('request', 'allData'), ('packet', 'allData'), ('allData', 'accept')])
    if next_step:
        nodes.append(node('deliver', 'Later result', 'script', 3, out='object', op='identity', arg=''))
        wires.append(('accept', 'deliver'))
    return examples.cycle('Three documents', nodes, wires)


class ReviewedFiles(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.provider = Mock(side_effect=AssertionError('Unexpected model request'))
        self.addCleanup(self.provider.assert_not_called)
        reveal = patch('run_outputs._reveal', return_value=True)
        self.reveal = reveal.start()
        self.addCleanup(reveal.stop)
        self.start()

    def start(self):
        self.host = app.Studio(self.home, self.provider)
        self.addCleanup(self.host.stop)

    def prepare(self, **options):
        self.text = 'Ask me about the garden.\r\n' * 780 + 'Then wait for my choice. 🌱\n'
        self.context = dict(notes='An exact note.\n', data={'z': 'x', 'a': [0.03]}, private='Omitted from files')
        self.key = self.host.engine.create(cycle(**options), dict(request=self.text, brief=self.context),
                                           [], call_limit=0)
        waiting = self.host.engine.advance(self.key)
        self.assertEqual(waiting['status'], 'waiting')
        self.token = waiting['states']['accept']['token']
        args = dict(id=self.key, node='accept', token=self.token)
        self.assertNotIn('fileNames', self.host.request('decision', args))
        self.assertNotIn('reviewedFiles', self.read())
        return self.host.request('decision', args, local_log=True)

    def read(self):
        return self.host.request('read', dict(id=self.key, display=True), local_log=True)

    def approve(self):
        self.host.engine.action(self.key, 'approve', 'accept', self.token)
        self.final = self.host.engine.advance(self.key)
        self.assertEqual(self.final['status'], 'completed')
        self.args = dict(id=self.key, digest=self.final['digest'], confirmPrivate=True, fresh=False,
                         expected=self.final['events'][-1]['seq'])
        self.archive, = inspection.bundles(self.final)

    def save(self, local=True, **overrides):
        args = dict(self.args, archive=self.archive)
        args.update(overrides)
        return self.host.request('show-outputs', args, local_log=local)

    def test_preserve_exact_files_and_original_output_after_relaunch(self):
        pending = self.prepare()
        self.assertEqual(pending['fileNames'], ['Data.json', 'Notes.md', 'Prompt.txt'])
        self.approve()
        self.host.stop()
        self.start()
        view = self.read()
        self.assertEqual(view['reviewedFiles'], [dict(archive=self.archive, names=pending['fileNames'])])
        proof, = view['resultApprovals']
        self.assertEqual(proof['output'], self.archive['node'])
        self.assertEqual(proof['node'], self.archive['gate'])
        self.assertEqual(view['events'][proof['seq'] - 1]['event'], 'approve')
        self.assertNotIn(self.text, str(proof))
        self.assertNotIn('reviewedFiles', self.host.request('read', dict(id=self.key, display=True)))
        original = self.host.request('show-outputs', self.args, local_log=True)
        self.assertEqual((Path(original['path'])/'accept.json').read_bytes(), graph.encode(pending['candidate']))
        record = self.save()
        self.assertTrue(record['created'] and record['matches'])
        folder = Path(record['path'])
        self.assertNotEqual(folder, Path(original['path']))
        self.assertEqual({p.name: p.read_bytes() for p in folder.iterdir()}, {
            'Data.json': graph.encode(self.context['data']), 'Notes.md': self.context['notes'].encode(),
            'Prompt.txt': self.text.encode()})
        self.assertFalse(self.save()['created'])
        (folder/'Prompt.txt').write_text('Personal edits')
        self.assertFalse(self.save()['matches'])
        self.assertEqual((folder/'Prompt.txt').read_text(), 'Personal edits')
        replacement = self.save(fresh=True)
        self.assertEqual((Path(replacement['path'])/'Prompt.txt').read_bytes(), self.text.encode())
        self.assertEqual(self.host.engine.peek(self.key), self.final)
        packet.evidence(self.final)

    def test_invalid_request_cannot_choose_bytes_or_destination(self):
        self.prepare()
        self.approve()
        for changes in [dict(archive=None), dict(archive=dict(self.archive, gate='packet')),
                        dict(archive=dict(self.archive, bytes=float(self.archive['bytes']))),
                        dict(archive=dict(self.archive, sha256='a'*64)), dict(expected=self.args['expected']-1),
                        dict(confirmPrivate=1), dict(local=False), dict(names=['other']), dict(path='other')]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.save(**changes)
        self.assertFalse((self.home/'outputs').exists())
        self.reveal.assert_not_called()

    def test_other_files_and_symlink_are_never_treated_as_reviewed(self):
        self.prepare()
        self.approve()
        folder = Path(self.save()['path'])
        (folder/'Other.md').write_text('Extra')
        self.assertFalse(self.save()['matches'])
        self.reveal.assert_called_with(folder)
        (folder/'Prompt.txt').unlink()
        (folder/'Prompt.txt').symlink_to(folder/'Other.md')
        self.reveal.reset_mock()
        with self.assertRaises((OSError, ValueError)):
            self.save()
        self.reveal.assert_not_called()
        self.assertEqual((folder/'Other.md').read_text(), 'Extra')

    def test_no_replacement_of_larger_or_intermediate_results(self):
        for options in [dict(wrapper=True), dict(next_step=True)]:
            with self.subTest(options=options):
                pending = self.prepare(**options)
                if options.get('wrapper'):
                    self.assertFalse(pending['fileNames'])
                self.approve()
                self.assertEqual(self.read()['reviewedFiles'], [])
                with self.assertRaises(ValueError):
                    self.save()
        self.reveal.assert_not_called()
        self.assertFalse((self.home/'outputs').exists())


if __name__ == '__main__':
    unittest.main()
