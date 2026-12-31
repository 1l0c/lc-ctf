from django import forms


class CardForm(forms.Form):
    recipient = forms.CharField(max_length=80, label="Recipient")
    message = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 4}),
        max_length=200,
        label="Message",
        help_text="You can personalise it with the merge field {{ recipient }}.",
    )
