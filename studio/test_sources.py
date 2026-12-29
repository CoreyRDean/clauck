import copy
import tempfile
import unittest
from pathlib import Path

import app
import graph
import inspection
import intake
from examples import node, cycle, library


def file(name='Orchard.txt',text='\ufeffHeader\r\nSecond paragraph\r\nEnd\n'):
    return dict(name=name,text=text,sha256=intake.sha(text.encode()))


def example(pin=''):
    body = cycle('Review text',[
        node('start','Collection','input',0,out='object'),
        node('read','Check originals','check',1,out='object',op='sources',arg=pin),
        node('hold','Read together','human',2,out='object',prompt='Review the submitted text.')
    ],[('start','read'),('read','hold')])
    return cycle('Text binder',[
        node('input','Input','input',0,out='object'),
        node('other','Unrelated','input',0,380),
        node('cycle','Read','cycle',1,out='object',pin=graph.digest(body)),
    ],[('input','cycle')],[body])


class Sources(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.studio=app.Studio(Path(folder.name), lambda *a,**k:self.fail('No inference expected'))
        self.addCleanup(self.studio.stop)

    def test_capture(self):
        parts=[file(),file('Berries.md','First line\n\nNext')]
        receipt=self.studio.request('capture',dict(files=parts, request='Make an index'))
        value=receipt['value']
        self.assertEqual(receipt['bytes'],len(graph.encode(value)))
        self.assertEqual(receipt['digest'],graph.digest(value))
        self.assertEqual(value['units'],list(reversed(parts)))
        self.assertIn('selected files',value['scope'])
        self.assertTrue(value['control']['rejected'])
        self.assertFalse(list(self.studio.runs.iterdir()))
        g=example()
        self.assertEqual(inspection.summary(g)['collections'],{'input':''})
        self.assertEqual(inspection.summary(example('a'*64))['collections'],{'input':'a'*64})
        self.assertEqual(inspection.summary(library()[0])['collections'],{})
        service=self.studio.engine
        rid=service.create(g,dict(input=value,other='unrelated'),[])
        r=service.advance(rid)
        self.assertEqual('waiting',r['status'])
        token=r['states']['cycle/hold']['token']
        view=inspection.decision(r,'cycle/hold',token)
        self.assertEqual(len(view['originals']),1)
        self.assertTrue(view['originals'][0]['collection'])
        self.assertEqual(view['originals'][0]['value']['units'][1],parts[0])
        self.assertNotIn('unrelated',graph.encode(view).decode())
        edited=copy.deepcopy(value)
        edited['units'][0]['text']+='!'
        bad=service.advance(service.create(g,dict(input=edited,other=''),[]))
        self.assertEqual('failed',bad['states']['cycle/read']['status'])
        self.assertEqual(0,bad['states']['cycle/hold']['attempts'])

    def test_invalid_selection(self):
        for bad in [[],[file(),file()], [file(),file('orchard.txt')], [file('../wrong.md')],
                    [file('dir/path.md')],[file('zero.txt','')],[file('bad.txt','x\0z')],
                    [file('test.json')],[dict(file(),sha256='a'*64)],[file('test\nx.md')],
                    [dict(file(),extra='unexpected')],[file('test.md','A'*2_000_000)]]:
            with self.assertRaises(ValueError):
                self.studio.request('capture',dict(request='Example',files=bad))
        with self.assertRaises(ValueError):
            self.studio.request('capture',dict(request=' ',files=[file()]))
        self.assertFalse(list(self.studio.runs.iterdir()))

    def test_inventory_and_selected_names_share_limits(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'a\\b.txt').write_text('sample')
            with self.assertRaises(ValueError):
                intake.scan(root)
        huge=file(text='x'*2000001)
        manifest=json.dumps({huge['name']:dict(bytes=2000001,mode='0600',sha256=huge['sha256'])})
        with self.assertRaises(ValueError):
            intake.check_sources(dict(ownerRequest='test',inventoryText=manifest,
                                      inventorySHA=intake.sha(manifest.encode()),units=[huge]))

    def test_portable_name_identity(self):
        import json
        from unittest.mock import patch
        def assemble(names):
            units=sorted([file(n) for n in names],key=lambda u:u['name'])
            manifest=json.dumps({u['name']:dict(mode='0600',bytes=len(u['text'].encode()),
                                                sha256=u['sha256']) for u in units})
            return dict(ownerRequest='test',inventoryText=manifest,
                        inventorySHA=intake.sha(manifest.encode()),units=units)
        good=assemble(['p'*251+'.txt'])
        intake.check_sources(good)
        intake.selected(good['units'],'test')
        multibyte=assemble(['é'*125+'a.txt'])
        intake.check_sources(multibyte)
        intake.selected(multibyte['units'],'test')
        for names in (['é'*126+'.txt'],['A.txt','a.txt'],['Café.md','Cafe\u0301.md'],['p'*252+'.txt'],['d/wrong.md']):
            case=assemble(names)
            with self.subTest(names=names):
                with self.assertRaises(ValueError):
                    intake.check_sources(case)
                with self.assertRaises(ValueError):
                    intake.selected(case['units'],'test')
                with tempfile.TemporaryDirectory() as tmp, patch('os.listdir',return_value=names):
                    with self.assertRaisesRegex(ValueError,'filename|Unexpected entry'):
                        intake.scan(tmp)

    def test_prepare_accounts_for_control_bytes(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)/'notes'
            folder.mkdir()
            (folder/'entry.md').write_text('One line plus another.\nEnd')
            inv=Path(tmp)/'index'
            inv.write_text(json.dumps(intake.scan(folder)[0]))
            pin=intake.sha(inv.read_bytes())
            value=intake.prepare(folder,inv,pin,'X')
            length=2_000_000-len(graph.encode(value))+1
            exact=intake.prepare(folder,inv,pin,'X'*length)
            self.assertEqual(len(graph.encode(exact)),2_000_000)
            with self.assertRaisesRegex(ValueError,'2 MB'):
                intake.prepare(folder,inv,pin,'X'*(length+1))
