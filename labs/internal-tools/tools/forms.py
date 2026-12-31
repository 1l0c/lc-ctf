from django import forms


class CheckForm(forms.Form):
    url = forms.URLField(label="Service URL", max_length=2000, assume_scheme="http")
