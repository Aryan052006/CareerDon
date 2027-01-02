import unittest
from .engineering43 import validate,load_catalogue,paths

class CatalogueTests(unittest.TestCase):
    def setUp(self):
        self.data=load_catalogue()
    def test_alias(self):
        lookup=validate(self.data)
        self.assertEqual(lookup['ai'],'Artificial intelligence')
        self.assertNotIn('air',lookup)
        self.assertEqual(lookup['arduino'],'Arduino')
    def test_cross_branch(self):
        self.assertEqual(set(paths(self.data,'ENTC')),set(paths(self.data,'IT')))
    def test_cycle(self):
        self.data['skills']['C']['requires']=['Embedded C']
        self.assertRaises(ValueError,validate,self.data)
    def test_missing(self):
        self.data['skills'].pop('Python')
        self.assertRaises(ValueError,validate,self.data)
    def test_collision(self):
        self.data['skills']['C']['aliases']=['AI']
        self.assertRaises(ValueError,validate,self.data)
