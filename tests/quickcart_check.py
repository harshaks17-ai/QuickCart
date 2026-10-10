"""Add checks for the QuickCart fixes: icons, history, persistence, stars, camera."""
from __future__ import annotations

import sys
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
fails: list[str] = []


def check(label, ok, extra=""):
    print(("PASS  " if ok else "FAIL  ") + label + (("  " + str(extra)) if extra else ""))
    if not ok:
        fails.append(label)


def get(path):
    req = urllib.request.Request(BASE + path)
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except Exception as e:
        return getattr(e, "code", 0), str(e)


print("=== pages exist ===")
for path in ("/", "/login.html", "/login-password.html", "/signup.html", "/staff.html", "/admin.html",
             "/logos/DM.jpg", "/icons/icon-192.png"):
    st, body = get(path)
    check(f"{path} loads", st == 200, st)

print("\n=== naming ===")
st, home = get("/")
check("product renamed to QuickCart", "QuickCart" in home and "Scan2Go" not in home)
check("splash says QuickCart", 'class="sw-b">Cart<' in home)
st, man = get("/manifest.webmanifest")
check("manifest renamed", "QuickCart" in man and "Scan2Go" not in man)

print("\n=== step labels removed ===")
for path in ("/", "/login.html"):
    st, body = get(path)
    check(f"{path} has no 'Step X of 3'", "Step 1 of 3" not in body and "Step 2 of 3" not in body and "Step 3 of 3" not in body)

print("\n=== login options open their own pages ===")
st, home = get("/")
check("password link to its own page", 'href="/login-password.html"' in home)
check("signup link to its own page", 'href="/signup.html"' in home)
check("google button", 'id="btnGoogle"' in home)
check("apple button", 'id="btnApple"' in home)
check("otp button", 'id="btnOtpSend"' in home)
st, lp = get("/login-password.html")
check("password page has a form", 'id="pwForm"' in lp)
st, su = get("/signup.html")
check("signup page has a form", 'id="suForm"' in su)
check("signup has a strength meter", 'id="pwBar"' in su)

print("\n=== feedback is stars, not boxes ===")
st, home = get("/")
check("rating row exists", 'id="fbRating"' in home)
check("rating row uses the star class", 'class="rating-row"' in home)
st, core = get("/js/core.js")
check("star icon defined", "star:" in core)
check("star icon is a filled path", "fill=\"currentColor\"" in core)
check("brand tile generator present", "S.emblem" in core)
check("emblem draws a monogram", "font-size=\\\"24\\\"" in core or 'font-size="24"' in core)

print("\n=== scanner robustness ===")
st, appjs = get("/js/app.js")
check("camera waits for a sized container", "clientWidth" in appjs)
check("camera handles permission denial", "NotAllowed" in appjs)
check("camera handles missing device", "NotFound" in appjs)
check("camera handles insecure context", "https" in appjs)
check("camera retries after tab focus", "visibilitychange" in appjs)
check("reticle painted before camera start", "paintReticle" in appjs.split("async function startCamera")[1][:900])
st, appcss = get("/css/app.css")
check("reticle driven by css variables", "--qr-w" in appcss and "--qr-top" in appcss)
check("camera element sized by the app", ".cam-mount video" in appcss)

print("\n=== back navigation ===")
check("history entries pushed per view", "history.pushState" in appjs)
check("popstate handled", "popstate" in appjs)
check("goBack used for header buttons", appjs.count("goBack") >= 4)

print("\n=== location persistence ===")
st, core = get("/js/core.js")
check("branch stored in session", "s2g.branch" in core)
check("restore on launch", "restoreLocation" in appjs)

print("\n=== store data ===")
import json  # noqa: E402

st, raw = get("/api/cities")
check("cities endpoint", st == 200)
data = json.loads(raw)
check("24 cities", len(data) == 24, len(data))
check("96 locations", sum(c["branch_count"] for c in data) == 96, sum(c["branch_count"] for c in data))
blr = next((c for c in data if c["name"] == "Bengaluru"), None)
check("Bengaluru has many stores", blr and blr["store_count"] >= 7, blr and blr["store_count"])
logos = [s for c in data for s in c["stores"] if s.get("logo_url")]
check("some brands carry a real mark", len(logos) >= 3, len(logos))
all_stores = {s["name"]: s for c in data for s in c["stores"]}
check("DMart Gandhinagar present",
      any(b["code"] == "DM-AHM-01" for b in all_stores["DMart"]["branches"]))
check("real mall names used",
      any("Garuda Mall" in b["address"] for b in all_stores["Big Bazaar"]["branches"]))

print("\n=== RESULT ===")
if fails:
    print(f"{len(fails)} FAILURES")
    for f in fails:
        print("  -", f)
    sys.exit(1)
print("ALL CHECKS PASSED")