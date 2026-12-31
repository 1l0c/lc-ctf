from django.shortcuts import render
from django.template import Context, Template, TemplateSyntaxError
from django.utils.safestring import mark_safe

from .forms import CardForm
from .models import Campaign

MESSAGE_MAX = 200


def render_message(message, context):
    """Render a card message, expanding merge fields like {{ recipient }}."""
    return Template(message).render(Context(context))


def preview(request):
    form = CardForm(request.POST or None)
    card = None
    error = None
    if request.method == "POST" and form.is_valid():
        recipient = form.cleaned_data["recipient"]
        message = form.cleaned_data["message"][:MESSAGE_MAX]
        campaign = Campaign.objects.get()
        # Shared card/campaign context: the recipient to greet and the campaign's reward code,
        # which the voucher template prints when the card is redeemed.
        context = {
            "recipient": recipient,
            "reward": campaign.reward_code,
        }
        try:
            body = render_message(message, context)
            card = {"recipient": recipient, "body": mark_safe(body)}
        except TemplateSyntaxError as exc:
            error = f"Could not render the card: {exc}"
    return render(request, "cards/preview.html", {"form": form, "card": card, "error": error})
