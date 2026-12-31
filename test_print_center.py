"""Regression tests. Use only temporary storage and fictional print data."""
import tempfile
import unittest
from pathlib import Path
import ha_print_center as pc


class PrintCenterTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original = pc.ROOT, pc.DB, pc.IMAGES
        pc.ROOT = Path(self.temp.name)
        pc.DB = pc.ROOT / 'test.sqlite3'
        pc.IMAGES = pc.ROOT / 'images'
        self.conn = pc.connect()

    def tearDown(self):
        self.conn.close()
        pc.ROOT, pc.DB, pc.IMAGES = self.original
        self.temp.cleanup()

    def start(self, **kwargs):
        data = dict(model='Demo print', start=pc.now(), energy=10, tariff=.30,
                    grams=100, price_kg=20, extras=0, partial=False)
        data.update(kwargs)
        return pc.start(self.conn, data)

    def finish(self, **kwargs):
        data = dict(model='Demo print', status='finish', hours=2, grams=100, energy=10.5)
        data.update(kwargs)
        return pc.finish(self.conn, data)

    def test_cost_and_quote(self):
        self.assertEqual(self.start()['result'], 'new')
        self.assertEqual(self.finish()['result'], 'finished')
        summary = pc.summary(self.conn)
        self.assertEqual(summary['count'], 1)
        self.assertEqual(summary['last']['material'], 2)
        self.assertEqual(summary['last']['electricity'], .15)
        self.assertEqual(summary['last']['cost'], 2.65)
        self.assertEqual(summary['last']['quote'], 6)
        self.assertEqual(summary['projects'][0]['grouped_quote']['quote'], 6)

    def test_missing_energy_and_repeated_events(self):
        self.start()
        self.assertEqual(self.start()['result'], 'existing')
        self.finish(energy='unknown')
        self.assertIsNone(pc.summary(self.conn)['last']['quote'])
        self.assertEqual(self.finish()['result'], 'no_start')
        self.assertEqual(pc.summary(self.conn)['count'], 1)

    def test_reset_meter_and_failed_print(self):
        self.start()
        self.finish(energy=1, status='failed')
        last = pc.summary(self.conn)['last']
        self.assertEqual(last['status'], 'fehler')
        self.assertIsNone(last['energy'])
        self.assertIsNone(last['quote'])

    def test_multi_plate_project(self):
        self.start(project='Example project', plate='Plate A')
        self.finish()
        self.start(model='Demo part B', project='Example project', plate='Plate B')
        self.finish(model='Demo part B')
        group = pc.summary(self.conn)['projects'][0]
        self.assertEqual(group['plate_count'], 2)
        self.assertEqual(group['grouped_quote']['cost'], 5.3)
        self.assertEqual(group['grouped_quote']['prep'], 2)
        self.assertEqual(group['grouped_quote']['quote'], 10)

    def test_inventory_and_auto_ams(self):
        pc.spool_set(self.conn, dict(id=1,name='Example blue',color='3366FF',
                      material='PLA',grams=800,price_kg=22,slot=1))
        pc.spool_set(self.conn, dict(id=2,name='Example white',color='FFFFFF',
                      material='PLA',grams=900,price_kg=25,slot=1))
        inventory = pc.spools(self.conn)
        self.assertEqual([x['slot'] for x in inventory], [0,1])
        self.start(material_mode=pc.AUTO_MODE)
        pc.detect_ams(self.conn, dict(model='Demo print',slots=[
            dict(slot=1,spool_id=2,price_kg=25,type='PLA',color='FFFFFF')]))
        self.finish()
        self.assertEqual(pc.summary(self.conn)['last']['material'], 2.5)
        self.assertEqual(pc.spools(self.conn)[1]['grams'], 900)

    def test_multi_color_requires_mixed_price(self):
        self.start(material_mode=pc.AUTO_MODE)
        pc.detect_ams(self.conn, dict(model='Demo print',slots=[
            dict(slot=1,spool_id=1,price_kg=20),dict(slot=2,spool_id=2,price_kg=25)]))
        self.finish()
        self.assertIsNone(pc.summary(self.conn)['last']['quote'])


if __name__ == '__main__':
    unittest.main()
