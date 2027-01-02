from unittest import TestCase
from types import SimpleNamespace
from . import skill_comparison as c
from .tests_personal_planning_logic import skill_fixture

class ComparisonTests(TestCase):
    def setUp(self):
        self.skills,self.roles=c.build([SimpleNamespace(code="a",title="First"),SimpleNamespace(code="b",title="Second")],
             {"a":skill_fixture(),"b":skill_fixture()[:1]})
        self.keys=list(self.skills)
    def test_order(self):
        r=c.compare(self.roles,{self.keys[0]:"experience",self.keys[1]:"learning_goal"})
        self.assertEqual([x["title"] for x in r],["Second","First"])
        self.assertEqual((r[1]["current"],r[1]["potential"],r[1]["unknown"]),(1,2,1))
    def test_uncertain(self):
        self.assertTrue(all(r["unknown"]==r["total"] for r in c.compare(self.roles,{})))
    def test_tamper(self):
        with self.assertRaises(ValueError):c.validate(dict.fromkeys(self.skills,"experience"),self.skills,self.roles)
    def test_tracks(self):
        rows=c.tracks({"SQL":"experience","Model evaluation":"learning_goal"})
        self.assertEqual([(r["current"],r["potential"]) for r in rows],[(1,2),(0,1)])
        self.assertEqual(c.compare(self.roles,{"SQL":"experience"}),c.compare(self.roles,{}))
    def test_path(self):
        self.assertEqual(c.summary(next(iter(self.roles.values()))[2],{self.keys[0]:"learning_goal"})["goals"],1)
