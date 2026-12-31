import pytest

from ctf.services import answers


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("  Price  ", "price"),
        ("PRICE", "price"),
        ("a   b\t c", "a b c"),
        ('"price"', "price"),
        ("'price'", "price"),
        ("`price`", "price"),
        ("price.", "price"),
        ('"price".', "price"),
        ("`price.`", "price"),
        (" ' price ' ", "price"),
        ("", ""),
        ("...", ""),
    ],
)
def test_normalize(raw, expected):
    assert answers.normalize(raw) == expected


@pytest.mark.parametrize(
    "submitted",
    ["checkout", "checkout()", "Checkout()", "views.checkout", "shop.views.checkout()", "`checkout`", "checkout."],
)
def test_identifier_accepts(submitted):
    assert answers.is_correct("identifier", submitted, ["checkout"])


@pytest.mark.parametrize("submitted", ["check_out", "checkouts", "checkout(x)", "checkout ()x", "", "chekout"])
def test_identifier_rejects(submitted):
    assert not answers.is_correct("identifier", submitted, ["checkout"])


def test_identifier_accepted_list_is_normalised_too():
    assert answers.is_correct("identifier", "price", ["request.POST.price"])
    assert answers.is_correct("identifier", "colour", ["color", "colour"])


@pytest.mark.parametrize("submitted", ["400", " 400 ", "400.0", "+400", '"400"', "400."])
def test_number_accepts(submitted):
    assert answers.is_correct("number", submitted, ["400"])


@pytest.mark.parametrize("submitted", ["4OO", "401", "40", "four hundred", "1e999999999", "nan", "inf", ""])
def test_number_rejects(submitted):
    assert not answers.is_correct("number", submitted, ["400"])


def test_number_zero_and_negative():
    assert answers.is_correct("number", "-0", ["0"])
    assert answers.is_correct("number", "-5", ["-5.00"])
    assert not answers.is_correct("number", "5", ["-5"])


@pytest.mark.parametrize(
    "submitted",
    [
        "/admin/notes/",
        "admin/notes",
        "http://127.0.0.1:20017/admin/notes/",
        "https://example.com/admin/notes",
        "//host/admin/notes",
        "/ADMIN/notes",
    ],
)
def test_path_accepts(submitted):
    assert answers.is_correct("path", submitted, ["/admin/notes"])


@pytest.mark.parametrize("submitted", ["/admin", "/admin/notes/1", "admin//notes", "http://host/", ""])
def test_path_rejects(submitted):
    assert not answers.is_correct("path", submitted, ["/admin/notes"])


def test_regex_full_match_only():
    accepted = [r"[0-9a-f]{32}"]
    assert answers.is_correct("regex", "0123456789ABCDEF0123456789abcdef", accepted)
    assert answers.is_correct("regex", "`0123456789abcdef0123456789abcdef`", accepted)
    assert not answers.is_correct("regex", "x0123456789abcdef0123456789abcdef", accepted)
    assert not answers.is_correct("regex", "0123", accepted)


def test_regex_invalid_pattern_never_matches():
    assert not answers.is_correct("regex", "abc", ["(", "abd"])
    assert answers.is_correct("regex", "abc", ["(", "abc"])
    assert answers.validate_regex("(") is not None
    assert answers.validate_regex("a+") is None


def test_text_is_plain_normalised_equality():
    assert answers.is_correct("text", "  Hello   World. ", ["hello world"])
    assert not answers.is_correct("text", "hello", ["hello world"])


def test_no_fuzzy_matching():
    assert not answers.is_correct("text", "pricee", ["price"])
    assert not answers.is_correct("identifier", "pric", ["price"])


def test_unknown_type():
    with pytest.raises(ValueError, match="Unknown answer type"):
        answers.canonical("fuzzy", "x")
