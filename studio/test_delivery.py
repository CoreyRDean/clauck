"""Private file delivery under simulated interruptions. No recipient network."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import delivery
import packet


class DeliveryTests(TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = delivery.Delivery(Path(self.tmp.name) / 'exports')
        self.id, self.rid = 'a'*32, 'b'*32
        self.copies = ['desk','archive','third']
        self.raw = packet.bundle({'note': 'a private fixture'})[1]
        self.d.intent(self.id, self.rid, self.raw, self.copies)

    def send(self, name, ok=True):
        return self.d.deliver(self.id, name, self.rid, self.raw, ok)

    def test_partial_interruption(self):
        for name in self.copies[:2]:
            self.send(name)
        def lost(path, raw):
            delivery.Delivery._write(path, raw)
            raise SystemExit()
        with patch.object(self.d, '_write', side_effect=lost), self.assertRaises(SystemExit):
            self.send('third')
        d = delivery.Delivery(self.d.root)
        receipt = d.inspect(self.id)
        self.assertEqual(receipt['copies'],dict(desk='verified',archive='verified',third='attempted'))
        with self.assertRaisesRegex(ValueError,'Reconcile'):
            self.send('third')
        result = d.reconcile(self.id,'third')
        self.assertEqual(set(result['copies'].values()),{'verified'})
        self.assertEqual(3,len([e for e in result['events'] if e['status']=='attempted']))
        self.assertEqual(result,self.send('third'))

    def test_duplicate_and_lost_readback(self):
        with ThreadPoolExecutor(4) as pool:
            receipts = list(pool.map(self.send, ['desk']*5))
        self.assertTrue(all(r == receipts[0] for r in receipts))
        self.assertEqual(1,len([e for e in receipts[0]['events'] if e['status']=='attempted']))
        folder, _ = self.d.paths(self.id)
        (folder/'desk.zip').write_bytes(b'wrong')
        self.assertEqual(self.d.reconcile(self.id,'desk')['copies']['desk'],'uncertain')
        with self.assertRaises(ValueError):
            self.send('desk')
        self.assertEqual((folder/'desk.zip').read_bytes(),b'wrong')

    def test_no_blind_retry(self):
        with patch.object(self.d,'_write',side_effect=SystemExit), self.assertRaises(SystemExit):
            self.send('desk')
        self.assertEqual(self.d.reconcile(self.id,'desk')['copies']['desk'],'uncertain')
        with self.assertRaises(ValueError):
            self.send('desk')
        folder, ledger = self.d.paths(self.id)
        self.assertFalse((folder/'desk.zip').exists())
        ledger.unlink()
        with self.assertRaisesRegex(ValueError,'Missing'):
            self.d.intent(self.id,self.rid,self.raw,self.copies)

    def test_revocation_and_scope(self):
        for ok in (False,1,None):
            with self.assertRaises(ValueError):
                self.send('desk',ok)
        self.d.cancel(self.id,'desk')
        with self.assertRaises(ValueError):
            self.send('desk')
        with self.assertRaises(ValueError):
            self.d.deliver(self.id,'archive',self.rid,b'changed',True)
        with self.assertRaises(ValueError):
            self.d.intent(self.id,self.rid,self.raw,['other'])
        with self.assertRaises(ValueError):
            self.d.intent(self.id,self.rid,self.raw,['../unsafe'])
        self.assertEqual(self.send('third')['copies']['desk'],'cancelled')
        self.assertEqual(self.d.intent('c'*32,self.rid,self.raw,['desk'])['copies'],{'desk':'intended'})
