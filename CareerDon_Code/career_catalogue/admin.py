from django.contrib import admin
from .models import Branch,Topic,Domain,Role,Skill,Target,Prerequisite,ReferenceLink

class NamedAdmin(admin.ModelAdmin):
    search_fields=('name',)

admin.site.register(Topic,NamedAdmin)

@admin.register(Branch)
class BranchAdmin(NamedAdmin):
    filter_horizontal=('undergraduate','postgraduate')
    search_fields=('name','aliases','code')

@admin.register(Domain)
class DomainAdmin(NamedAdmin):
    filter_horizontal=('topics','skills')

@admin.register(Skill)
class SkillAdmin(NamedAdmin):
    search_fields=('name','aliases')
    list_display=('name','aliases','shared')
    list_filter=('shared',)

class Reference(admin.StackedInline):
    model=ReferenceLink
    extra=0
    max_num=1
    verbose_name_plural='Related occupational reference (editorial mapping)'

class Targets(admin.TabularInline):
    model=Target
    autocomplete_fields=('skill',)
    extra=0

@admin.register(Role)
class RoleAdmin(NamedAdmin):
    filter_horizontal=('domains',)
    inlines=[Targets,Reference]

    change_list_template='admin/career_catalogue/role/change_list.html'
    def changelist_view(self, request, extra_context=None):
        counts={}
        for model,label in ((Branch,'Branches'),(Domain,'Domains'),(Skill,'Skills'),(Role,'Career paths'),(Target,'Study targets'),(Prerequisite,'Prerequisites'),(ReferenceLink,'Occupation links')):
            if request.user.has_perm('career_catalogue.view_'+model._meta.model_name) or request.user.has_perm('career_catalogue.change_'+model._meta.model_name):
                counts[label]=model.objects.count()
        return super().changelist_view(request,extra_context={**(extra_context or {}),'catalogue_counts':counts})


@admin.register(Target)
class TargetAdmin(admin.ModelAdmin):
    autocomplete_fields=('role','skill')
    list_display=('role','skill','category','level')
    list_filter=('category','level')
    search_fields=('role__name','skill__name')
    list_select_related=('role','skill')

@admin.register(Prerequisite)
class DependencyAdmin(admin.ModelAdmin):
    autocomplete_fields=('skill','requires')
    search_fields=('skill__name','requires__name')
    list_select_related=('skill','requires')

@admin.register(ReferenceLink)
class ReferenceLinkAdmin(admin.ModelAdmin):
    autocomplete_fields=('role',)
    list_display=('role','occupation_code','occupation_title')
    search_fields=('role__name','occupation_code','occupation_title')
    list_select_related=('role',)
