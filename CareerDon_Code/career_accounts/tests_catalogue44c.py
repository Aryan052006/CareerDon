from unittest import TestCase
from .catalogue44c import build,catalogue,search

class SkillsTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dom,cls.groups,cls.index=catalogue()
    def test_aliases(self):
        for q,name in [('AI','Artificial intelligence'),('AI/ML','Machine learning'),('CAD','Computer aided design'),('embedded c','Embedded C'),('PLC','Programmable logic controllers')]:
            self.assertEqual(search(self.index,q),[name])
    def test_languages(self):
        for term in ('C','C++','C#','Java','JavaScript'):
            self.assertEqual(search(self.index,term),[term])
    def test_false_hits(self):
        self.assertEqual(search(self.index,'air'),['Air quality monitoring'])
        for term in ('tai chi','   ','+++'):
            self.assertEqual(search(self.index,term),[])
    def test_domains(self):
        self.assertEqual(len({r for d in self.dom.values() for r in d['roles']}),83)
        for key in self.dom:
            self.assertGreaterEqual(len(self.groups[key]),6)
    def test_alias_collision(self):
        self.assertRaises(ValueError,build,['shared:one|A;two|a'],{}, {})
    def test_missing_domain(self):
        self.assertRaises(ValueError,build,['shared:writing'],{'ai'}, {})
    def test_reuse(self):
        for key in ('ai','bio','data','robots'):
            self.assertIn('Python',self.groups[key])
