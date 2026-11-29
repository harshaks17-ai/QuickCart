/* Phone-realistic end-to-end check of every bug reported against the MVP.
   Runs against the same origin a phone would, at 393x873 with touch, using the
   real sign-in forms rather than injected tokens. */
const puppeteer = require("puppeteer");
const BASE = process.env.BASE || "http://127.0.0.1:8000";
const PW = "scan2go123";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const problems = [];
const notes = [];

function ok(label, pass, detail) {
  console.log("  " + (pass ? "PASS " : "FAIL ") + label + (detail ? "  " + detail : ""));
  if (!pass) problems.push(label + (detail ? " :: " + detail : ""));
}

async function newPhone(browser) {
  const page = await browser.newPage();
  await page.setViewport({ width: 393, height: 873, isMobile: true, hasTouch: true });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e && e.message)));
  page.on("console", (m) => { if (m.type() === "error") errors.push("console: " + m.text()); });
  page.errors = errors;
  return page;
}

/* Type into the shared password page exactly as a person would, then submit.
   A successful sign-in navigates away, which destroys the page's execution
   context; the click is therefore fired inside a promise race so a redirect
   mid-submit is treated as success rather than crashing the harness. */
async function signIn(page, identifier) {
  await page.goto(BASE + "/login-password.html", { waitUntil: "networkidle2" });
  await sleep(700);
  await page.evaluate((v) => {
    document.querySelector("#pwId").value = v.id;
    document.querySelector("#pwPw").value = v.pw;
    document.querySelector("#pwGo").click();
  }, { id: identifier, pw: PW }).catch(() => { /* navigated away mid-submit */ });

  // wait for the redirect rather than guessing a delay
  await page.waitForFunction(
    () => location.pathname !== "/login-password.html",
    { timeout: 25000 }
  ).catch(() => {});
  await sleep(1200);
}

async function activeView(page) {
  return page.evaluate(() => (document.querySelector(".view.active") || {}).id || null);
}

