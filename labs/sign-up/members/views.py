from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render

from .forms import SignUpForm
from .models import StaffNote, Talk


def home(request):
    if request.user.is_authenticated:
        return redirect("members:dashboard")
    return render(request, "members/home.html")


def signup(request):
    if request.user.is_authenticated:
        return redirect("members:dashboard")
    form = SignUpForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, f"Welcome, {user.username}! Your account is ready.")
        return redirect("members:dashboard")
    return render(request, "members/signup.html", {"form": form})


@login_required
def dashboard(request):
    return render(request, "members/dashboard.html", {"talks": Talk.objects.all()})


@login_required
def staff_area(request):
    if not request.user.is_staff:
        raise PermissionDenied
    return render(request, "members/staff.html", {"notes": StaffNote.objects.all()})
