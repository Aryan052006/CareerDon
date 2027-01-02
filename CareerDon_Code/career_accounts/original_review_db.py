"""Reuse existing version-bound review and pilot releases; no new authority."""
from django.conf import settings
from .assessment_demo_logic import COUNTS,DemoRejected
from .assessment_review_db import catalog
from .original_review_logic import guided_packet
from . import interest_pilot_db as interest_db, extended_pilot_db as extended_db
from . import interest_pilot_logic as interest_logic, extended_pilot_logic as extended_logic
from .interest_pilot_models import InterestPilotRelease
from .extended_pilot_models import ExtendedPilotRelease


def draft_for(key,row):
    if key=="onet_mini_ip":
        draft=interest_db.get_current_draft(row)
        return interest_logic.prepare_packet(row,draft)
    draft=extended_db.get_current_draft(row)
    return extended_logic.prepare_packet(row,draft)


def review_bundle():
    rows=catalog()
    packet=guided_packet(rows)
    drafts={key:draft_for(key,rows[key]) for key in COUNTS}
    return packet,drafts


def readiness():
    rows=catalog()
    results=[]
    for key in COUNTS:
        row=rows[key]
        base={"key":key,"technical":row.get("technical_check")=="passed" and not row.get("blockers"),
              "draft":False,"authorization":"missing","flag":getattr(settings,
                "CAREER_INTEREST_PILOT_ENABLED" if key=="onet_mini_ip" else "CAREER_EXTENDED_PILOT_ENABLED",False) is True}
        if not base["technical"]:
            base["authorization"]="unavailable"
        else:
            try:
                draft_for(key,row);base["draft"]=True
            except DemoRejected:
                pass
            model=InterestPilotRelease if key=="onet_mini_ip" else ExtendedPilotRelease
            release=model.objects.filter(instrument=key,revoked_at__isnull=True).select_related("draft").first()
            if release is not None:
                try:
                    verify=interest_logic.verify_release if key=="onet_mini_ip" else extended_logic.verify_release
                    verify(release,row,release.draft,interest_db.today())
                    base["authorization"]="current_record"
                except DemoRejected:
                    base["authorization"]="closed_or_stale"
        results.append(base)
    return results
