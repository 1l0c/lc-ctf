import pytest

from ctf.models import Lab
from ctf.services import catalog
from ctf.services import event as event_service

pytestmark = pytest.mark.django_db


def slugs(qs):
    return [lab.slug for lab in qs]


def test_teams_see_nothing_before_start(labs, clock):
    assert slugs(catalog.visible_labs(is_staff=False)) == []
    assert slugs(catalog.visible_labs(is_staff=True)) == ["guided-demo", "chained-demo"]


def test_teams_see_enabled_labs_once_started(labs, clock):
    event_service.start_event(10)
    catalog.set_lab_enabled("chained-demo", False)
    assert slugs(catalog.visible_labs(is_staff=False)) == ["guided-demo"]
    assert catalog.get_visible_lab("chained-demo", is_staff=False) is None
    assert catalog.get_visible_lab("chained-demo", is_staff=True).slug == "chained-demo"
    event_service.end_event()
    assert slugs(catalog.visible_labs(is_staff=False)) == ["guided-demo"]


def test_missing_labs_hidden_from_everyone(labs, clock):
    Lab.objects.filter(slug="guided-demo").update(present=False)
    event_service.start_event(10)
    assert slugs(catalog.visible_labs(is_staff=False)) == ["chained-demo"]
    assert slugs(catalog.visible_labs(is_staff=True)) == ["chained-demo"]


def test_presets(labs):
    assert catalog.apply_lab_preset("none").ok
    assert not Lab.objects.filter(enabled=True).exists()
    assert catalog.apply_lab_preset("all").ok
    assert Lab.objects.filter(enabled=False).count() == 0
    assert catalog.apply_lab_preset("session1").error == "bad_request"
    assert catalog.apply_lab_preset("other").error == "bad_request"
    assert Lab.objects.filter(enabled=False).count() == 0


def test_switches(labs):
    assert catalog.set_lab_enabled("nope", True).error == "unknown_lab"
    assert catalog.set_solution_revealed("guided-demo", True).ok
    lab = Lab.objects.get(slug="guided-demo")
    assert lab.solution_revealed
    assert catalog.solution_visible(lab, is_staff=False)
    assert catalog.set_solution_revealed("guided-demo", False).ok
    lab.refresh_from_db()
    assert not catalog.solution_visible(lab, is_staff=False)
    assert catalog.solution_visible(lab, is_staff=True)
    assert catalog.set_solution_revealed("nope", True).error == "unknown_lab"


def test_labs_are_ordered_easy_medium_hard_then_number(labs):
    from ctf.models import Lab

    guided, chained = labs["guided-demo"], labs["chained-demo"]
    Lab.objects.filter(pk=guided.pk).update(difficulty="hard", number=1)
    Lab.objects.filter(pk=chained.pk).update(difficulty="easy", number=2)
    assert [lab.slug for lab in catalog.visible_labs(is_staff=True)] == ["chained-demo", "guided-demo"]
    Lab.objects.filter(pk=guided.pk).update(difficulty="easy")
    assert [lab.slug for lab in catalog.visible_labs(is_staff=True)] == ["guided-demo", "chained-demo"]
    Lab.objects.filter(pk=chained.pk).update(difficulty="medium")
    Lab.objects.filter(pk=guided.pk).update(difficulty="hard")
    assert [lab.slug for lab in catalog.visible_labs(is_staff=True)] == ["chained-demo", "guided-demo"]


def test_insane_labs_come_last(labs):
    from ctf.models import Lab

    guided, chained = labs["guided-demo"], labs["chained-demo"]
    Lab.objects.filter(pk=guided.pk).update(difficulty="insane", number=1)
    Lab.objects.filter(pk=chained.pk).update(difficulty="hard", number=2)
    assert [lab.slug for lab in catalog.visible_labs(is_staff=True)] == ["chained-demo", "guided-demo"]
