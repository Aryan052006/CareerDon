from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm, PasswordResetForm
from .models import CareerProfile, RecoveryContact
from .policy import POLICY_VERSION


class RegistrationForm(UserCreationForm):
    # The existing local Django auth.User remains the identity provider for this stage.
    email = forms.EmailField(required=False, max_length=254, label="Recovery email (optional)",
                             help_text="For local testing, use a fictional address. Verify it before recovery.",
                             widget=forms.EmailInput(attrs={"autocomplete":"email"}))

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ("username", "email")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if email and RecoveryContact.objects.filter(email=email).exists():
            raise forms.ValidationError("This recovery address is unavailable. Use another or leave it blank.")
        return email


class CareerProfileForm(forms.ModelForm):
    class Meta:
        model = CareerProfile
        fields = ("education_stage", "field_of_study", "qualification", "experience_summary", "career_goals")
        widgets = {
            "field_of_study": forms.TextInput(attrs={"placeholder":"e.g. Computer Engineering"}),
            "qualification": forms.TextInput(attrs={"placeholder":"e.g. B.Tech"}),
            "experience_summary": forms.Textarea(attrs={"rows":3,"placeholder":"Optional coursework, projects or experience"}),
            "career_goals": forms.Textarea(attrs={"rows":3,"placeholder":"Optional career interests or goals"}),
        }


class ConsentForm(forms.Form):
    policy_version = forms.CharField(widget=forms.HiddenInput, initial=POLICY_VERSION)
    adult = forms.BooleanField(label="I confirm I am at least 18 years old.")
    audience = forms.BooleanField(label="I am a degree student, graduate or postgraduate.")
    accept = forms.BooleanField(label="I have read the notice and agree to the stated local demo purpose.")

    def clean_policy_version(self):
        if self.cleaned_data["policy_version"] != POLICY_VERSION:
            raise forms.ValidationError("The notice changed; refresh and review it again.")
        return POLICY_VERSION


class VerifiedPasswordResetForm(PasswordResetForm):
    """Django reset tokens and email rendering, restricted to verified recovery contacts."""
    def save(self, *args, **kwargs):
        # Pin links to the local request host instead of a possibly configured production Site domain.
        request = kwargs.get("request")
        if request is not None:
            kwargs["domain_override"] = request.get_host()
        return super().save(*args, **kwargs)

    def get_users(self, email):
        normalized = email.strip().lower()
        for contact in RecoveryContact.objects.filter(email=normalized, verified_at__isnull=False).select_related("user"):
            user = contact.user
            # The default Django reset form sends to the auth user's email field.
            # If another app or an administrator changes it, fail closed.
            if user.is_active and user.has_usable_password() and user.email == contact.email:
                yield user
