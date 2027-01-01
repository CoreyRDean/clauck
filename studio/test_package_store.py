"""Offline preview packages. No grant, network, account, provider or real home."""
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import agent_access
import agent_catalog
import app
import clauck_release
import graph
import package_store
import portable
import registry


class TestStore(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name).resolve()
        self.home = self.base / "test"
        self.studio = app.Studio(self.home, invoke=self.fail)
        self.block = patch.object(registry, "api", self.fail)
        self.block.start()
        self.addCleanup(self.block.stop)

    def see(self, studio=None):
        return (studio or self.studio).request("store-list", {}, local_log=True)

    def keep(self, row, **kwargs):
        data = dict(digest=row["digest"], preview=row["preview"], acceptLicense=True, confirmed=True)
        return self.studio.request("store-keep", dict(data, **kwargs), local_log=True)

    def sample(self, version='1.0.0', name='garden-headings'):
        return next(r for r in self.see()['items'] if r['identity']['name'] == name
                    and r['identity']['version'] == version)

    def save_skill(self, result, **kwargs):
        request = dict(digest=result['receipt']['digest'], preview=result['preview'],
                       acceptLicense=True, confirmed=True)
        return self.studio.request('store-skill', dict(request, **kwargs), local_log=True)

    def test_library_receipts_only_for_this_window_and_exact_bytes(self):
        sources = lambda: self.studio.request('library-origins', {}, local_log=True)
        with self.assertRaises(ValueError):
            self.studio.request('library-origins', {})
        with self.assertRaises(ValueError):
            self.studio.request('library-origins', {'online': True}, local_log=True)
        self.assertEqual(sources(), dict(items=[], unavailable=0))
        old = self.keep(self.sample())
        cog = self.keep(self.sample(name='clean-label'))
        new = self.keep(self.sample('1.1.0'))
        before = {p:p.read_bytes() for p in self.home.rglob('*') if p.is_file()}
        items = {it['pin']:it for it in sources()['items']}
        self.assertEqual(set(items), {old['pin'], cog['pin'], new['pin']})
        self.assertEqual(items[cog['pin']]['kind'], 'cog')
        self.assertEqual(items[new['pin']]['version'], '1.1.0')
        self.assertEqual(items[old['pin']]['source'], 'Store preview')
        self.assertNotIn('skill', items[new['pin']])
        self.assertEqual(before, {p:p.read_bytes() for p in self.home.rglob('*') if p.is_file()})
        path = package_store._storage(self.studio, self.sample())
        path.write_bytes(b'{}')
        (self.studio.library / (cog['pin'] + '.json')).unlink()
        data = sources()
        self.assertEqual([it['pin'] for it in data['items']], [new['pin']])
        self.assertEqual(data['unavailable'], 2)
        self.assertEqual(path.read_bytes(), b'{}')

    def test_local_store_receipts_never_follow_a_relocated_cycles_folder(self):
        self.keep(self.sample())
        folder = self.studio.library
        moved = self.home / 'not-the-library'
        folder.rename(moved)
        folder.symlink_to(moved, target_is_directory=True)
        read = package_store._local_bytes
        def no_cycles(path):
            self.assertNotEqual(path.parent, folder)
            return read(path)
        with patch.object(package_store, '_local_bytes', side_effect=no_cycles):
            self.assertEqual(package_store.library_origins(self.studio), dict(items=[], unavailable=1))

    def test_save_is_independent_of_skill_and_review(self):
        row = self.sample()
        with self.assertRaises(ValueError):
            self.save_skill(row)
        result = self.keep(row)
        self.assertFalse(result['skill']['ready'])
        self.assertEqual(result['skill'], row['skill'])
        with self.assertRaises(ValueError):
            agent_access._review(self.home, result['graph'])
        with self.assertRaises(ValueError):
            self.studio.request('store-skill', {})
        for bad in [dict(confirmed=1), dict(acceptLicense=False), dict(preview=row['preview']),
                    dict(text='Other content'), dict(digest=self.sample('1.1.0')['digest'])]:
            with self.assertRaises(ValueError):
                self.save_skill(result, **bad)
        self.assertFalse((self.home/'skill-versions').exists())
        self.assertFalse(self.studio.agent_reviews)
        self.assertEqual(self.save_skill(result)['skill'], dict(row['skill'],ready=True))
        self.assertFalse(self.studio.agent_reviews)
        with self.assertRaises(ValueError):
            self.save_skill(result)
        self.assertTrue(self.sample()['skill']['ready'])
        with self.assertRaises(ValueError):
            self.save_skill(self.keep(self.sample(name='garden-labels')))

    def test_nested_versions_resolve_independently_and_keep_local_skill(self):
        before = agent_catalog.add(self.home, 'label-style', 'My own guidance')
        versions = {}
        for v in ('1.0.0', '1.1.0'):
            result = self.keep(self.sample(v))
            with self.assertRaises(ValueError):
                agent_access._review(self.home, result['graph'])
            versions[v] = result
            self.save_skill(result)
        local = self.home/'agent-skills'/'label-style.md'
        self.assertEqual(local.read_text(), 'My own guidance')
        with patch.object(Path, 'home', return_value=self.base/'fixture'):
            rows = agent_catalog.catalog(self.home)['instructions']
        digests = {v['skill']['digest'] for v in versions.values()} | {before['digest']}
        self.assertEqual({r['digest'] for r in rows if r['id']=='studio/label-style'}, digests)
        local.write_text('The local file changed')
        with self.assertRaises(ValueError):
            agent_catalog.preview(self.home, before['id'], before['digest'])
        for item in versions.values():
            agents = agent_access._review(self.home, item['graph'])
            self.assertEqual(len(agents), 2)
            for a in agents:
                row, = a['instructions']
                self.assertEqual((row['digest'],row['text']),(item['skill']['digest'],item['skill']['text']))
                self.assertFalse(a['tools'])
                self.assertNotIn('runTools',a)
            self.assertNotIn(item['skill']['text'].strip(), graph.encode(item['graph']).decode())
        first, second = versions.values()
        f = self.home/'skill-versions'/('label-style@' + first['skill']['digest'] + '.md')
        f.write_text(second['skill']['text'])
        with self.assertRaises(ValueError):
            agent_access._review(self.home, first['graph'])
        self.assertEqual(len(agent_access._review(self.home, second['graph'])), 2)
        self.assertEqual(len(self.see()['unavailable']), 2)

    def test_snapshot_write_rejects_unsafe_storage(self):
        row = self.keep(self.sample())
        dest = self.home/'skill-versions'
        outside = self.base/'other'
        outside.mkdir(mode=0o700)
        dest.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.save_skill(row)
        self.assertEqual(list(outside.iterdir()), [])

    def test_snapshot_drift_and_erasure(self):
        row = self.keep(self.sample())
        skill = row['skill']
        with self.assertRaises(ValueError):
            agent_catalog.keep_version(self.home, skill['id'], skill['digest'], 'Changed')
        self.save_skill(row)
        f, = (self.home/'skill-versions').iterdir()
        f.unlink()
        with self.assertRaises(ValueError):
            agent_access._review(self.home, row['graph'])
        self.assertFalse(self.sample()['skill']['ready'])
        self.assertTrue(self.save_skill(self.keep(self.sample()))['skill']['ready'])

    def test_exact_selected_versions_keep_distinct_pins_and_reopen(self):
        self.assertFalse((self.home / "store-previews").exists())
        entries = self.see()
        self.assertEqual(entries["unavailable"], [])
        self.assertEqual(len(entries["items"]), 6)
        self.assertFalse((self.home / "store-previews").exists())
        for row in entries["items"]:
            self.assertFalse(row["saved"])
            result = self.keep(row)
            self.assertEqual(result["receipt"],row["receipt"])
            self.assertEqual(result["pin"],graph.digest(result["graph"]))
            path = package_store._storage(self.studio,row)
            original = graph.loads(path.read_bytes())
            self.assertEqual(original["receipt"],result["receipt"])
            source = package_store.HERE / row["file"]
            self.assertEqual(source.read_bytes(),graph.encode(original["package"]))
            doc, native = clauck_release.read(source.read_bytes(), expected=row["digest"], validate=graph.validate)
            self.assertEqual(result["graph"],native)
            self.assertEqual(row["sha256"],clauck_release.sha(source.read_bytes()))
            self.assertEqual(len(list(clauck_release.uses(doc))),1 if row["identity"]["kind"] == "cog" else 2)
            if row["identity"]["name"] == "garden-labels":
                code, record = portable.run(native,{"first":" Mint ","second":" Lime "},ephemeral=True)
                self.assertEqual((code,record["outputs"],record["callLimit"]),
                                 (0,{"pair":{"seed":"Mint","harvest":"Lime"}},0))
        other = app.Studio(self.home,invoke=self.fail)
        reopened = self.see(other)
        self.assertEqual({r["digest"] for r in reopened["items"] if r["saved"]},
                         {r["digest"] for r in entries["items"]})
        self.assertEqual(len(set(r["receipt"]["pin"] for r in reopened["items"])),6)
        self.assertEqual(len(list(self.studio.library.glob("*.json"))),6)
        fresh = app.Studio(self.base / "different",invoke=self.fail)
        self.assertFalse(any(r["saved"] for r in self.see(fresh)["items"]))

    def test_no_access_without_review_and_current_profile(self):
        a,b = self.see()["items"][:2]
        with self.assertRaises(ValueError):
            self.studio.request("store-list", {})
        with self.assertRaises(ValueError):
            self.studio.request("store-keep", dict(digest=a["digest"], preview=a["preview"],
                                                  acceptLicense=True,confirmed=True))
        second = self.see(app.Studio(self.base / "another",invoke=self.fail))["items"][0]
        for opts in [dict(preview=second["preview"]), dict(preview=b["preview"]), dict(digest=b["digest"]),
                     dict(confirmed=False),dict(acceptLicense=False),dict(digest="0"*64),
                     dict(confirmed=1),dict(path="/other"),dict(grants=[])]:
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                self.keep(a, **opts)
        self.assertFalse((self.home / "store-previews").exists())
        self.assertFalse(list(self.studio.library.glob("*.json")))
        original = self.keep(a)
        with self.assertRaises(ValueError):
            self.keep(a)
        refreshed = self.see()["items"][0]
        self.assertTrue(refreshed["saved"])
        self.assertEqual(self.keep(refreshed),original)

    def test_saved_corruption_isolated_to_one_version(self):
        a,b = self.see()["items"][:2]
        self.keep(a)
        file = package_store._storage(self.studio,a)
        file.write_bytes(b"changed")
        current = self.see()
        self.assertEqual(current["unavailable"],[a["identity"]])
        self.assertEqual(len(current["items"]),5)
        self.assertEqual(self.keep(b)["receipt"],b["receipt"])
        with self.assertRaises(ValueError):
            self.keep(a)
        self.assertEqual(file.read_bytes(),b"changed")

    def test_source_integrity_and_lost_save(self):
        copies = self.base / "samples"
        shutil.copytree(package_store.HERE,copies)
        row = self.see()["items"][0]
        with patch.object(package_store,"HERE",copies):
            source = copies / row["file"]
            original = source.read_bytes()
            source.write_bytes(original + b" ")
            self.assertEqual(self.see()["unavailable"],[row["identity"]])
            with self.assertRaises(ValueError):
                self.keep(row)
            source.write_bytes(original)
            with patch.object(self.studio,"save_graph",side_effect=OSError("interrupted")):
                with self.assertRaises(ValueError):
                    self.keep(row)
            self.assertFalse(self.see()["items"][0]["saved"])
            self.assertEqual(self.keep(row)["receipt"],row["receipt"])
            (copies/"store.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                self.see()

    def test_no_linked_workspace_destination(self):
        outside = self.base / "outside"
        outside.mkdir()
        row = self.see()["items"][0]
        (self.home / "store-previews").symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.keep(row)
        self.assertEqual(list(outside.iterdir()),[])



def local_file(version='1.0.0', *, op='trim', single=False, source='https://offline.example.invalid',
               title='Pair labels', child='1.0.0', notice='Test only'):
    # Build a different, unpublished release. Neither identity appears in the store.
    c = clauck_release
    doc, _ = c.read((package_store.HERE / 'garden-labels-1.0.0.json').read_bytes())
    root = doc['members'][doc['root']]
    part = doc['members'][next(iter(root['locks'].values()))]
    for item, name, v, display in ((part, 'name', child, 'Trim my label'), (root, 'pair', version, title)):
        item['identity'].update(source=source, namespace='samples', name=name, version=v)
        item['graph'].update(name=display, version=v)
    root['license']['notice'] = notice
    part['graph']['nodes'][-1]['config']['op'] = op
    pin = c.pin(part)
    if single:
        return c.encode(dict(doc, root=pin, members={pin: part}))
    for n in root['graph']['nodes']:
        if n['kind'] == 'cycle':
            n['config']['pin'] = c.pin(part['graph'])
            root['locks'][n['id']] = pin
    key = c.pin(root)
    return c.encode(dict(doc, root=key, members={key: root, pin: part}))


class PrivateFile(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / 'profile'
        self.studio = app.Studio(self.home, invoke=self.fail)
        block = patch.object(registry, 'api', self.fail)
        block.start()
        self.addCleanup(block.stop)
        self.data = local_file()

    def body(self, raw):
        import base64
        return dict(content=base64.b64encode(raw).decode('ascii'), sha256=clauck_release.sha(raw))

    def review(self, raw=None):
        return self.studio.request('store-inspect', self.body(self.data if raw is None else raw), local_log=True)

    def save(self, item, raw=None, **changes):
        data = self.body(self.data if raw is None else raw)
        data.update(confirmed=True, acceptLicense=True, preview=item['preview'])
        data.update(changes)
        return self.studio.request('store-save-file', data, local_log=True)

    def test_library_private_package_identity_is_local_and_not_a_draft(self):
        sources = lambda: self.studio.request('library-origins', {}, local_log=True)
        reviewed = self.review()
        self.assertEqual(sources()['items'], [])
        saved = self.save(reviewed)
        item, = sources()['items']
        self.assertEqual(item['pin'], saved['pin'])
        self.assertEqual(item['source'], 'Private file')
        self.assertEqual(item['registry'], 'https://offline.example.invalid')
        self.assertEqual(item['name'], 'pair')
        path, = (self.home / 'private-releases').glob('*.json')
        # A renamed copy of another package cannot claim a matching receipt.
        other = self.home / 'outside'
        other.write_bytes(path.read_bytes())
        path.unlink()
        path.symlink_to(other)
        self.assertEqual(sources(), dict(items=[], unavailable=1))
        path.unlink()
        path.write_bytes(local_file(source='https://different.example.invalid'))
        path.chmod(0o600)
        self.assertEqual(sources(), dict(items=[], unavailable=1))

    def test_library_rejects_reserved_and_conflicting_file_identities(self):
        self.save(self.review())
        directory = self.home / 'private-releases'
        def plant(raw):
            path = directory / (clauck_release.sha(raw) + '.json')
            path.write_bytes(raw)
            path.chmod(0o600)
        reserved = package_store._index()[0]['identity']['source']
        plant(local_file(source=reserved))
        other = 'https://another.example.invalid'
        plant(local_file(source=other))
        result = package_store.library_origins(self.studio)
        self.assertEqual(result['unavailable'], 1)
        self.assertEqual({it['registry'] for it in result['items']}, {other, 'https://offline.example.invalid'})
        # A second version attempts to redefine a dependency shared with the first.
        plant(local_file('2.0.0', op='upper'))
        result = package_store.library_origins(self.studio)
        self.assertEqual(result['unavailable'], 3)
        self.assertEqual([it['registry'] for it in result['items']], [other])

    def test_ineligible_file_still_conflicts_with_a_saved_dependency(self):
        self.save(self.review())
        reader = clauck_release
        doc, _ = reader.read((package_store.HERE / 'garden-heading-1.0.0.json').read_bytes())
        root = doc['members'][doc['root']]
        root['identity'].update(source='https://offline.example.invalid', namespace='samples', name='name')
        pin = reader.pin(root)
        raw = reader.encode(dict(doc, root=pin, members={pin: root}))
        path = self.home / 'private-releases' / (reader.sha(raw) + '.json')
        path.write_bytes(raw)
        path.chmod(0o600)
        self.assertIn(package_store.UNSUPPORTED, self.review(raw)['reasons'])
        self.assertEqual(package_store.library_origins(self.studio), dict(items=[], unavailable=2))

    def test_private_file_sources_reject_symlinked_library(self):
        self.save(self.review())
        folder = self.studio.library
        moved = self.home / 'moved'
        folder.rename(moved)
        folder.symlink_to(moved, target_is_directory=True)
        self.assertEqual(package_store.library_origins(self.studio), dict(items=[], unavailable=1))

    def test_review_is_local_and_only_a_review(self):
        before = set(self.home.rglob('*'))
        info = self.review()
        self.assertEqual(before, set(self.home.rglob('*')))
        self.assertFalse(info['saved'] or info['reasons'])
        self.assertEqual(len(info['instances']), 2)
        self.assertEqual(info['receipt']['source'], 'Private file')
        self.assertEqual(info['receipt']['sha256'], clauck_release.sha(self.data))
        self.assertEqual(clauck_release.encode(info['document']), self.data)
        with self.assertRaises(ValueError):
            self.studio.request('store-inspect', self.body(self.data))
        with self.assertRaises(ValueError):
            self.studio.request('store-save-file', dict(self.body(self.data), preview=info['preview'],
                                                      confirmed=True, acceptLicense=True))
        for arg in (dict(provided=True), dict(confirmed=1), dict(acceptLicense=False), dict(preview='old'),
                    dict(sha256='0'*64), dict(path='~/file'), dict(content="not a download")):
            with self.assertRaises(ValueError):
                self.save(info, **arg)
        with self.assertRaises(ValueError):
            self.save(info, local_file(notice='Different terms'))
        self.assertFalse((self.home / 'private-releases').exists())
        self.assertFalse(self.studio.saved_graphs([]))

    def test_keep_exact_and_reopen_offline(self):
        item = self.review()
        result = self.save(item)
        self.assertEqual(result['receipt'], item['receipt'])
        self.assertEqual(result['pin'], graph.digest(result['graph']))
        self.assertEqual(result['pin'], item['receipt']['pin'])
        self.studio = app.Studio(self.home, invoke=self.fail)
        self.assertTrue(self.review()['saved'])
        with self.assertRaises(ValueError):
            self.save(item)
        files = list((self.home / 'private-releases').glob('*.json'))
        self.assertEqual([f.read_bytes() for f in files], [self.data])
        self.assertTrue(all(not f.stat().st_mode & 0o077 for f in files))
        (g,) = self.studio.saved_graphs([])
        self.assertEqual(result['graph'], g)
        rc, record = portable.run(g, {'first':' Iris ','second':' Oak '}, ephemeral=True)
        self.assertEqual((rc, record['outputs'], record['callLimit']), (0, {'pair':{'seed':'Iris','harvest':'Oak'}}, 0))
        raw = local_file(single=True)
        self.save(self.review(raw), raw)
        self.assertEqual(len(self.studio.saved_graphs([])), 2)
        self.assertEqual(len(self.studio.request('store-list', {}, local_log=True)['items']), 6)

    def test_changed_family_and_dependency(self):
        one = self.review()
        two = local_file('2.0.0', child='2.0.0', op='upper')
        other = self.review(two)
        self.save(one)
        with self.assertRaises(ValueError):
            self.save(other, two)
        item = self.review(two)
        self.assertEqual(item['prior'][0]['digest'], one['digest'])
        self.save(item, two)
        self.assertTrue(self.review()['saved'] and self.review(two)['saved'])
        for raw in (local_file(notice='Replacement'), local_file('3.0.0', op='upper'),
                    local_file('4.0.0', child='2.0.0', op='lower')):
            blocked = self.review(raw)
            self.assertTrue(blocked['reasons'])
            with self.assertRaises(ValueError):
                self.save(blocked, raw)
        self.assertEqual(len(self.studio.saved_graphs([])), 2)

    def test_review_preserves_unknown_and_unsafe_files(self):
        doc, native = clauck_release.read(self.data)
        del doc['members'][next(iter(doc['members'][doc['root']]['locks'].values()))]
        for raw in (clauck_release.encode(doc), graph.encode(native), b'{"format":"clauck-release-2"}',
                    self.data + b'\n', self.data.replace(b'trim', b'xxxx'), b'[' * 10000, b'\xff',
                    b'{' + b'"root":1,' + self.data[1:], b'0' * (clauck_release.LIMIT + 1)):
            with self.assertRaises(ValueError):
                self.review(raw)
        for raw in (local_file(source='https://garden.example.invalid'), local_file(title='Title\u202etxt'),
                    (package_store.HERE / 'garden-heading-1.0.0.json').read_bytes()):
            blocked = self.review(raw)
            self.assertTrue(blocked['reasons'])
            with self.assertRaises(ValueError):
                self.save(blocked, raw)
        self.assertEqual(self.studio.saved_graphs([]), [])

    def test_profile_title_collision_and_rechecks(self):
        first = self.review()
        self.studio = app.Studio(self.home.parent / 'second', invoke=self.fail)
        with self.assertRaises(ValueError):
            self.save(first)
        own = self.review()
        _, prior = clauck_release.read(local_file(title='PAIR LABELS', op='lower'))
        keep = self.studio.save_graph(prior)
        self.assertTrue(self.review()['reasons'])
        with self.assertRaises(ValueError):
            self.save(own)
        self.assertEqual([graph.digest(g) for g in self.studio.saved_graphs([])], [keep])

    def test_recover_after_a_write_failure(self):
        item = self.review()
        with patch.object(self.studio, 'save_graph', side_effect=OSError('No space')), self.assertRaises(ValueError):
            self.save(item)
        self.assertFalse(self.studio.saved_graphs([]))
        review = self.review()
        self.assertFalse(review['saved'])
        self.assertNotEqual(review['preview'], item['preview'])
        self.save(review)
        self.assertTrue(self.review()['saved'])
        (path,) = (self.home / 'private-releases').glob('*.json')
        path.write_bytes(b'changed')
        with self.assertRaises(ValueError):
            self.review()
        self.assertEqual(path.read_bytes(), b'changed')

    def test_compare_actual_terms_and_dependency_changes_without_a_write(self):
        raw = local_file('2.0.0', child='2.0.0', op='lower', notice='Changed')
        self.save(self.review())
        info = self.review(raw)
        self.assertEqual(info['prior'][0]['changes'],
                         ['Dependency pins', 'Graph or steps', 'Sources or licenses'])
        self.assertFalse(info['saved'] or info['reasons'])
        self.assertEqual(len(self.studio.saved_graphs([])), 1)
        self.assertEqual(self.review(local_file('1.1.0'))['prior'][0]['changes'], [])

    def test_no_authority_from_a_private_agent(self):
        reader = clauck_release
        doc, _ = reader.read((package_store.HERE / 'garden-heading-1.0.0.json').read_bytes())
        root = doc['members'][doc['root']]
        root['identity']['source'] = 'https://offline.example.invalid'
        ref = reader.pin(root)
        data = reader.encode(dict(doc, root=ref, members={ref:root}))
        info = self.review(data)
        self.assertEqual(info['reasons'], [package_store.UNSUPPORTED])
        with self.assertRaises(ValueError):
            self.save(info, data)
        self.assertFalse((self.home / 'skill-versions').exists())
        self.assertFalse(self.studio.saved_graphs([]))

    def test_do_not_read_links(self):
        dest = self.home / 'private-releases'
        outside = self.home.parent / 'outside'
        outside.mkdir()
        dest.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.review()
        self.assertEqual(list(outside.iterdir()), [])

if __name__ == "__main__":
    unittest.main()
