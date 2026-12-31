import importlib.util
import unittest

from ragforge import Chunk


@unittest.skipUnless(importlib.util.find_spec('sklearn'), 'optional scikit-learn')
class LatentTests(unittest.TestCase):
    def test_diversity(self):
        from ragforge.latent import LatentIndex
        idx = LatentIndex([Chunk(str(i), 'fixture', i, i, t) for i, t in enumerate(
            ['parcel tracking', 'parcel tracking', 'parcel delay refund'], 1)])
        self.assertEqual(idx.search('absent'), [])
        raw = idx.search('parcel tracking', k=2, diversity=0)
        self.assertEqual({h['id'] for h in raw}, {'1', '2'})
        hits = idx.search('parcel tracking', k=2, diversity=.8)
        self.assertEqual(hits[1]['id'], '3')
        self.assertEqual(hits[0]['mode'], 'latent')
        self.assertEqual(hits[0]['score'], raw[0]['score'])
        with self.assertRaises(ValueError):
            idx.search('parcel', diversity=-1)
