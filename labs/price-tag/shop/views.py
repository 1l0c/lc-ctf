from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import BuyForm
from .models import Order, Product, Wallet


def index(request):
    return render(request, "shop/index.html", {
        "products": Product.objects.all(),
        "wallet": Wallet.objects.get(),
    })


def product_detail(request, slug):
    product = get_object_or_404(Product, slug=slug)
    form = BuyForm(initial={"quantity": 1, "price": product.price})
    return render(request, "shop/product.html", {
        "product": product,
        "form": form,
        "wallet": Wallet.objects.get(),
    })


@require_POST
def buy(request, slug):
    product = get_object_or_404(Product, slug=slug)
    form = BuyForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Please choose a quantity between 1 and 10.")
        return redirect("shop:product", slug=product.slug)

    quantity = form.cleaned_data["quantity"]
    total = form.cleaned_data["price"] * quantity

    with transaction.atomic():
        wallet = Wallet.objects.select_for_update().get()
        if total > wallet.balance:
            messages.error(request, "You do not have enough points for this order.")
            return redirect("shop:product", slug=product.slug)

        wallet.balance -= total
        wallet.save()
        order = Order.objects.create(product=product, quantity=quantity, total=total)

    return redirect("shop:order", pk=order.pk)


def order_detail(request, pk):
    order = get_object_or_404(Order, pk=pk)
    return render(request, "shop/order.html", {
        "order": order,
        "wallet": Wallet.objects.get(),
    })
