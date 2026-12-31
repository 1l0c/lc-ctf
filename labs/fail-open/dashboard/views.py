from django.shortcuts import render

from .access import require_role
from .models import AdminSetting, Service


@require_role("user")
def overview(request):
    services = Service.objects.all()
    return render(request, "dashboard/overview.html", {
        "services": services,
        "healthy": sum(1 for s in services if s.status == "ok"),
    })


@require_role("admin")
def manage(request):
    return render(request, "dashboard/manage.html", {"admin_settings": AdminSetting.objects.all()})
