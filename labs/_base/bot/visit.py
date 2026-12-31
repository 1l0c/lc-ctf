"""One bot visit, run as a child process of server.py (killed with its whole process group when
the hard timeout expires, so no browser outlives a visit).

Reads one JSON job on stdin, prints one JSON result line on stdout:

  job    = {"url": "http://host:port/path", "origin": "http://host:port",
            "routes": {"host:port": ["app", 8000], ...},
            "login": {"mode": "form"|"cookie"|"none", "path": "/login/", "fields": {...},
                      "submit": "css selector", "check_path": "/api/me", "check_status": 200,
                      "cookies": [{"name":..., "value":..., "httpOnly":..., "sameSite":...}]},
            "dwell_ms": 5000, "nav_timeout_ms": 10000}
  result = {"ok": bool, "reason": str, "status": int|null, "blocked": int, "forwarded": int,
            "timing": {...}, "debug": {...}}

`reason` is one of a few fixed strings: the lab shows it to participants, so it must never
carry page content (which a payload could use as an exfiltration channel).
"""
import json
import sys
import time

from playwright.sync_api import Error as PWError, sync_playwright

from proxy import OriginProxy

CHROMIUM_ARGS = [
    # Every request goes through the origin proxy, loopback included (Chromium bypasses the
    # proxy for loopback unless told not to).
    "--proxy-bypass-list=<-loopback>",
    # WebRTC would otherwise open UDP sockets directly, outside the proxy.
    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
    "--disable-dev-shm-usage",
    "--disable-gpu",
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-extensions",
    "--disable-sync",
    "--no-first-run",
    "--no-zygote",
    "--renderer-process-limit=2",
    # No popups or new windows at all (window.open, target=_blank, forms): each one is a
    # renderer, and a page opening 100 to 200 of them reached the 512 MB limit in testing.
    "--block-new-web-contents",
    "--js-flags=--max-old-space-size=96",
]


def main():
    job = json.loads(sys.stdin.read())
    # If a page exhausts the container's memory, the kernel must kill the browser, never the
    # API server: raise this process's (and so the browser's) OOM score to the maximum.
    # Raising it needs no privilege.
    try:
        with open("/proc/self/oom_score_adj", "w") as fh:
            fh.write("1000")
    except OSError:
        pass
    t0 = time.monotonic()
    timing = {}
    debug = {}
    result = {"ok": False, "reason": "browser error", "status": None}
    proxy = OriginProxy({k: tuple(v) for k, v in job["routes"].items()}).start()
    origin = job["origin"]
    nav_timeout = job.get("nav_timeout_ms", 10000)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                headless=True,
                proxy={"server": f"http://127.0.0.1:{proxy.port}"},
                args=CHROMIUM_ARGS,
                # See README ("Chromium sandbox"): the user-namespace sandbox cannot start in a
                # container without CAP_SYS_ADMIN / unconfined seccomp, so Playwright passes
                # --no-sandbox; the container is the isolation boundary.
                chromium_sandbox=False,
            )
            timing["launch_s"] = round(time.monotonic() - t0, 2)
            context = browser.new_context(accept_downloads=False, service_workers="block",
                                          java_script_enabled=True)
            context.set_default_timeout(nav_timeout)
            # No popups: each new window is a renderer, and 200 window.open() calls exhausted
            # 512 MB in testing. window.open returns null in every frame, and any window that
            # still opens (target=_blank links, forms) is closed at once.
            context.add_init_script("window.open = () => null;")
            page = context.new_page()
            context.on("page", lambda p: p.close() if p is not page else None)
            debug["console"] = []
            page.on("console", lambda m: debug["console"].append(m.text[:200]))

            login = job.get("login") or {"mode": "none"}
            t1 = time.monotonic()
            if not do_login(page, context, origin, login, debug):
                result["reason"] = "login failed"
                return finish(result, proxy, timing, debug, t0)
            timing["login_s"] = round(time.monotonic() - t1, 2)

            t2 = time.monotonic()
            try:
                resp = page.goto(job["url"], wait_until="load", timeout=nav_timeout)
                result["status"] = resp.status if resp else None
            except PWError as exc:
                debug["goto_error"] = str(exc).splitlines()[0][:300]
                result["reason"] = "page did not load"
                return finish(result, proxy, timing, debug, t0)
            # Let the page's scripts run (fetches, redirects, timers).
            page.wait_for_timeout(job.get("dwell_ms", 5000))
            timing["visit_s"] = round(time.monotonic() - t2, 2)
            result["ok"] = True
            result["reason"] = "visited" + (f" (HTTP {result['status']})"
                                            if result["status"] else "")
            browser.close()
    except PWError as exc:
        debug["error"] = str(exc).splitlines()[0][:300]
    return finish(result, proxy, timing, debug, t0)


def do_login(page, context, origin, login, debug):
    mode = login.get("mode", "none")
    if mode == "none":
        return True
    if mode == "cookie":
        cookies = []
        for c in login.get("cookies") or []:
            cookies.append({"name": c["name"], "value": c["value"], "url": origin + "/",
                            "httpOnly": bool(c.get("httpOnly", True)),
                            "sameSite": c.get("sameSite", "Lax")})
        context.add_cookies(cookies)
    elif mode == "form":
        try:
            page.goto(origin + login["path"], wait_until="load")
            for name, value in (login.get("fields") or {}).items():
                page.locator(f'[name="{name}"]').first.fill(str(value))
            page.locator(login.get("submit") or "[type=submit]").first.click()
            page.wait_for_load_state("load")
            try:
                page.wait_for_load_state("networkidle", timeout=3000)
            except PWError:
                pass
        except PWError as exc:
            debug["login_error"] = str(exc).splitlines()[0][:300]
            return False
    else:
        debug["login_error"] = f"unknown mode {mode}"
        return False
    check = login.get("check_path")
    if check:
        try:
            status = page.evaluate(
                "async (u) => (await fetch(u, {credentials: 'same-origin'})).status",
                origin + check)
        except PWError as exc:
            debug["login_error"] = str(exc).splitlines()[0][:300]
            return False
        debug["login_check_status"] = status
        return status == int(login.get("check_status", 200))
    return True


def finish(result, proxy, timing, debug, t0):
    timing["total_s"] = round(time.monotonic() - t0, 2)
    result.update(blocked=len(proxy.blocked), forwarded=proxy.forwarded, timing=timing,
                  debug={**debug, "blocked": proxy.blocked[:20]})
    proxy.stop()
    print(json.dumps(result), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
