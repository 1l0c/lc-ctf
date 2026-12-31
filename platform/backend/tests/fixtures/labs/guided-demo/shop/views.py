from django.shortcuts import render


def checkout(request):
    price = int(request.POST["price"])
    return render(request, "shop/index.html", {"price": price})
