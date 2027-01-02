import unittest
from .coverage42 import audit,page

class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.r=audit([dict(source='ESCO',label='Air trainers',links=[]),
            dict(source='ESCO',label='Apply ML',aliases=['Machine Learning'],links=[['1','Scientist','essential']]),
            dict(source='ONET',label='Microsoft Power BI',links=[]),
            dict(source='ESCO',label='C++',links=[])],['Programming'],['Python'])
    def test_air(self):
        self.assertEqual(self.r['Artificial intelligence']['status'],'No label match')
    def test_alias(self):
        self.assertEqual(self.r['Machine learning']['roles'],1)
        self.assertEqual(len(self.r['Machine learning']['evidence']),1)
    def test_skill(self):
        self.assertEqual(self.r['Python']['selectable'],[['study','Python']])
        self.assertEqual(self.r['Programming']['selectable'],[['focus','Programming']])
    def test_tools(self):
        self.assertEqual(self.r['Power BI']['status'],'Label only')
        self.assertFalse(self.r['C#']['evidence'])
        self.assertTrue(self.r['C++']['evidence'])
    def test_escape(self):
        self.assertNotIn('<script>',page(self.r,'<script>'))
