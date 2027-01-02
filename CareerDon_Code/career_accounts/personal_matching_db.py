"""New authorized adapter. Never calls the Stage 10 internal preview repository."""
from django.conf import settings
from django.db import connection,transaction
from django.utils import timezone
from career_clarity.models import KnowledgeSnapshot,Occupation,OccupationInterestRating,OccupationJobZone,SourceFile
from career_clarity.services.onet_candidates import list_candidate_profiles
from career_clarity.services.interest_matcher import candidate_fingerprint
from career_clarity.services.recommendation_repository import REFERENCE_FILES, REFERENCE_FINGERPRINT, REFERENCE_PROFILE_COUNT
from .source_review_db import dossier
from .source_review_logic import digest
from .reference_lifecycle_logic import audit_pin
from .knowledge_qa_db import audit_in_transaction
from .readiness_db import local_guard
from .assessment_demo_logic import resolve_pairs
from .interest_pilot_db import invitation_for, _release_ok, today
from .interest_pilot_logic import verify_attempt,NOTICE_VERSION
from .interest_pilot_models import InterestPilotRelease,InterestPilotAttempt
from .personal_matching_logic import active_snapshot_pin,packet_for,checked_record,verify_record,consent_pin,career_cards
from .personal_matching_models import PersonalMatchingRelease,PersonalMatchingConsent


def _lock_reference():
    # Local narrow pilot only. Same sorted table order as Stage 26. Serialize
    # reference reads against edits/imports for one consistent transaction.
    if not connection.in_atomic_block:
        raise ValueError("Matching needs an atomic transaction.")
    tables=sorted(t for t in connection.introspection.table_names() if t.startswith("career_clarity_"))
    if not tables:
        raise ValueError("Career reference tables missing.")
    with connection.cursor() as cursor:
        cursor.execute("SET LOCAL lock_timeout = '5s'")
        cursor.execute("LOCK TABLE "+", ".join(connection.ops.quote_name(t) for t in tables)+" IN SHARE MODE")


def _reference():
    snapshots=list(KnowledgeSnapshot.objects.filter(activated_at__isnull=False,superseded_at__isnull=True)[:2])
    if len(snapshots)!=1:
        raise ValueError("Exactly one active reviewed reference snapshot required.")
    s=snapshots[0]
    releases,rows=dossier()
    members=list(s.snapshot_releases.values_list("source_role","release_id"))
    if len(members)!=len(dict(members)):
        raise ValueError("Duplicate snapshot role.")
    pin=active_snapshot_pin(dict(id=str(s.pk),version=s.curation_version,active=True,qa_status=s.qa_status,
        qa_report=s.qa_report,memberships={r:str(pk) for r,pk in members},parser_versions=s.parser_versions),rows)
    release=releases["onet_database"]
    # Check the specific typed rank inputs before using the lower-level reader.
    files={}
    for f in SourceFile.objects.filter(release=release,file_name__in=REFERENCE_FILES):
        if f.file_name in files or (f.sha256,f.observed_row_count,f.file_size_bytes)!=REFERENCE_FILES[f.file_name]:
            raise ValueError("Rank-input source manifest changed.")
        files[f.file_name]=f
    if set(files)!=set(REFERENCE_FILES):
        raise ValueError("Rank-input manifest missing.")
    for model,query,filename in (
        (Occupation,{"onet_release":release},"occupation_data.csv"),
        (OccupationInterestRating,{"occupation__onet_release":release},"career_interest_types.csv"),
        (OccupationJobZone,{"occupation__onet_release":release},"job_zones.csv")):
        if model.objects.filter(**query).exclude(source_file_id=files[filename].pk).exists():
            raise ValueError("Rank-input provenance changed.")
    profiles=list_candidate_profiles(release)
    if len(profiles)!=REFERENCE_PROFILE_COUNT or candidate_fingerprint(profiles)!=REFERENCE_FINGERPRINT:
        raise ValueError("Audited candidate data changed.")
    return pin,profiles


def _pilot_pin(pilot):
    # No participant data read. Exact original reviewed local pilot remains active;
    # the separate decision explicitly authorizes additional use of this pilot only.
    if pilot.instrument!="onet_mini_ip":
        raise ValueError("Interest pilot required.")
    auth,bank,_=_release_ok(pilot)
    return dict(release_id=str(pilot.pk),authorization_digest=pilot.authorization_digest,
                bank_fingerprint=bank.fingerprint,expiry=pilot.expires_on.isoformat(),
                attribution=auth["attribution"],attribution_placement=auth["attribution_placement"])


def _expected(pilot):
    snap,profiles=_reference()
    return packet_for(snap,_pilot_pin(pilot),candidate_fingerprint(profiles)),profiles


