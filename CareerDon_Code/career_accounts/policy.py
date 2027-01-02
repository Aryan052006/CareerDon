"""Local demo policy. Company-approved notices must be versioned separately."""
PURPOSE = "career_clarity_profile_demo"
POLICY_VERSION = "career-launch-profile-demo-v1"
NOTICE = (
    "This local development preview stores the optional career profile for account and workflow testing. "
    "Use fictional information only. Live assessments, career reports, cross-module sharing and public "
    "deployment are not enabled. You may decline or withdraw at any time; this blocks profile access "
    "and updates until you choose to grant consent again. Withdrawal is not automatic deletion; "
    "retention, deletion and the production privacy notice must be agreed before launch."
)


def validate_decision(decision, adult, audience):
    if decision not in ("granted", "declined", "withdrawn"):
        raise ValueError("Unknown consent decision.")
    if type(adult) is not bool or type(audience) is not bool:
        raise ValueError("Attestations must be true or false.")
    if decision == "granted" and not (adult and audience):
        raise ValueError("Confirm adult eligibility and Career Launch audience before granting consent.")
    if decision != "granted" and (adult or audience):
        raise ValueError("Do not retain eligibility attestations with declined or withdrawn consent.")
    return decision


def current_grant(event):
    return bool(event and event.purpose == PURPOSE and event.policy_version == POLICY_VERSION
                and event.decision == "granted" and event.adult_attested and event.audience_attested)
