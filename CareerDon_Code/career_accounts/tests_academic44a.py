from unittest import TestCase
from .academic44a import catalogue, explore, parse

class AcademicTests(TestCase):
    def test_aliases(self):
        for label,key in [('E&TC','entc'),('AI & DS','aids'),('Mechanical Engineering','mechanical'),('IT','it'),('Civil','civil')]:
            self.assertEqual(explore(label,'UG')['branch_id'],key)
    def test_all(self):
        branches,_=catalogue()
        baseline=set(explore('Other','UG')['topics'])
        self.assertIn('Machine Learning',baseline)
        for key,b in branches.items():
            for level in ('UG','PG'):
                result=explore(b['name'],level)
                self.assertEqual(result['branch_id'],key)
                self.assertEqual(set(result['topics']),baseline)
                self.assertEqual(result['suggested'],b[level])
    def test_unknown(self):
        result=explore('Ocean Technology','PG')
        self.assertEqual(result['entered'],'Ocean Technology')
        self.assertEqual(result['branch_id'],'other')
    def test_levels(self):
        self.assertIn('Structural Engineering',explore('Civil','PG')['suggested'])
        self.assertRaises(ValueError,explore,'Civil','invalid')
    def test_collision(self):
        row=dict(id='other',name='Other',aliases='IT',UG='',PG='')
        self.assertRaises(ValueError,parse,[row,dict(row,id='it',name='Technology',UG='Web',PG='Cloud')])
    def test_stage43(self):
        from .engineering43 import load_catalogue,paths
        data=load_catalogue()
        for branch in data['branches']:
            self.assertNotEqual(explore(branch,'UG')['branch_id'],'other')
        for key in catalogue()[0]:
            self.assertEqual(set(paths(data,key)),set(data['roles']))
