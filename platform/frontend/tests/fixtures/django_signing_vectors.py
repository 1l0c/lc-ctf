"""Generate django-signing-vectors.json with the real django.core.signing (Django 6.0.6).

Run from platform/frontend with the backend's virtualenv:

    ../backend/.venv/bin/python tests/fixtures/django_signing_vectors.py

The frontend's Django signer (app/utils/toolbox/djangoSigner.ts) must reproduce every token
byte for byte (tests/djangoSigner.test.ts).
"""

import json
import sys
from pathlib import Path
from unittest import mock

import django
from django.conf import settings

settings.configure(SECRET_KEY="unused-settings-key", SECRET_KEY_FALLBACKS=[])
django.setup()

from django.core import signing  # noqa: E402

OUT = Path(__file__).with_name("django-signing-vectors.json")
TS = 1772442840  # 2026-03-02T09:14:00Z

# (name, key, salt, JSON text of the payload, timestamp)
DUMPS = [
    ("default salt, small dict", "s3cr3t-key", "django.core.signing", '{"user": 42, "admin": false}', TS),
    ("non-default salt", "s3cr3t-key", "remember-me.cookie", '{"user": "dana", "remember": true}', TS),
    ("non-ASCII key", "clé-sécrète-🔑-ключ", "django.core.signing", '{"user":7}', TS),
    ("non-ASCII salt and payload", "k", "sel-é", '{"name": "Zoë 😀", "city": "Zürich"}', TS),
    ("empty salt falls back to the signer class name", "s3cr3t-key", "", '{"a": 1}', TS),
    ("key longer than the hash block", "x" * 100, "django.core.signing", "[1, 2, 3]", TS),
    ("top-level string", "s3cr3t-key", "django.core.signing", '"hello"', TS),
    ("top-level number", "s3cr3t-key", "django.core.signing", "42", TS),
    ("null", "s3cr3t-key", "django.core.signing", "null", TS),
    ("empty object", "s3cr3t-key", "django.core.signing", "{}", TS),
    ("timestamp zero", "s3cr3t-key", "django.core.signing", '{"t": 0}', 0),
    ("negative timestamp", "s3cr3t-key", "django.core.signing", '{"t": -1}', -86400),
    ("large timestamp", "s3cr3t-key", "django.core.signing", '{"t": 1}', 4102444800),
    (
        "Python float formatting",
        "s3cr3t-key",
        "django.core.signing",
        "[1.0, 0.1, -0.0, 1e16, 1e15, 1.5e-5, 0.0001, 1e2, 3.14159, 1E400, -1e400, 2.5e-320,"
        " 123456789012345680000.0, 1.7976931348623157e308, 5e-324, 0.000123, 1e22]",
        TS,
    ),
    ("NaN", "s3cr3t-key", "django.core.signing", "[NaN, Infinity, -Infinity]", TS),
    (
        "big integers and minus zero",
        "s3cr3t-key",
        "django.core.signing",
        "[18446744073709551616, -9007199254740993, -0, 0]",
        TS,
    ),
    (
        "key order, numeric keys and duplicates",
        "s3cr3t-key",
        "django.core.signing",
        '{"b": 1, "1": 2, "a": {"z": [], "y": {}}, "b": 3, "10": 4, "2": 5}',
        TS,
    ),
    (
        "string escapes",
        "s3cr3t-key",
        "django.core.signing",
        r'["quote \" backslash \\ slash \/ tab \t nl \n cr \r bs \b ff \f", "\u0000\u001f\u007f\u0080",'
        r' "</script><img src=x>", "😀 \ud800 lone", "é ß ✓"]',
        TS,
    ),
    (
        "whitespace everywhere",
        "s3cr3t-key",
        "django.core.signing",
        ' \n\t{ "a" :\r\n [ 1 , true , false , null ] }\n ',
        TS,
    ),
]

LOADS_KEY = "s3cr3t-key"


def dumps_vector(name, key, salt, text, ts):
    obj = json.loads(text)
    now = ts + 0.75  # a fractional time.time(), to check the truncation
    with mock.patch("time.time", return_value=now):
        token = signing.dumps(obj, key=key, salt=salt)
    assert signing.loads(token, key=key, salt=salt) is not None or obj is None
    return {
        "name": name,
        "key": key,
        "salt": salt,
        "json": text,
        "time": now,
        "timestamp": int(now),
        "serialized": json.dumps(obj, separators=(",", ":")),
        "token": token,
    }


def loads_vector(name, token, key, salt):
    try:
        value = signing.loads(token, key=key, salt=salt)
        result = {"valid": True, "payload": json.dumps(value, separators=(",", ":"))}
    except signing.BadSignature as exc:
        result = {"valid": False, "error": type(exc).__name__}
    return {"name": name, "token": token, "key": key, "salt": salt, **result}


def main() -> None:
    dumps = [dumps_vector(*case) for case in DUMPS]
    with mock.patch("time.time", return_value=TS):
        compressed = signing.dumps({"items": ["abc"] * 40}, key=LOADS_KEY, compress=True)
        plain = signing.dumps({"user": 42, "admin": False}, key=LOADS_KEY, salt="lab.salt")
    assert compressed.startswith(".")
    head, ts, sig = plain.rsplit(":", 2)
    loads = [
        loads_vector("valid", plain, LOADS_KEY, "lab.salt"),
        loads_vector("wrong key", plain, "other-key", "lab.salt"),
        loads_vector("wrong salt", plain, LOADS_KEY, "django.core.signing"),
        loads_vector("tampered payload", f"{head[:-1]}x:{ts}:{sig}", LOADS_KEY, "lab.salt"),
        loads_vector("compressed", compressed, LOADS_KEY, "django.core.signing"),
    ]
    OUT.write_text(
        json.dumps(
            {
                "generator": "tests/fixtures/django_signing_vectors.py",
                "django": django.get_version(),
                "python": sys.version.split()[0],
                "dumps": dumps,
                "loads": loads,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"Wrote {len(dumps)} dumps and {len(loads)} loads vectors to {OUT}")


if __name__ == "__main__":
    main()