async function main() {
  console.log("=== 1. asset freshness (the stale-build deadlock) ===");
  {
    const browser = await puppeteer.launch({ headless: "new", args: ["--no-sandbox"] });
    const page = await newPhone(browser);
    // land on the origin first: a fetch() with a relative path is invalid on
    // about:blank, which is where a fresh page object starts
    await page.goto(BASE + "/", { waitUntil: "networkidle2" });
    for (const p of ["/sw.js", "/js/app.js", "/css/app.css", "/index.html"]) {
      const res = await page.evaluate(async (u) => {
        const r = await fetch(u, { cache: "no-store" });
        return { cc: r.headers.get("cache-control") || "" };
      }, p);
      const wantNoStore = p === "/sw.js";
      const good = wantNoStore
        ? /no-store/.test(res.cc)
        : /no-cache|max-age=0/.test(res.cc);
      ok(p + " has " + (wantNoStore ? "no-store" : "must-revalidate"), good, "got \"" + res.cc + "\"");
    }
    const reg = await page.evaluate(async () => {
      const r = await navigator.serviceWorker.register("/sw.js", { updateViaCache: "none" });
      return { scope: r.scope, viaCache: "none requested" };
    });
    ok("service worker registers", !!reg.scope, reg.scope);
    await browser.close();
  }

  console.log("\n=== 2. staff and admin can actually sign in ===");
  for (const [label, email, expectPath, expectRole] of [
    ["store", "store@scan2go.test", "/staff.html", "store"],
    ["admin", "admin@scan2go.test", "/admin.html", "admin"],
  ]) {
    const browser = await puppeteer.launch({ headless: "new", args: ["--no-sandbox"] });
    const page = await newPhone(browser);
    await signIn(page, email);
    const st = await page.evaluate(() => ({
      path: location.pathname,
      role: (JSON.parse(localStorage.getItem("s2g.user") || "null") || {}).role || null,
      gateHidden: document.querySelector("#gate") ? document.querySelector("#gate").hidden : null,
      appOpen: document.querySelector("#app") ? !document.querySelector("#app").hidden : null,
      err: (document.querySelector("#gErr, #pwErr") || {}).textContent || "",
    }));
    ok(label + " lands on " + expectPath, st.path === expectPath, "at " + st.path + (st.err ? " err=" + st.err : ""));
    ok(label + " console opens", st.appOpen === true, "appOpen=" + st.appOpen);
    ok(label + " role is " + expectRole, st.role === expectRole, "role=" + st.role);
    if (page.errors.length) ok(label + " no page errors", false, page.errors.join(" | "));
    await browser.close();
  }

  console.log("\n=== 3. a signed-in customer is not bounced off the sign-in page ===");
  {
    const browser = await puppeteer.launch({ headless: "new", args: ["--no-sandbox"] });
    const page = await newPhone(browser);
    await signIn(page, "customer@scan2go.test");
    const home = await page.evaluate(() => location.pathname);
    ok("customer reaches customer app", home === "/", "at " + home);

    // now try to switch role: this used to throw them straight back to "/"
    await page.goto(BASE + "/login-password.html", { waitUntil: "networkidle2" });
    await sleep(1500);
    const stayed = await page.evaluate(() => location.pathname);
    ok("customer can open /login-password.html to switch role", stayed === "/login-password.html", "at " + stayed);

    // and a staff password typed there now works
    await page.evaluate((pw) => {
      document.querySelector("#pwId").value = "store@scan2go.test";
      document.querySelector("#pwPw").value = pw;
      document.querySelector("#pwGo").click();
    }, PW);
    await sleep(2600);
    const after = await page.evaluate(() => ({ path: location.pathname, role: (JSON.parse(localStorage.getItem("s2g.user") || "null") || {}).role }));
    ok("switching to a store account works", after.path === "/staff.html" && after.role === "store", JSON.stringify(after));
    await browser.close();
  }

  console.log("\n=== 4. the console refuses the wrong role ===");
  for (const [label, email, path, shouldOpen] of [
    ["customer token on /staff.html", "customer@scan2go.test", "/staff.html", false],
    ["store token on /admin.html", "store@scan2go.test", "/admin.html", false],
    ["admin token on /staff.html", "admin@scan2go.test", "/staff.html", false],
  ]) {
    const browser = await puppeteer.launch({ headless: "new", args: ["--no-sandbox"] });
    const page = await newPhone(browser);
    // seed a token for the wrong role by signing in on the right page first
    const seedPath = email.startsWith("customer") ? "/" : (email.startsWith("store") ? "/staff.html" : "/admin.html");
    await signIn(page, email);
    await page.goto(BASE + path, { waitUntil: "networkidle2" });
    await sleep(2200);
    const st = await page.evaluate(() => ({
      path: location.pathname,
      gateHidden: document.querySelector("#gate") ? document.querySelector("#gate").hidden : null,
      appOpen: document.querySelector("#app") ? !document.querySelector("#app").hidden : null,
    }));
    ok(label + " does not open the console", (st.appOpen === true) === shouldOpen, "appOpen=" + st.appOpen + " at " + st.path);
    await browser.close();
  }

  console.log("\n=== 5. the location preference survives a reopen ===");
  {
    const browser = await puppeteer.launch({ headless: "new", args: ["--no-sandbox"] });
    const page = await newPhone(browser);
    await signIn(page, "customer@scan2go.test");
    // boot plays a ~2.4s splash before any view activates, so wait for the
    // view rather than sampling immediately after sign-in
    await page.waitForSelector(".view.active", { timeout: 25000 });
    const first = await activeView(page);
    ok("first open asks for a city", first === "view-cities", "view=" + first);

    for (const sel of ["#cityGrid .city-card", "#storeList .store-row", "#branchList .branch-row"]) {
      await page.waitForSelector(sel, { timeout: 20000 });
      await page.evaluate((s) => { const n = document.querySelector(s); if (n) n.click(); }, sel);
      await sleep(1100);
    }
    await page.waitForSelector("#view-scan.active", { timeout: 25000 });
    const saved = await page.evaluate(() => !!JSON.parse(localStorage.getItem("s2g.branch") || "null"));
    ok("picking a branch stores the preference", saved, "stored=" + saved);

    // full restart, the way closing and reopening the app does: the picker
    // dashboard opens first, the saved branch is a one-tap Continue card
    await page.goto(BASE + "/", { waitUntil: "networkidle2" });
    await page.waitForSelector("#view-cities.active", { timeout: 25000 });
    // the card validates the saved branch against the catalogue after the
    // splash, so wait for it to appear instead of sampling eagerly
    const cardUp = page.waitForFunction(
      () => { const n = document.getElementById("resumeCard"); return n && !n.classList.contains("hidden"); },
      { timeout: 15000 }
    ).catch(() => false);
    const reopened = await activeView(page);
    ok("reopen lands on the picker, not inside last store", reopened === "view-cities", "view=" + reopened);
    await cardUp;

    const card = await page.evaluate(() => {
      const n = document.getElementById("resumeCard");
      return n ? { shown: !n.classList.contains("hidden"), branch: (document.getElementById("resumeBranch") || {}).textContent || "" } : null;
    });
    ok("reopen offers the saved location on the continue card", !!card && card.shown && !!card.branch,
      card ? "branch=" + card.branch : "no card");

    // one tap resumes exactly where the shopper left off
    await page.click("#resumeCard");
    await page.waitForSelector("#view-scan.active", { timeout: 25000 });
    ok("continue card opens the scanner", true);

    // a plain refresh behaves the same: picker first, card on top
    await page.reload({ waitUntil: "networkidle2" });
    await page.waitForSelector("#view-cities.active", { timeout: 25000 });
    await page.waitForFunction(
      () => { const n = document.getElementById("resumeCard"); return n && !n.classList.contains("hidden"); },
      { timeout: 15000 }
    ).catch(() => {});
    const refreshedCard = await page.evaluate(() => {
      const n = document.getElementById("resumeCard");
      return n ? !n.classList.contains("hidden") : false;
    });
    ok("refresh keeps the preference on the card", refreshedCard);

    if (page.errors.length) ok("no page errors during reopen", false, page.errors.join(" | "));
    await browser.close();
  }

  console.log("\n=== 6. a dead connection must not erase the preference ===");
  {
    const browser = await puppeteer.launch({ headless: "new", args: ["--no-sandbox"] });
    const page = await newPhone(browser);
    await signIn(page, "customer@scan2go.test");
    for (const sel of ["#cityGrid .city-card", "#storeList .store-row", "#branchList .branch-row"]) {
      await page.waitForSelector(sel, { timeout: 20000 });
      await page.evaluate((s) => { const n = document.querySelector(s); if (n) n.click(); }, sel);
      await sleep(1100);
    }
    await page.waitForSelector("#view-scan.active", { timeout: 25000 });

    // block the network and restart: this is the case that used to wipe it
    await page.setOfflineMode(true);
    await page.goto(BASE + "/", { waitUntil: "domcontentloaded" }).catch(() => {});
    await sleep(3000);
    await page.setOfflineMode(false);
    const offlineState = await page.evaluate(() => {
      const n = document.getElementById("resumeCard");
      return {
        stillSaved: !!JSON.parse(localStorage.getItem("s2g.branch") || "null"),
        cardShown: n ? !n.classList.contains("hidden") : false,
        view: (document.querySelector(".view.active") || {}).id,
      };
    });
    ok("preference survives a network failure at launch", offlineState.stillSaved, "stored=" + offlineState.stillSaved);
    ok("offline launch still offers the continue card", offlineState.cardShown, "view=" + offlineState.view);
    await browser.close();
  }

  console.log("\n=== 7. the cities screen has no back-to-profile trap ===");
  {
    const browser = await puppeteer.launch({ headless: "new", args: ["--no-sandbox"] });
    const page = await newPhone(browser);
    await signIn(page, "customer@scan2go.test");
    await page.waitForSelector(".view.active", { timeout: 25000 });
    const view = await activeView(page);
    const backHidden = await page.evaluate(() => {
      const b = document.querySelector("#btnBackTop");
      return b ? b.hidden : null;
    });
    ok("at the city root the back arrow is hidden", backHidden === true, "view=" + view + " backHidden=" + backHidden);
    ok("no leftover in-page back buttons", await page.evaluate(() => !document.querySelector("#ciBack, #stBack, #brBack, #coBack, #orBack, #pfBack")));
    await browser.close();
  }

  console.log("\n=== 8. the scanner camera starts and matches the frame ===");
  {
    const browser = await puppeteer.launch({
      headless: "new",
      args: ["--no-sandbox", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
    });
    const page = await newPhone(browser);
    await page.goto(BASE + "/", { waitUntil: "networkidle2" });
    await signIn(page, "customer@scan2go.test");
    for (const sel of ["#cityGrid .city-card", "#storeList .store-row", "#branchList .branch-row"]) {
      await page.waitForSelector(sel, { timeout: 20000 });
      await page.evaluate((s) => { const n = document.querySelector(s); if (n) n.click(); }, sel);
      await sleep(1100);
    }
    await page.waitForSelector("#view-scan.active", { timeout: 25000 });
    await sleep(6000);

    const cam = await page.evaluate(() => {
      const v = document.querySelector("#camMount video");
      const m = document.querySelector("#camMount");
      const f = document.querySelector("#scanFrame");
      if (!v || !m || !f) return null;
      return {
        playing: !v.paused && v.readyState >= 2,
        streamAspect: v.videoWidth && v.videoHeight ? v.videoWidth / v.videoHeight : 0,
        mountAspect: m.clientWidth && m.clientHeight ? m.clientWidth / m.clientHeight : 0,
        frameAspect: f.clientWidth && f.clientHeight ? f.clientWidth / f.clientHeight : 0,
        off: Math.abs((m.clientWidth && m.clientHeight ? m.clientWidth / m.clientHeight : 0) - (v.videoWidth && v.videoHeight ? v.videoWidth / v.videoHeight : 0)),
      };
    });
    ok("camera is live", !!(cam && cam.playing), cam ? "playing=" + cam.playing : "no video element");
    if (cam && cam.streamAspect) {
      ok("viewport aspect tracks the real stream", cam.off < 0.05,
        "stream=" + cam.streamAspect.toFixed(3) + " mount=" + cam.mountAspect.toFixed(3) + " off=" + cam.off.toFixed(3));
    }
    await browser.close();
  }

  console.log("\n=== 9. no runtime errors on the main screens ===");
  {
    const browser = await puppeteer.launch({ headless: "new", args: ["--no-sandbox"] });
    const page = await newPhone(browser);
    await signIn(page, "customer@scan2go.test");
    for (const sel of ["#cityGrid .city-card", "#storeList .store-row", "#branchList .branch-row"]) {
      await page.waitForSelector(sel, { timeout: 20000 });
      await page.evaluate((s) => { const n = document.querySelector(s); if (n) n.click(); }, sel);
      await sleep(1000);
    }
    for (const [label, fn] of [
      ["profile", () => document.querySelector("#btnProfile").click()],
      ["orders", () => document.querySelector("#btnOrders").click()],
      ["scan", () => document.querySelector("#btnBackTop") && document.querySelector("#btnBackTop").click()],
    ]) {
      await page.evaluate(fn).catch(() => {});
      await sleep(1400);
      notes.push(label + " -> " + (await activeView(page)));
    }
    ok("no runtime errors across screens", page.errors.length === 0, page.errors.join(" | "));
    await browser.close();
  }

  console.log("\n" + (problems.length ? "PROBLEMS (" + problems.length + "):\n  " + problems.join("\n  ") : "ALL CHECKS PASSED"));
  if (notes.length) console.log("notes:\n  " + notes.join("\n  "));
  process.exit(problems.length ? 1 : 0);
}

main().catch((e) => { console.error("harness crashed:", e); process.exit(2); });
