from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from ...services.recommendation_repository import recommend_demo
from ...services.onet_import import ImportRejected
from .import_crosswalk import local_guard


class Command(BaseCommand):
    help = "Read-only Stage 10 regression against the exact supplied O*NET 31.1 reference."
    def handle(self,*args,**opts):
        local_guard()
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                r = recommend_demo(limit=5)
                if (r["interest_profile"]["vector"] != [8,18,10,6,7,16]
                    or r["profile_status_counts"] != dict(rankable=923,missing=93,flat=0,incomplete=0,invalid=0)
                    or r["evaluated_profiles"]!=923 or r["match_count"]!=209
                    or r["fit_counts"]!=dict(Best=57,Good=53,Okay=99)
                    or [x["onet_code"] for x in r["recommendations"]] !=
                       ["15-2051.00","15-1254.00","15-2041.00","15-2021.00","15-1252.00"]
                    or abs(r["recommendations"][0]["pearson_r"]-0.9880527893404374)>1e-12):
                    raise ImportRejected("Recommendation benchmark differs from reviewed archive.")
                for mode,status in (("incomplete","needs_completion"),("flat","needs_interest_review")):
                    test=recommend_demo(mode)
                    if test["status"]!=status or test["recommendations"] or test["evaluated_profiles"]:
                        raise ImportRejected("Interest completeness/flatness gate failed.")
        except (ImportRejected,ValueError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("O*NET reference: 1016 occupations; 923 ranked profiles evaluated; 93 unprofiled.")
        self.stdout.write("Synthetic vector: [8, 18, 10, 6, 7, 16]")
        self.stdout.write("Matches: 209 (Best 57, Good 53, Okay 99)")
        for x in r["recommendations"]:
            self.stdout.write(f"{x['rank']}. {x['title']} ({x['onet_code']}) r={x['display_r']} {x['fit_category']}")
        self.stdout.write(self.style.SUCCESS("RECOMMENDATION TECHNICAL QA PASSED — internal preview, no database writes."))
