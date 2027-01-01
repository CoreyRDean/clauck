"""Confirmed private copies preserve the user's files and the original review boundary."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import app
import examples
import graph
import inspection
import packet
import showcase


class RunOutputs(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name).resolve()
        trap = Mock(side_effect=AssertionError('No provider in this test'))
        self.addCleanup(trap.assert_not_called)
        self.studio = app.Studio(self.home, trap)
        self.addCleanup(self.studio.stop)
        self.engine = self.studio.engine
        finder = patch('run_outputs._reveal', return_value=True)
        self.reveal = finder.start()
        self.addCleanup(finder.stop)

    def run_local(self, cycle, inputs):
        key = self.engine.create(cycle, inputs, [], call_limit=0)
        return self.engine.advance(key)

    def show(self, run, *, local=True, **changes):
        payload = dict(id=run['id'], expected=run['events'][-1]['seq'],
                       digest=run['digest'], confirmPrivate=True, fresh=False)
        payload.update(changes)
        return self.studio.request('show-outputs', payload, local_log=local)

    def folder(self, run, *, created=True, fresh=False):
        self.reveal.reset_mock()
        result = self.show(run, fresh=fresh)
        self.reveal.assert_called_once()
        self.assertIs(result['shown'], True)
        self.assertIs(result['created'], created)
        path = Path(result['path'])
        self.assertTrue(path.is_dir())
        self.assertFalse(path.is_symlink())
        self.assertIn(self.home, path.resolve().parents)
        self.assertNotIn(self.studio.delivery.root.resolve(), path.resolve().parents)
        self.assertEqual(path.stat().st_mode & 0o077, 0)
        return path

    def test_festival_only_final_files_with_or_without_upstream_approval(self):
        cycle, sample = showcase.example()
        self.assertEqual(graph.interface(cycle)[1], {'packet': 'object'})
        for ask in (False, True):
            with self.subTest(ask=ask):
                run = self.run_local(cycle, dict(sample['inputs'], ask=ask, rain=ask))
                key = run['id']
                if ask:
                    self.assertEqual(run['status'], 'waiting')
                    self.reveal.reset_mock()
                    with self.assertRaises(ValueError):
                        self.show(run)
                    self.reveal.assert_not_called()
                    self.engine.action(key, 'approve', 'approval', run['states']['approval']['token'])
                    run = self.engine.advance(key)
                self.assertEqual(run['status'], 'completed')
                self.assertEqual(inspection.bundles(run), [])
                info = run['states']['packet']['output']
                docs = info['documents']
                config = next(n['config'] for n in cycle['nodes'] if n['id'] == 'packet')
                _, raw = packet.documents(dict(heading=docs['Festival.txt'], sheets=docs['Crew-cards.md']),
                                          config['arg'])
                verified = packet.verify(raw, info['sha256'])
                path = self.folder(run)
                self.assertEqual({p.name for p in path.iterdir()}, {'Festival.txt', 'Crew-cards.md'})
                for name in ('Festival.txt', 'Crew-cards.md'):
                    file = path / name
                    self.assertFalse(file.is_symlink())
                    self.assertEqual(file.stat().st_mode & 0o077, 0)
                    self.assertEqual(file.read_bytes(), verified[name])
                self.assertEqual(self.engine.peek(key), run)
                with self.assertRaisesRegex(ValueError, 'No matching approved archive'):
                    self.studio.request('approved-bundle', dict(id=key, confirmPrivate=True, archive=info),
                                        local_log=True)

    def test_json_document_is_the_canonical_selected_value_only(self):
        config = graph.encode(dict(version=1, documents={'Team.json': '/source/team'})).decode()
        cycle = examples.cycle('Team only', [
            examples.node('source', 'Roster', 'input', 0, out='object'),
            examples.node('packet', 'Team', 'script', 1, out='object', op='documents', arg=config)
        ], [('source', 'packet')])
        team = dict(venue='Café', count=2)
        run = self.run_local(cycle, dict(source=dict(team=team, note='Do not copy.')))
        file, = self.folder(run).iterdir()
        self.assertEqual(file.name, 'Team.json')
        self.assertEqual(file.read_bytes(), graph.encode(team))

    def text_run(self):
        cycle = examples.cycle('Trim a note', [
            examples.node('source', 'Source', 'input', 0),
            examples.node('private', 'Unconnected input', 'input', 0, 420),
            examples.node('trim', 'Trim', 'script', 1, op='trim', arg='')
        ], [('source', 'trim')])
        return self.run_local(cycle, dict(source='  Rain ☂  ', private='Do not copy this input.'))

    def test_reopen_keeps_edits_and_fresh_copy_uses_original_output(self):
        run = self.text_run()
        path = self.folder(run)
        file, = path.iterdir()
        self.assertEqual(file.suffix, '.txt')
        self.assertEqual(file.read_bytes(), 'Rain ☂'.encode())
        file.write_bytes(b'Local edits')
        self.assertEqual(self.folder(run, created=False), path)
        self.assertEqual(file.read_bytes(), b'Local edits')
        other = self.folder(run, fresh=True)
        self.assertNotEqual(path.resolve(), other.resolve())
        self.assertEqual((other / file.name).read_bytes(), 'Rain ☂'.encode())
        self.assertEqual(file.read_bytes(), b'Local edits')
        self.assertEqual(self.engine.peek(run['id']), run)

    def test_window_confirmation_and_checkpoint_required_before_reveal(self):
        run = self.text_run()
        for changes in (dict(local=False), dict(confirmPrivate=False), dict(confirmPrivate=1),
                        dict(expected=run['events'][-1]['seq'] - 1), dict(digest='a' * 64)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.show(run, **changes)
        journal = self.engine._path(run['id'])
        record = graph.loads(journal.read_bytes())
        record['states']['trim']['output'] = 'Replaced after completion'
        record.pop('checksum')
        journal.write_bytes(graph.encode(dict(record, checksum=graph.digest(record))))
        with self.assertRaises(ValueError):
            self.show(run)
        self.reveal.assert_not_called()
        self.assertFalse(list(self.home.rglob('*.txt')))

    def test_refuse_redirected_output_directory(self):
        run = self.text_run()
        destination = self.home / 'elsewhere'
        destination.mkdir(mode=0o700)
        (self.home / 'outputs').symlink_to(destination, target_is_directory=True)
        with self.assertRaises((ValueError, OSError)):
            self.show(run)
        self.assertEqual(list(destination.iterdir()), [])
        self.reveal.assert_not_called()

    def test_only_matching_verified_evidence_can_be_revealed(self):
        run = self.text_run()
        occurrence = 'a' * 32
        request = dict(id=run['id'], occurrence=occurrence)
        delivery = self.studio.delivery
        archive = delivery.paths(occurrence)[0] / 'local.zip'

        def reveal(local=True, **changes):
            return self.studio.request('reveal-evidence', dict(request, **changes), local_log=local)

        with self.assertRaises((ValueError, FileNotFoundError)):
            reveal(occurrence='c' * 32)
        delivery.intent(occurrence, run['id'], packet.evidence(run), ['local'])
        with self.assertRaises(ValueError):
            reveal()
        self.assertFalse(archive.exists())
        sent = self.studio.request('deliver', dict(request, confirmPrivate=True), local_log=True)
        self.assertEqual(sent['receipt']['copies']['local'], 'verified')
        with self.assertRaises(ValueError):
            reveal(local=False)
        with self.assertRaises(ValueError):
            reveal(id='b' * 32)
        self.reveal.assert_not_called()
        self.assertIs(reveal()['shown'], True)
        self.reveal.assert_called_once_with(archive)
        self.reveal.reset_mock()
        raw = archive.read_bytes()
        changed = bytes([raw[0] ^ 1]) + raw[1:]
        archive.write_bytes(changed)
        with self.assertRaises(ValueError):
            reveal()
        self.assertEqual(delivery.inspect(occurrence)['copies']['local'], 'uncertain')
        self.assertEqual(archive.read_bytes(), changed)
        self.reveal.assert_not_called()


if __name__ == '__main__':
    unittest.main()
