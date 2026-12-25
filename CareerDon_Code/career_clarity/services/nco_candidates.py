"""Internal research lookup only. No exact NCO occupation equivalence is asserted."""
import re
from ..models import NcoOccupationReference,Occupation,CrosswalkResolution
from .nco_import import get_release
from .crosswalk_import import local_releases,crosswalk_release
from .onet_import import ImportRejected
from .nco_parser import pdf_name


def family_preview(family):
    if not re.fullmatch(r"[1-9][0-9]{3}",family):
        raise ImportRejected("Use a four-digit ISCO family from divisions 1–9.")
    nco=get_release()
    rows=NcoOccupationReference.objects.filter(nco_release=nco,isco_family=family).order_by("nco_code").prefetch_related("page_evidence__source_file")
    candidates=[]
    for r in rows:
        candidates.append(dict(nco_code=r.nco_code,coverage=r.coverage,review_status="unreviewed",
               page_references=[dict(section=e.section,volume=e.volume,pdf_page=e.pdf_page,
                    printed_page=e.printed_page,source_file=e.source_file.file_name)
                    for e in sorted(r.page_evidence.all(),key=lambda e:e.pdf_page)]))
    return dict(isco_family=family,nco_source_state=nco.approval_state,internal_preview_only=True,
                product_localization_enabled=False,relation="shared_isco_family_only",candidates=candidates)


def onet_preview(code):
    onet,esco=local_releases(); cw=crosswalk_release()
    if not Occupation.objects.filter(onet_release=onet,onet_code=code).exists():
        raise ImportRejected("O*NET code not found.")
    exact=list(CrosswalkResolution.objects.filter(raw_record__crosswalk_release=cw,raw_record__onet_code=code,
                raw_record__relation="exactMatch",onet_release=onet,esco_release=esco).select_related("esco_occupation__isco_group"))
    if len(exact)!=1 or not exact[0].is_valid or exact[0].mapping_status!="unique_exact" or exact[0].review_status in ("blocked","rejected"):
        return dict(onet_code=code,internal_preview_only=True,product_localization_enabled=False,
                    status="no_unique_compatible_exact_esco_target",candidates=[])
    target=exact[0].esco_occupation
    if not target or target.esco_release_id!=esco.pk or target.isco_group.esco_release_id!=esco.pk:
        raise ImportRejected("Cross-release ESCO target; audit crosswalk and ESCO sources.")
    family=target.isco_group.code
    if not re.fullmatch(r"[1-9][0-9]{3}",family):
        return dict(onet_code=code,internal_preview_only=True,product_localization_enabled=False,
                    status="no_supported_four_digit_family",candidates=[])
    result=family_preview(family)
    result.update(onet_code=code,esco_uri=target.uri,esco_label=target.label,
                  crosswalk_review_status=exact[0].review_status,status="unreviewed_family_candidates")
    return result
