from decimal import Decimal
from fractions import Fraction
from unittest import TestCase
from .services.onet_candidate_types import CandidateProfile
from .services.interest_matcher import (
    pearson, pearson_key, fit_category, recommend_from_pairs, candidate_fingerprint, browse_profiles,
)
from .services.riasec_definition import demo_pairs

X=(8,18,10,6,7,16)
MATCH=tuple(Decimal(v)/4+1 for v in X)
OPPOSITE=tuple(7-Decimal(v)/4 for v in X)


def prof(code="15-2051.00", y=MATCH, status="rankable", title="Synthetic role",zone=4):
    return CandidateProfile(code,title,y,status,zone)


class InterestMatcherTests(TestCase):
    def test_identical_positive_affine_and_opposite(self):
        self.assertEqual(pearson(X,MATCH),1)
        self.assertEqual(pearson(X,OPPOSITE),-1)
        self.assertEqual(pearson_key(X,MATCH),Fraction(1))

    def test_zero_variance_undefined(self):
        self.assertIsNone(pearson(X,(3,)*6))
        self.assertIsNone(pearson((0,)*6,MATCH))

    def test_observed_data_scientist_example(self):
        y=tuple(map(Decimal,("2.17","6.98","2.61","1.66","1.71","5.39")))
        r=pearson(X,y)
        self.assertAlmostEqual(r,0.9880527893404374,places=13)
        self.assertEqual(fit_category(pearson_key(X,y)),"Best")

    def test_exact_threshold_boundaries(self):
        for value,label,lower in (("0.729","Best","Good"),("0.608","Good","Okay"),("0.426","Okay",None)):
            r=Fraction(value)
            self.assertEqual(fit_category(r*r),label)
            self.assertEqual(fit_category((r-Fraction(1,10**12))**2),lower)
        self.assertIsNone(fit_category(Fraction(-1)))
        self.assertIsNone(fit_category(None))

    def test_rank_and_tie_by_code_not_input_order(self):
        a=prof("15-2051.00")
        b=prof("15-1252.00",tuple(Decimal(v)/5+2 for v in X))
        result=recommend_from_pairs(demo_pairs(),[a,b])
        self.assertEqual([r["onet_code"] for r in result["recommendations"]],["15-1252.00","15-2051.00"])
        self.assertEqual([r["exact_tie_count"] for r in result["recommendations"]],[2,2])
        self.assertEqual(result,recommend_from_pairs(demo_pairs(),[b,a]))

    def test_sort_uses_unrounded_values(self):
        perturbed=list(MATCH);perturbed[0]+=Decimal("0.0001")
        best=prof("15-2051.00")
        slightly_lower=prof("15-1252.00",tuple(perturbed))
        r=recommend_from_pairs(demo_pairs(),[slightly_lower,best])
        self.assertEqual([x["onet_code"] for x in r["recommendations"]],["15-2051.00","15-1252.00"])
        self.assertEqual([x["display_r"] for x in r["recommendations"]],["1.0000","1.0000"])
        self.assertNotEqual(r["recommendations"][0]["signed_r_squared_exact"],r["recommendations"][1]["signed_r_squared_exact"])

    def test_missing_flat_invalid_and_incomplete_not_ranked(self):
        p=[prof(),prof("11-1011.00",None,"missing"),prof("11-1011.01",(Decimal(3),)*6,"flat"),
           prof("11-1011.02",None,"incomplete"),prof("11-1011.03",(Decimal("NaN"),)*6)]
        r=recommend_from_pairs(demo_pairs(),p)
        self.assertEqual(r["profile_status_counts"],dict(rankable=1,missing=1,flat=1,incomplete=1,invalid=1))
        self.assertEqual(r["evaluated_profiles"],1)
        self.assertEqual(r["match_count"],1)
        self.assertEqual(len(r["data_quality_issues"]),3)

    def test_incomplete_never_ranks(self):
        r=recommend_from_pairs(demo_pairs("incomplete"),[prof()])
        self.assertEqual(r["status"],"needs_completion")
        self.assertEqual(r["evaluated_profiles"],0)
        self.assertIsNone(r["match_count"])
        self.assertTrue(r["browse_available"])

    def test_flat_never_ranks(self):
        r=recommend_from_pairs(demo_pairs("flat"),[prof()])
        self.assertEqual(r["status"],"needs_interest_review")
        self.assertEqual(r["recommendations"],[])
        self.assertEqual(r["interest_profile"]["tie_groups"],[{"score":10,"dimensions":list("RIASEC")}])

    def test_no_qualifying_matches(self):
        r=recommend_from_pairs(demo_pairs(),[prof(y=OPPOSITE)])
        self.assertEqual(r["status"],"no_qualifying_matches")
        self.assertEqual(r["match_count"],0)
        self.assertEqual(r["excluded_below_threshold"],1)
        self.assertEqual(r["recommendations"],[])

    def test_duplicate_occupations_rejected(self):
        with self.assertRaisesRegex(ValueError,"Duplicate"):
            recommend_from_pairs(demo_pairs(),[prof(),prof()])

    def test_bad_or_malformed_response(self):
        for pairs in ([(1,-1)],[(1,True)],[(1,4),(1,1)],[(31,1)]):
            with self.subTest(pairs=pairs),self.assertRaises(ValueError):
                recommend_from_pairs(pairs,[prof()])

    def test_pagination_does_not_change_base_rank(self):
        p=[prof(f"15-205{i}.00") for i in range(1,6)]
        r=recommend_from_pairs(demo_pairs(),p,limit=2,offset=2)
        self.assertEqual(r["match_count"],5)
        self.assertEqual([x["rank"] for x in r["recommendations"]],[3,4])
        self.assertEqual(r["next_offset"],4)
        self.assertEqual([x["rank"] for x in r["summary_recommendations"]],[1,2,3])

    def test_page_validation(self):
        for kw in (dict(limit=0),dict(limit=101),dict(offset=-1),dict(limit=True)):
            with self.subTest(kw=kw),self.assertRaises(ValueError):
                recommend_from_pairs(demo_pairs(),[prof()],**kw)

    def test_browse_retains_unprofiled_without_fit(self):
        p=[prof(),prof("11-1011.00",None,"missing","Unrated role")]
        r=browse_profiles(p,"unrated")
        self.assertEqual(r["total"],1)
        self.assertEqual(r["occupations"][0]["interest_status"],"missing")
        self.assertIsNone(r["occupations"][0]["pearson_r"])
        self.assertIsNone(r["occupations"][0]["fit_category"])

    def test_fingerprint_order_and_changes(self):
        p=[prof(),prof("11-1011.00",None,"missing")]
        self.assertEqual(candidate_fingerprint(p),candidate_fingerprint(reversed(p)))
        self.assertNotEqual(candidate_fingerprint(p),candidate_fingerprint([prof(title="Changed"),p[1]]))

    def test_explanation_and_separate_context(self):
        r=recommend_from_pairs(demo_pairs(),[prof()])
        result=r["recommendations"][0]
        self.assertEqual(result["shared_highest_dimensions"],["I"])
        self.assertIn("Investigative",result["explanation"])
        self.assertNotIn("career_fit_percent",result)
        self.assertTrue(r["internal_preview_only"])
        self.assertEqual(r["policy_version"],"career-launch-interest-v0.1")
