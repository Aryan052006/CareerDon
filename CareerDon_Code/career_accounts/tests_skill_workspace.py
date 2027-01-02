from unittest.mock import patch
from types import SimpleNamespace
from django.contrib.auth import get_user_model
from django.test import TestCase,override_settings,Client
from django.urls import reverse
from .models import SelfSkillInventory
from .tests_personal_planning_logic import skill_fixture
from .skill_comparison import build,TASKS

@override_settings(ROOT_URLCONF="career_accounts.test_urls",DEBUG=True,ALLOWED_HOSTS=["localhost"],CAREER_ACCOUNTS_DEMO_ENABLED=True,CAREER_SELF_SERVICE_ENABLED=True,CAREER_SELF_SERVICE_MATCHING_ENABLED=True)
class InventoryTests(TestCase):
    def test_owner_revision_delete(self):
        client=Client(HTTP_HOST="localhost",REMOTE_ADDR="127.0.0.1")
        url=reverse("career_accounts:skill_inventory")
        owner=get_user_model().objects.create_user(username="inventory-owner")
        other=get_user_model().objects.create_user(username="inventory-other")
        client.force_login(owner)
        cat=SimpleNamespace(profiles=[SimpleNamespace(code="15-2051.00",title="Data Scientists")],release_id="00000000-0000-0000-0000-000000000001")
        grouped={"15-2051.00":skill_fixture()}
        skills,roles=build(cat.profiles,grouped)
        form=dict.fromkeys([*skills,*TASKS],"unknown")
        form.update(SQL="learning_goal",agree="yes",revision="new",target=next(iter(roles)))
        with patch("career_accounts.skill_workspace.reference_catalog",return_value=cat),patch("career_accounts.skill_workspace._rating_rows",return_value=grouped):
            self.assertEqual(client.post(url,form).status_code,302)
            self.assertEqual(client.post(url,form).status_code,409)
            self.assertContains(client.get(reverse("career_accounts:skill_path")),"Join two tables")
            row=SelfSkillInventory.objects.get(user=owner)
            delete=dict(revision=str(row.revision),delete="yes")
            client.force_login(other)
            self.assertEqual(client.post(url,delete).status_code,409)
            self.assertNotContains(client.get(url),"Join two tables")
            client.force_login(owner)
            self.assertEqual(client.post(url,delete).status_code,302)
            self.assertFalse(SelfSkillInventory.objects.exists())
