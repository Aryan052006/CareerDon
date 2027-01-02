from django.db import models
from django.core.exceptions import ValidationError

class Named(models.Model):
    name = models.CharField(max_length=160, unique=True)
    class Meta:
        abstract = True
        ordering = ['name']
    def __str__(self):
        return self.name

class Branch(Named):
    code = models.SlugField(unique=True)
    aliases = models.TextField(blank=True, help_text="Separate aliases with |")
    undergraduate = models.ManyToManyField('Topic', blank=True, related_name='ug_branches')
    postgraduate = models.ManyToManyField('Topic', blank=True, related_name='pg_branches')

class Topic(Named):
    pass

class Skill(Named):
    aliases = models.TextField(blank=True, help_text="Separate aliases with |")
    shared = models.BooleanField(default=False)

class Domain(Named):
    code = models.SlugField(unique=True)
    topics = models.ManyToManyField(Topic, blank=True)
    skills = models.ManyToManyField(Skill, blank=True)

class Role(Named):
    domains = models.ManyToManyField(Domain)

class Target(models.Model):
    role = models.ForeignKey(Role,on_delete=models.PROTECT)
    skill = models.ForeignKey(Skill,on_delete=models.PROTECT)
    category = models.CharField(max_length=8,choices=[('core','Core'),('optional','Optional')])
    level = models.PositiveSmallIntegerField(choices=[(1,'Studied basics'),(2,'Practised with guidance'),(3,'Used independently'),(4,'Applied in complex projects')])
    class Meta:
        unique_together = [('role','skill')]
        constraints = [models.CheckConstraint(condition=models.Q(level__range=(1,4),category__in=['core','optional']),name='catalogue_valid_target')]
    def __str__(self):
        return f'{self.role} / {self.skill}'

class Prerequisite(models.Model):
    skill = models.ForeignKey(Skill,on_delete=models.PROTECT,related_name='foundations')
    requires = models.ForeignKey(Skill,on_delete=models.PROTECT,related_name='next_steps')
    class Meta:
        unique_together = [('skill','requires')]
        constraints = [models.CheckConstraint(condition=~models.Q(skill=models.F('requires')),name='catalogue_no_self')]
    def clean(self):
        if not self.skill_id or not self.requires_id:
            return
        graph={}
        for a,b in type(self).objects.exclude(pk=self.pk).values_list('skill_id','requires_id'):
            graph.setdefault(a,[]).append(b)
        todo,seen=[self.requires_id],set()
        while todo:
            key=todo.pop()
            if key==self.skill_id:
                raise ValidationError('This prerequisite would create a cycle.')
            if key not in seen:
                seen.add(key)
                todo.extend(graph.get(key,[]))
    def __str__(self):
        return f'{self.skill} requires {self.requires}'

class Seed(models.Model):
    version = models.CharField(max_length=32,primary_key=True)
    imported_at = models.DateTimeField(auto_now_add=True)

class ReferenceLink(models.Model):
    """An editorial mapping to the exact identity of a reference occupation."""
    from django.core.validators import RegexValidator
    role = models.OneToOneField(Role, on_delete=models.CASCADE, related_name='reference_link')
    occupation_code = models.CharField(max_length=10, validators=[RegexValidator(r'^[0-9]{2}-[0-9]{4}\.[0-9]{2}$')])
    occupation_title = models.CharField(max_length=240)
    def __str__(self):
        return str(self.role)
