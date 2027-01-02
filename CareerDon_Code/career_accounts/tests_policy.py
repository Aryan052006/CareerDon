from types import SimpleNamespace
from unittest import TestCase
from .policy import PURPOSE, POLICY_VERSION, current_grant, validate_decision


class PolicyTests(TestCase):
    def test_current_grant_requires_both_attestations(self):
        event = SimpleNamespace(purpose=PURPOSE, policy_version=POLICY_VERSION,
                                decision="granted", adult_attested=True, audience_attested=True)
        self.assertTrue(current_grant(event))
        event.adult_attested = False
        self.assertFalse(current_grant(event))

    def test_previous_notice_does_not_authorize(self):
        event = SimpleNamespace(purpose=PURPOSE, policy_version="old", decision="granted",
                                adult_attested=True, audience_attested=True)
        self.assertFalse(current_grant(event))

    def test_wrong_purpose_does_not_authorize(self):
        event = SimpleNamespace(purpose="other", policy_version=POLICY_VERSION, decision="granted",
                                adult_attested=True, audience_attested=True)
        self.assertFalse(current_grant(event))

    def test_ungranted_states_do_not_authorize(self):
        self.assertFalse(current_grant(None))
        for state in ("declined", "withdrawn"):
            event=SimpleNamespace(purpose=PURPOSE,policy_version=POLICY_VERSION,decision=state,
                                  adult_attested=False,audience_attested=False)
            self.assertFalse(current_grant(event))

    def test_invalid_attestations_rejected(self):
        for adult, audience in [(False,True),(True,False),(False,False),("yes",True)]:
            with self.subTest(adult=adult,audience=audience),self.assertRaises(ValueError):
                validate_decision("granted",adult,audience)

    def test_no_attestations_retained_for_withdrawal(self):
        self.assertEqual(validate_decision("withdrawn",False,False),"withdrawn")
        with self.assertRaises(ValueError):
            validate_decision("withdrawn",True,True)
        with self.assertRaises(ValueError):
            validate_decision("invalid",False,False)
