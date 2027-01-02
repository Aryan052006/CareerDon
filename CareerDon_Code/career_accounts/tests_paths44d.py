import unittest
from .paths44d import load,plan,related,validate
from .academic44a import catalogue
from .careers44b import browse

class PathTests(unittest.TestCase):
    def setUp(self):
        self.d=load()
    def invalid(self):
        self.assertRaises(ValueError,validate,self.d,set(self.d['roles']),set(self.d['aliases'].values()))
    def test_access(self):
        for b in catalogue()[0]:
            for level in ('UG','PG'):
                self.assertEqual({r for d in browse(b,level)[1] for r in d['roles']},set(self.d['roles']))
    def test_order(self):
        for role in self.d['roles']:
            names=[s for s,k,l in plan(self.d,role)]
            self.assertEqual(len(names),len(set(names)))
            for s in names:
                for p in self.d['prerequisites'].get(s,[]):
                    self.assertLess(names.index(p),names.index(s))
    def test_cycle(self):
        self.d['prerequisites']['C']=['Embedded C']
        self.invalid()
    def test_unknown(self):
        self.d['roles']['ML Engineer']['core']['xyz']=2
        self.invalid()
    def test_overlap(self):
        self.d['roles']['ML Engineer']['optional']['Python']=1
        self.invalid()
    def test_level(self):
        self.d['roles']['ML Engineer']['core']['Python']=5
        self.invalid()
    def test_cross(self):
        self.assertTrue({'Data Scientist','Robotics Engineer','Bioinformatics Analyst'}<=related(self.d,'Python').keys())
        self.assertEqual(related(self.d,'ML')['ML Engineer'],'core')
