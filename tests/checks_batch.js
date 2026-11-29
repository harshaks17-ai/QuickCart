/* Checks for this batch's new features, end to end on a live server:
   1. splash: full intro on first visit, quick static on repeat, tap replays
   2. admin creator: brand + logo upload + branch logins -> supermarket live
   3. the uploaded logo surfaces on the customer side
   4. store console: offers panel renders + offer created through the UI
   5. admin feedback shows who said it */
const puppeteer = require("puppeteer");
const fs = require("fs");
const path = require("path");
const BASE = process.env.BASE || "http://127.0.0.1:8000";
const PW = "scan2go123";
const SHOTS = path.join(__dirname, "..", "shots");
const problems = [];

function ok(label, pass, detail) {
  console.log("  " + (pass ? "PASS " : "FAIL ") + label + (detail ? "  " + detail : ""));
  if (!pass) problems.push(label + (detail ? " :: " + detail : ""));
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const browser = await puppeteer.launch({ headless: "new", args: ["--no-sandbox"] });

  /* ------------------------------------------------------------- splash */
  console.log("=== splash: first visit plays the full intro ===");
  {
    const page = await browser.newPage();
    await page.setViewport({ width: 393, height: 873, isMobile: true, hasTouch: true });
    await page.goto(BASE + "/", { waitUntil: "networkidle2" });
    await page.evaluate(() => localStorage.clear());
    await page.goto(BASE + "/", { waitUntil: "domcontentloaded" });
    await sleep(150);
    const first = await page.evaluate(() => {
      const s = document.querySelector("#splash");
      return { seen: s.classList.contains("seen"), mark: !!s.querySelector(".splash-mark svg .sring") };
    });
    ok("first visit runs the full intro (not .seen)", first.seen === false, "seen=" + first.seen);
    ok("intro draws the new mark (ring + bars)", first.mark);

    await sleep(1050);
    await page.screenshot({ path: path.join(SHOTS, "20-splash-intro.png") });
    const mid = await page.evaluate(() => document.querySelector("#splash").classList.contains("done"));
    ok("intro still playing at 1.2s", mid === false);

    const t0 = Date.now();
    await page.waitForFunction(
      () => document.querySelector("#splash").classList.contains("done"),
      { timeout: 7000 }
    );
    const key = await page.evaluate(() => localStorage.getItem("qc-intro-seen"));
    ok("intro marks qc-intro-seen", key === "1", "at " + (Date.now() - t0) + "ms");
    await sleep(800);
    const gone = await page.evaluate(() => document.querySelector("#splash").style.display);
    ok("intro leaves the layout after fading", gone === "none", "display=" + gone);

    console.log("\n=== splash: repeat visit is quick ===");
    const t1 = Date.now();
    await page.goto(BASE + "/", { waitUntil: "domcontentloaded" });
    const seen = await page.evaluate(() => document.querySelector("#splash").classList.contains("seen"));
    ok("repeat visit starts already .seen", seen === true);
    await page.waitForFunction(
      () => document.querySelector("#splash").classList.contains("done"),
      { timeout: 5000 }
    );
    const quickMs = Date.now() - t1;
    ok("repeat splash finishes well inside the intro length", quickMs < 3200, quickMs + "ms");
    await page.screenshot({ path: path.join(SHOTS, "21-splash-seen.png") });

    console.log("\n=== splash: tapping the logo replays the intro ===");
    /* reload, then tap while the quick splash is still on screen (it fades
       out ~1.5s after load, so the tap has to land inside that window) */
    await page.goto(BASE + "/", { waitUntil: "domcontentloaded" });
    await sleep(250);
    await Promise.all([
      page.waitForNavigation({ waitUntil: "domcontentloaded" }),
      page.click(".splash-mark"),
    ]);
    /* keep enough of the new page alive to see the intro state */
    await sleep(200);
    await page.screenshot({ path: path.join(SHOTS, "21b-splash-replay.png") });
    const replay = await page.evaluate(() => ({
      seen: document.querySelector("#splash").classList.contains("seen"),
      key: localStorage.getItem("qc-intro-seen"),
    }));
    ok("replay shows the full intro again (not .seen)", replay.seen === false, JSON.stringify(replay));
    await page.close();
  }

  /* -------------------------------------------------- admin: creator flow */
  console.log("\n=== admin creator: brand + logo + branch logins ===");
  {
    const page = await browser.newPage();
    await page.setViewport({ width: 1400, height: 900 });
    const errs = [];
    page.on("pageerror", (e) => errs.push(String(e && e.message)));
    await page.goto(BASE + "/admin.html", { waitUntil: "networkidle2" });
    await page.evaluate((pw) => {
      document.querySelector("#gId").value = "9000000001";
      document.querySelector("#gPw").value = pw;
      document.querySelector("#gGo").click();
    }, PW);
    await page.waitForFunction(() => !document.querySelector("#app").hidden, { timeout: 20000 });
    ok("admin signs in", true);

    await page.evaluate(() => document.querySelector('[data-nav="creator"]').click());
    await sleep(400);

    await page.evaluate(() => {
      document.querySelector("#crName").value = "FreshMart QA";
      document.querySelector("#crName").dispatchEvent(new Event("input", { bubbles: true }));
      document.querySelector("#crTag").value = "Fresh every hour";
      document.querySelector("#crEmblem").value = "basket";
      document.querySelector("#crEmblem").dispatchEvent(new Event("change", { bubbles: true }));
      const row = document.querySelector("#branchRows .branch-row");
      row.querySelector(".brName").value = "FreshMart Gandhinagar";
      row.querySelector(".brName").dispatchEvent(new Event("input", { bubbles: true }));
      row.querySelector(".brCity").value = "Ahmedabad";
      document.querySelector("#crOwner").value = "Meera Rao";
      document.querySelector("#crPhone").value = "9120000001";
      document.querySelector("#crPass").value = "strongpass1";
    });
    // auto-code should have derived from the name
    const auto = await page.evaluate(() => document.querySelector("#crCode").value);
    ok("short code auto-derived from the name", auto.length >= 2, "code=" + auto);

    const input = await page.$("#crLogo");
    await input.uploadFile(path.join(__dirname, "fixture-logo.png"));
    await page.waitForFunction(
      () => (document.querySelector("#logoState").textContent || "").indexOf("uploaded") !== -1,
      { timeout: 15000 }
    );
    const previewHasImg = await page.evaluate(() => !!document.querySelector("#logoPreview img"));
    ok("uploaded logo previews in the tile", previewHasImg);

    // a second branch, staffed: gets its own login
    await page.evaluate(() => document.querySelector("#brAdd").click());
    await sleep(250);
    await page.evaluate(() => {
      const rows = document.querySelectorAll("#branchRows .branch-row");
      const b2 = rows[1];
      b2.querySelector(".brName").value = "FreshMart Satellite";
      b2.querySelector(".brName").dispatchEvent(new Event("input", { bubbles: true }));
      b2.querySelector(".brCode").value = "FM2-AHM-02";
      b2.querySelector(".brCity").value = "Ahmedabad";
      b2.querySelector(".brPhone").value = "9120000002";
    });

    await page.screenshot({ path: path.join(SHOTS, "22-admin-creator.png") });
    await page.evaluate(() => document.querySelector("#crGo").click());
    await page.waitForFunction(
      () => !document.querySelector("#crResult").classList.contains("hidden"),
      { timeout: 20000 }
    );
    const result = await page.evaluate(() => ({
      logins: document.querySelectorAll("#crLogins tbody tr").length,
    }));
    ok("supermarket created with 2 logins", result.logins === 2, "rows=" + result.logins);

    const created = await page.evaluate(async () => {
      const r = await fetch("/api/admin/stores", {
        headers: { Authorization: "Bearer " + localStorage.getItem("s2g.access") },
      });
      const stores = await r.json();
      const fm = stores.find((s) => s.name === "FreshMart QA");
      return fm ? { code: fm.code, logo: fm.logo_url, branches: fm.branches.length } : null;
    });
    ok("API shows the new supermarket with its uploaded logo",
      !!(created && created.logo && created.branches === 2), JSON.stringify(created));
    if (errs.length) problems.push("admin console page errors: " + errs.join(" | "));
    await page.close();
  }

  /* --------------------------------------------- customer sees the brand */
  console.log("\n=== customer: uploaded logo on the store card ===");
  {
    const page = await browser.newPage();
    await page.setViewport({ width: 393, height: 873, isMobile: true, hasTouch: true });
    await page.goto(BASE + "/", { waitUntil: "networkidle2" });
    const real = await page.evaluate(async (pw) => {
      const r = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ identifier: "customer@scan2go.test", password: pw }),
      });
      return r.json();
    }, PW);
    await page.evaluate((t) => {
      localStorage.clear();
      localStorage.setItem("s2g.access", t.access_token);
      localStorage.setItem("s2g.refresh", t.refresh_token);
      localStorage.setItem("s2g.user", JSON.stringify(t.user));
    }, real);

    await page.goto(BASE + "/", { waitUntil: "networkidle2" });
    await page.waitForFunction(
      () => document.querySelector("#splash").style.display === "none",
      { timeout: 9000 }
    );
    await page.waitForSelector("#cityGrid .city-card", { timeout: 20000 });
    await page.evaluate(() => document.querySelector("#cityGrid .city-card").click());
    await page.waitForSelector("#storeList .store-row", { timeout: 20000 });
    const card = await page.evaluate(() => {
      const rows = [...document.querySelectorAll("#storeList .store-row")];
      const dm = rows.find((n) => n.textContent.includes("DMart"));
      if (!dm) return null;
      const img = dm.querySelector("img");
      return { hasLogo: !!img, src: img ? img.getAttribute("src") : null };
    });
    ok("DMart card shows the uploaded logo image", !!(card && card.hasLogo), card && card.src);
    await page.close();
  }

  /* -------------------------------------------------- staff console views */
  console.log("\n=== staff console: offers panel + UI offer creation ===");
  {
    const page = await browser.newPage();
    await page.setViewport({ width: 1400, height: 900 });
    const errs = [];
    page.on("pageerror", (e) => errs.push(String(e && e.message)));
    await page.goto(BASE + "/staff.html", { waitUntil: "networkidle2" });
    await page.evaluate((pw) => {
      document.querySelector("#gId").value = "store@scan2go.test";
      document.querySelector("#gPw").value = pw;
      document.querySelector("#gGo").click();
    }, PW);
    await page.waitForFunction(() => !document.querySelector("#app").hidden, { timeout: 20000 });
    await page.evaluate(() => document.querySelector('[data-nav="offers"]').click());
    await sleep(1000);
    const offers = await page.evaluate(() => ({
      picker: !!document.querySelector("#ofPicker"),
      rows: document.querySelectorAll("#oTable tbody tr").length,
      typeFields: !!document.querySelector('[data-tfield="percent"]'),
      search: !!document.querySelector("#ofSearch"),
    }));
    ok("offers panel renders with picker, fields and table",
      offers.picker && offers.typeFields && offers.search, JSON.stringify(offers));
    ok("the branch's own offer is listed", offers.rows >= 1, "rows=" + offers.rows);
    await page.screenshot({ path: path.join(SHOTS, "23-staff-offers.png") });

    await page.evaluate(() => document.querySelector('[data-nav="inventory"]').click());
    await sleep(900);
    const inv = await page.evaluate(() => ({
      rows: document.querySelectorAll("#invTable tbody tr").length,
      addCard: !!document.querySelector("#npGo"),
      badge: (document.querySelector("#invCount") || {}).textContent || "",
    }));
    ok("inventory shows the shelf + add-product card", inv.addCard && inv.rows >= 5, inv.badge + " rows=" + inv.rows);
    await page.screenshot({ path: path.join(SHOTS, "24-staff-inventory.png") });

    // offer creation through the UI: search Amul, pick it, 8%, submit, +1 row
    await page.evaluate(() => document.querySelector('[data-nav="offers"]').click());
    await sleep(600);
    await page.evaluate(() => {
      document.querySelector("#ofSearch").value = "Amul";
      document.querySelector("#ofSearch").dispatchEvent(new Event("input", { bubbles: true }));
    });
    await sleep(500);
    await page.evaluate(() => {
      const pick = document.querySelector("#ofPicker button.icon-btn");
      if (pick) pick.click();
    });
    await sleep(400);
    const picked = await page.evaluate(() => !document.querySelector("#ofChips").classList.contains("hidden"));
    ok("picked item shows as a chip", picked === true);
    await page.evaluate(() => {
      document.querySelector("#ofName").value = "UI Check Offer";
      document.querySelector("#ofPct").value = "8";
      document.querySelector("#ofGo").click();
    });
    await sleep(1500);
    const after = await page.evaluate(() => ({
      rows: document.querySelectorAll("#oTable tbody tr").length,
      named: document.querySelector("#oTable").textContent.includes("UI Check Offer"),
    }));
    ok("staff can create an offer from the UI",
      after.named && after.rows === offers.rows + 1, "rows " + offers.rows + "->" + after.rows);
    if (errs.length) problems.push("staff console page errors: " + errs.join(" | "));
    await page.close();
  }

  /* ------------------------------------------------------- admin feedback */
  console.log("\n=== admin feedback: real entries with who sent them ===");
  {
    const page = await browser.newPage();
    await page.setViewport({ width: 1400, height: 900 });
    // customer files feedback through the API
    await page.goto(BASE + "/", { waitUntil: "networkidle2" });
    const status = await page.evaluate(async (pw) => {
      const r = await fetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ identifier: "customer@scan2go.test", password: pw }),
      });
      const t = await r.json();
      const res = await fetch("/api/feedback", {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: "Bearer " + t.access_token },
        body: JSON.stringify({ category: "store", rating: 5, message: "Batch check: scanner is quick." }),
      });
      return res.status;
    }, PW);
    ok("customer files feedback (API)", status === 201, String(status));

    await page.goto(BASE + "/admin.html", { waitUntil: "networkidle2" });
    await page.evaluate((pw) => {
      document.querySelector("#gId").value = "9000000001";
      document.querySelector("#gPw").value = pw;
      document.querySelector("#gGo").click();
    }, PW);
    await page.waitForFunction(() => !document.querySelector("#app").hidden, { timeout: 20000 });
    await page.evaluate(() => document.querySelector('[data-nav="feedback"]').click());
    await sleep(1100);
    const list = await page.evaluate(() => {
      const cards = [...document.querySelectorAll("#fbAdminList .card-glass")];
      const first = cards[0];
      const text = first ? first.textContent : "";
      return {
        count: cards.length,
        hasName: /Priya Sharma/.test(text),
        hasPhone: /9000000003/.test(text),
        hasMsg: /Batch check/.test(text),
      };
    });
    ok("feedback rows render", list.count >= 1, "rows=" + list.count);
    ok("rows show the customer's name and phone", list.hasName && list.hasPhone, JSON.stringify(list));
    await page.screenshot({ path: path.join(SHOTS, "25-admin-feedback.png") });
    await page.close();
  }

  await browser.close();
  if (problems.length) {
    console.log("\nPROBLEMS:");
    problems.forEach((p) => console.log(" - " + p));
    process.exit(1);
  }
  console.log("\nALL CHECKS PASSED");
})().catch((e) => { console.log("crashed:", e); process.exit(1); });
