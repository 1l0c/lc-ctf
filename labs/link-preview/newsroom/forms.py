from django import forms


class PreviewForm(forms.Form):
    url = forms.URLField(label="Link", max_length=2000, assume_scheme="https")
