from unittest import TestCase
from .academic44a import catalogue
from .careers44b import browse,validate

class DomainTests(TestCase):
    def test_access(self):
        def roles(ds):
            return {r for d in ds for r in d['roles']}
        all_roles=roles(browse('Other')[1])
        self.assertIn('ML Engineer',all_roles)
        for key in catalogue()[0]:
            for level in ('UG','PG'):
                p,ds=browse(key,level)
                self.assertEqual(roles(ds),all_roles)
                self.assertEqual(set(p['suggested']),{t for d in ds for t in d['shared']})
    def test_civil(self):
        self.assertIn('Structural Engineer',browse('Civil','PG')[1][0]['roles'])
    def test_unknown(self):
        self.assertFalse(any(d['shared'] for d in browse('Ocean technology')[1]))
    def test_bad_topic(self):
        self.assertRaises(ValueError,validate,[dict(id='a',domain='A',topics='bad',roles='Role')],set(),set())
    def test_legacy(self):
        self.assertRaises(ValueError,validate,[],set(),{'ML Engineer'})
