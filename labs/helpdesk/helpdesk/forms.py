from django import forms

from .models import Profile


class ForgotPasswordForm(forms.Form):
    username = forms.CharField(max_length=150)


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = "__all__"
        widgets = {
            "full_name": forms.TextInput(attrs={"autocomplete": "name"}),
            "phone": forms.TextInput(attrs={"autocomplete": "tel"}),
        }