def _operator_pilot():
    pilot=InterestPilotRelease.objects.select_for_update().filter(
        instrument="onet_mini_ip",revoked_at__isnull=True,expires_on__gte=today()).first()
    if pilot is None:
        raise ValueError("Current authorized career-interest pilot missing.")
    return pilot


def review_matching(paths,packet=None,evidence_sha=None,apply=False,progress=lambda _:None):
    local_guard()
    with transaction.atomic():
        pilot=_operator_pilot()
        _lock_reference()
        expected,_=_expected(pilot)
        if PersonalMatchingRelease.objects.filter(revoked_at__isnull=True).exists():
            raise ValueError("An unrevoked matching authorization exists; revoke it explicitly first.")
        fresh=audit_in_transaction(paths,progress=progress)
        if audit_pin(fresh)!=expected["reference"]["audit_content_sha256"]:
            raise ValueError("Fresh original-file QA differs from the reviewed reference snapshot.")
        if packet is None:
            if apply:
                raise ValueError("Actual matching review packet required.")
            return expected
        record,expiry=checked_record(packet,expected,today(),evidence_sha)
        if apply:
            grant=PersonalMatchingRelease.objects.create(pilot=pilot,authorization=record,
                authorization_digest=digest(record),expires_on=expiry)
            return str(grant.pk)
        return None


def readiness():
    """No user records; exact current prerequisites, no grant or source change."""
    local_guard()
    with transaction.atomic():
        # Check snapshot independently to give a precise next action even with no pilot.
        snapshots=KnowledgeSnapshot.objects.filter(activated_at__isnull=False,superseded_at__isnull=True)
        if snapshots.count()!=1:
            raise ValueError("Exactly one active reviewed reference snapshot required (Stage 20A/26).")
        pilot=_operator_pilot()
        _lock_reference()
        expected,_=_expected(pilot)
        grant=PersonalMatchingRelease.objects.filter(revoked_at__isnull=True).first()
        if grant is None or grant.pilot_id!=pilot.pk:
            raise ValueError("Supplemental personal matching authorization missing.")
        verify_record(grant.authorization,grant.authorization_digest,expected,today(),grant.expires_on)
        return getattr(settings,"CAREER_PERSONAL_MATCHING_ENABLED",False) is True and getattr(settings,"CAREER_INTEREST_PILOT_ENABLED",False) is True


def revoke(pk):
    local_guard()
    with transaction.atomic():
        grant=PersonalMatchingRelease.objects.select_for_update().get(pk=pk)
        if grant.revoked_at is None:
            grant.revoked_at=timezone.now()
            grant.save(update_fields=["revoked_at"])
        PersonalMatchingConsent.objects.filter(release=grant).delete()


def participant_context(user):
    """Caller holds user-row lock via qa_access, then original pilot locks."""
    if getattr(settings,"CAREER_PERSONAL_MATCHING_ENABLED",False) is not True:
        raise ValueError("Matching not enabled.")
    if not user.is_active or user.is_staff or user.is_superuser:
        raise ValueError("Eligible participant required.")
    invite,original_auth,bank,_=invitation_for(user)
    if invite.user_id!=user.pk or invite.withdrawn_at is not None:
        raise ValueError("Current owner invitation required.")
    attempt=InterestPilotAttempt.objects.select_for_update().filter(invitation=invite).first()
    if (attempt is None or attempt.status!="completed" or attempt.adult_attested is not True or
        attempt.audience_attested is not True or attempt.notice_version!=NOTICE_VERSION or
        attempt.finished_at is None or attempt.consented_at is None or attempt.finished_at<attempt.consented_at or attempt.revision<1):
        raise ValueError("Complete the current consented interest assessment.")
    values=verify_attempt(attempt,bank)
    grant=PersonalMatchingRelease.objects.select_for_update().filter(pilot=invite.release,revoked_at__isnull=True,expires_on__gte=today()).first()
    if grant is None:
        raise ValueError("Current matching authorization required.")
    _lock_reference()
    expected,profiles=_expected(invite.release)
    review=verify_record(grant.authorization,grant.authorization_digest,expected,today(),grant.expires_on)
    pin=consent_pin(grant,attempt)
    consent=PersonalMatchingConsent.objects.filter(attempt=attempt,release=grant,consent_digest=pin).exists()
    return attempt,grant,review,original_auth,values,bank,profiles,pin,consent


def result_for(context):
    attempt,grant,review,auth,values,bank,profiles,pin,consent=context
    if not consent:
        raise ValueError("Separate opt-in required.")
    data=career_cards(resolve_pairs(values,bank.questions,numeric=True),profiles)
    return data


def withdraw(user):
    # Independent of current flags, grant expiry or snapshot state. No scores copied.
    PersonalMatchingConsent.objects.filter(attempt__invitation__user=user).delete()
