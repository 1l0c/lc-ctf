import hashlib
import hmac

import pytest
from django.core.exceptions import ImproperlyConfigured

from ctf.services import flags

SECRET = "s3cret"


def test_derivation_matches_contract():
    expected = hmac.new(b"s3cret", b"7:price-tag:main", hashlib.sha256).hexdigest()[:32]
    assert flags.derive_flag(7, "price-tag", "main", SECRET) == "FLAG{" + expected + "}"


def test_flag_is_stable_and_unique():
    a = flags.derive_flag(1, "price-tag", "main", SECRET)
    assert a == flags.derive_flag(1, "price-tag", "main", SECRET)
    assert a != flags.derive_flag(2, "price-tag", "main", SECRET)
    assert a != flags.derive_flag(1, "notes", "main", SECRET)
    assert a != flags.derive_flag(1, "price-tag", "other", SECRET)
    assert a != flags.derive_flag(1, "price-tag", "main", "other-secret")


def test_default_secret_comes_from_settings(settings):
    settings.CTF_FLAG_SECRET = SECRET
    assert flags.derive_flag(1, "x", "main") == flags.derive_flag(1, "x", "main", SECRET)


def test_missing_secret_is_an_error(settings):
    settings.CTF_FLAG_SECRET = ""
    with pytest.raises(ImproperlyConfigured):
        flags.derive_flag(1, "x", "main")


def test_lab_flags_for_spawner():
    result = flags.lab_flags(3, "helpdesk", ["log", "idor"], SECRET)
    assert result == {
        "log": flags.derive_flag(3, "helpdesk", "log", SECRET),
        "idor": flags.derive_flag(3, "helpdesk", "idor", SECRET),
    }


@pytest.mark.parametrize("wrap", ["FLAG{%s}", "%s", "flag{%s}", "  FLAG{ %s }  ", "Flag{%s}"])
def test_valid_with_or_without_wrapper(wrap):
    body = flags.flag_body(5, "lab", "main", SECRET)
    assert flags.is_valid_flag(wrap % body, 5, "lab", "main", SECRET)
    assert flags.is_valid_flag(wrap % body.upper(), 5, "lab", "main", SECRET)


@pytest.mark.parametrize("value", ["", "FLAG{}", "FLAG{abc}", "nope", "FLAG{{x}}", "g" * 32])
def test_invalid_values(value):
    assert not flags.is_valid_flag(value, 5, "lab", "main", SECRET)
    assert flags.find_flag_owner(value, [1, 2, 5], "lab", ["main"], SECRET) is None


def test_other_team_flag_is_rejected_and_owner_found():
    other = flags.derive_flag(9, "lab", "s2", SECRET)
    assert not flags.is_valid_flag(other, 5, "lab", "s2", SECRET)
    assert flags.find_flag_owner(other, [5, 7, 9], "lab", ["s1", "s2"], SECRET) == (9, "s2")
    assert flags.find_flag_owner(other, [5, 7], "lab", ["s1", "s2"], SECRET) is None


def test_extract_body():
    body = flags.flag_body(1, "a", "b", SECRET)
    assert flags.extract_body(f"FLAG{{{body.upper()}}}") == body
    assert flags.extract_body("FLAG{" + body + "0}") is None
