"""Apply the QuickCart rename, drop the step labels, point login options at their own pages."""
from __future__ import annotations

import pathlib
import re

WEB = pathlib.Path(__file__).resolve().parents[1] / "web"


def patch_index() -> None:
    p = WEB / "index.html"
    s = p.read_text(encoding="utf-8")

    s = s.replace("Scan2Go &middot; Scan, pay, walk out", "QuickCart &middot; scan, pay, walk out")
    s = s.replace(
        '<h1 class="splash-word"><span class="sw-a">Scan</span><span class="sw-b">2Go</span></h1>',
        '<h1 class="splash-word"><span class="sw-a">Quick</span><span class="sw-b">Cart</span></h1>',
    )
    s = s.replace(
        "<p class=\"splash-line\">Self checkout for India's supermarkets</p>",
        "<p class=\"splash-line\">Scan your basket &middot; pay in seconds &middot; walk straight out</p>",
    )
    s = re.sub(r'\s*<span class="label">Step \d of 3</span>', "", s)

    s = s.replace(
        '''            <details class="pw-details">
              <summary>Sign in with password</summary>''',
        '''            <a class="btn btn-ink btn-block" href="/login-password.html" id="linkPassword">
              <span>Sign in with a password</span>
            </a>

            <details class="pw-details" hidden>
              <summary>Sign in with password</summary>''',
    )
    s = s.replace(
        '''            <details class="pw-details">
              <summary>Create an account with a password</summary>''',
        '''            <a class="btn btn-ghost btn-block" href="/signup.html" id="linkSignup">
              <span>Create an account</span>
            </a>

            <details class="pw-details" hidden>
              <summary>Create an account with a password</summary>''',
    )
    p.write_text(s, encoding="utf-8")
    steps = sum(s.count(f"Step {i} of 3") for i in (1, 2, 3))
    print("index.html: step labels left =", steps, "| QuickCart =", "QuickCart" in s)


def patch_brandings() -> None:
    for name in ("staff.html", "admin.html"):
        q = WEB / name
        t = q.read_text(encoding="utf-8")
        t = t.replace("Scan2Go &middot; Store Console", "QuickCart &middot; store console")
        t = t.replace("Scan2Go &middot; Admin Console", "QuickCart &middot; admin console")
        t = t.replace('<span class="brand-name">Scan2Go</span>', '<span class="brand-name">QuickCart</span>')
        t = t.replace("Scan2Go branch operations", "QuickCart branch operations")
        t = t.replace("Every store, branch and rupee", "Every store, branch and rupee")
        q.write_text(t, encoding="utf-8")

    m = WEB / "manifest.webmanifest"
    w = m.read_text(encoding="utf-8")
    w = w.replace('"name": "Scan2Go - Scan, pay, walk out"', '"name": "QuickCart - scan, pay, walk out"')
    w = w.replace('"short_name": "Scan2Go"', '"short_name": "QuickCart"')
    w = w.replace("Scan2Go stores", "QuickCart stores")
    m.write_text(w, encoding="utf-8")

    s = WEB / "sw.js"
    v = s.read_text(encoding="utf-8")
    v = v.replace(
        '"/", "/index.html", "/staff.html", "/admin.html", "/barcodes.html",',
        '"/", "/index.html", "/login.html", "/login-password.html", "/signup.html",'
        ' "/staff.html", "/admin.html", "/barcodes.html",',
    )
    v = v.replace("Scan2Go service worker", "QuickCart service worker")
    s.write_text(v, encoding="utf-8")
    print("staff/admin/manifest/sw rebranded")


if __name__ == "__main__":
    patch_index()
    patch_brandings()