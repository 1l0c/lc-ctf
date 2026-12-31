from django import forms


class ResetRequestForm(forms.Form):
    username = forms.CharField(max_length=150)


class ResetConfirmForm(forms.Form):
    username = forms.CharField(max_length=150)
    token = forms.CharField(max_length=128)
