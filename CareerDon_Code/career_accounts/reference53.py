"""Role mappings are admin-editable once initialized. No automatic approvals."""
from career_catalogue.models import ReferenceLink,Seed

VERSION='53-reference-links'

def effective_links():
    # Preserve the earlier release until the explicit one-time link import.
    # After import, a deliberately deleted mapping must remain deleted.
    if not Seed.objects.filter(pk=VERSION).exists():
        from .unified50 import links
        return links()
    return {name:(code,title) for name,code,title in
        ReferenceLink.objects.values_list('role__name','occupation_code','occupation_title')}
