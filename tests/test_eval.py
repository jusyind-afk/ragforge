import importlib.util
import unittest


@unittest.skipUnless(importlib.util.find_spec('ragcheck'), 'optional ragcheck-local')
class EvaluationTests(unittest.TestCase):
    def test_methods_and_cutoffs(self):
        from build_eval import sample
        data = sample()
        runs = data['runs']
        self.assertEqual(list(runs), ['BM25', 'Cosine', 'RRF'])
        qid = 'q-track-mixed'
        self.assertEqual(runs['BM25']['rankings'][qid][0], 'shipping.txt#1')
        self.assertEqual(runs['Cosine']['rankings'][qid][:2], ['invoice.md#1', 'shipping.txt#1'])
        first, second, *_ = runs['RRF']['reports']
        self.assertEqual(first['queries'][qid]['recall'], 0)
        self.assertEqual(first['queries']['q-mixed']['recall'], .5)
        self.assertEqual(second['queries'][qid]['rr'], .5)
        self.assertAlmostEqual(second['queries'][qid]['ndcg'], .6309297536)
        self.assertGreater(second['summary']['recall'], first['summary']['recall'])
        for run in runs.values():
            self.assertEqual(run['rankings'].keys(), data['queries'].keys())
            self.assertEqual(run['rankings']['q-synonym'], [])
            self.assertEqual([r['k'] for r in run['reports']], [1, 2, 3, 4])
            for report in run['reports']:
                self.assertEqual(report['queries']['q-synonym']['rr'], 0)

    def test_invalid_label(self):
        from build_eval import evaluate
        from ragcheck.data import Query
        with self.assertRaisesRegex(ValueError, 'unknown chunk'):
            evaluate([], {'q': Query('abc', ('unknown',))})

    @unittest.skipUnless(importlib.util.find_spec('sklearn'), 'optional scikit-learn')
    def test_latent_run(self):
        from build_eval import sample
        data = sample(latent=True)
        run = data['runs']['SVD + MMR']
        self.assertEqual(run['rankings']['q-typo'], [])
        self.assertEqual(run['rankings']['q-reset'][0], 'reset.md#1')
        self.assertEqual(run['reports'][0]['queries'].keys(), data['queries'].keys())
