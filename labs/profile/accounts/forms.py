from django import forms
from django.contrib.auth import get_user_model

User = get_user_model()


class RegisterForm(forms.Form):
    username = forms.RegexField(regex=r"^[A-Za-z0-9_]{3,30}$", max_length=30)
    password = forms.CharField(min_length=6, max_length=100, widget=forms.PasswordInput)

    def clean_username(self):
        username = self.cleaned_data["username"]
        if User.objects.filter(username=username).exists():
            raise forms.ValidationError("That name is already taken.")
        return username
