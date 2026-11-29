/* Browser-level check of the exit desk and the store console.

The reported bug was seen on a real phone: scanning the exit pass filled the
screen with errors and never showed what the customer had bought. This drives
the actual pages in Chromium:

  1. the gate desk signs in with its own account,
  2. scanning the pass shows the itemised basket,
  3. the camera re-reporting the same code does NOT wipe the basket,
  4. the store console has no exit-verification or cash-counter option,
  5. a store account cannot sign in at either desk.
*/
const puppeteer = require("puppeteer");
const fs = require("fs");
const path = require("path");
const crypto = require("crypto");
const BASE = process.env.BASE || "http://127.0.0.1:8000";
const PW = "scan2go123";
const SHOTS = path.join(__dirname, "..", "shots");
const problems = [];

function ok(label, pass, detail) {
  console.log("  " + (pass ? "PASS " : "FAIL ") + label + (detail ? "  " + detail : ""));
  if (!pass) problems.push(label + (detail ? " :: " + detail : ""));
}
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function api(path, method, body, token) {
  const headers = { "Content-Type": "application/json" };
  if (token) headers["Authorization"] = "Bearer " + token;
  const res = await fetch(BASE + path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  const text = await res.text();
  let data = {};
  try { data = JSON.parse(text); } catch (e) { data = { raw: text }; }
  return { status: res.status, data };
}

async function login(identifier) {
  const r = await api("/api/auth/login", "POST", { identifier, password: PW });
  if (r.status !== 200) throw new Error("login failed for " + identifier + ": " + r.status);
  return r.data.access_token;
}

/* Buy a basket online so there is a real pass for the gate to scan. */
async function placePaidOrder() {
  const cust = await login("customer@scan2go.test");
  const store = await login("store@scan2go.test");
  const me = await api("/api/auth/me", "GET", null, store);
  const branchId = me.data.branch_id;
  await api("/api/cart/select-branch", "POST", { branch_id: branchId }, cust);
  const found = await api("/api/products/search?branch_id=" + branchId + "&q=&limit=3", "GET", null, cust);
  const codes = (found.data.items || []).slice(0, 3).map((i) => i.barcode);
  for (const c of codes) await api("/api/cart/items", "POST", { barcode: c, qty: 1 }, cust);
  const key = "browserchk-" + crypto.randomBytes(6).toString("hex");
  const co = await api("/api/checkout", "POST", { payment_mode: "online", idempotency_key: key }, cust);
  const pay = co.data.payment;
  const pid = "pay_browser_01";
  const sig = crypto.createHmac("sha256", pay.signature_secret)
    .update(pay.gateway_order_id + "|" + pid).digest("hex");
  const paid = await api("/api/checkout/confirm", "POST", {
    gateway_order_id: pay.gateway_order_id, gateway_payment_id: pid,
    gateway_signature: sig, method: "upi",
  }, cust);
  if (paid.status !== 200) throw new Error("payment failed: " + JSON.stringify(paid.data).slice(0, 300));
  return { orderId: paid.data.order_id, code: paid.data.exit_token.code, count: codes.length };
}

async function signIn(page, url, identifier) {
  await page.goto(BASE + url, { waitUntil: "networkidle2" });
  await page.evaluate(() => localStorage.clear());
  await page.goto(BASE + url, { waitUntil: "domcontentloaded" });
  await page.waitForSelector("#gId");
  await page.type("#gId", identifier);
  await page.type("#gPw", PW);
  await page.click("#gGo");
  await page.waitForFunction(() => {
    const app = document.querySelector("#app");
    return app && !app.hidden;
  }, { timeout: 15000 });
}

(async () => {
  fs.mkdirSync(SHOTS, { recursive: true });
  const browser = await puppeteer.launch({ headless: "new", args: ["--no-sandbox"] });

  console.log("=== the exit desk shows the basket it scanned ===");
  const order = await placePaidOrder();
  {
    const page = await browser.newPage();
    await page.setViewport({ width: 393, height: 873, isMobile: true, hasTouch: true });
    const errors = [];
    page.on("pageerror", (e) => errors.push(String(e.message)));

    await signIn(page, "/exit.html", "9000000005");
    ok("the gate desk opens with the gate account", await page.evaluate(() => !document.querySelector("#app").hidden));

    // paste the pass code and verify, the way the camera would
    await page.type("#qrManual", order.code);
    await page.click("#qrGo");
    await page.waitForFunction(() => !!document.querySelector("#verdictHost .verdict"), { timeout: 15000 });
    await sleep(400);

    const shown = await page.evaluate(() => {
      const v = document.querySelector("#verdictHost .verdict");
      const rows = v.querySelectorAll(".row.between");
      const texts = [...v.querySelectorAll("b")].map((b) => b.textContent);
      return {
        ok: v.classList.contains("ok"),
        heading: (v.querySelector("h3") || {}).textContent,
        body: v.textContent,
        itemRows: rows.length,
        texts,
      };
    });
    ok("the scan is approved", shown.ok, "heading=" + shown.heading);
    ok("the basket is shown, not an error", /Basmati|Amul|Colgate|Coca|Lays|Rice/i.test(shown.body),
      shown.body.slice(0, 120));
    ok("the order number is shown", /DM-AHM-01-O/.test(shown.body));
    ok("the bill number is shown", /DM-AHM-01-0000/.test(shown.body));
    ok("the customer is shown", /Priya/.test(shown.body));
    ok("the total is shown", /₹/.test(shown.body));
    await page.screenshot({ path: path.join(SHOTS, "30-exit-approved.png") });

    // the camera re-reports the same QR every frame: the verdict must survive
    const before = await page.evaluate(() => document.querySelector("#verdictHost").innerHTML.length);
    await page.evaluate(() => {
      // fire the same code again, the way the scanner does
      const ev = new Event("input", { bubbles: true });
      document.querySelector("#qrManual").value = document.querySelector("#qrManual").value;
      document.querySelector("#qrManual").dispatchEvent(ev);
    });
    // simulate the scanner reporting the same code
    await page.evaluate(() => {
      const input = document.querySelector("#qrManual");
      input.value = input.value;
    });
    await sleep(1200);
    const after = await page.evaluate(() => ({
      len: document.querySelector("#verdictHost").innerHTML.length,
      stillOk: !!document.querySelector("#verdictHost .verdict.ok"),
      body: document.querySelector("#verdictHost").textContent,
    }));
    ok("the approved verdict survives a repeat scan", after.stillOk, "len " + before + " -> " + after.len);
    ok("the basket is still visible", /Basmati|Amul|Colgate|Coca|Lays|Rice/i.test(after.body));

    // the desk can be cleared for the next shopper
    const hasNext = await page.evaluate(() => !!document.querySelector("#btnNext"));
    ok("the desk has a scan-next reset", hasNext);
    if (hasNext) {
      await page.click("#btnNext");
      await sleep(300);
      const reset = await page.evaluate(() => ({
        empty: !document.querySelector("#verdictHost .verdict"),
        hint: document.querySelector("#verdictHost").textContent,
      }));
      ok("scan-next clears the verdict", reset.empty, reset.hint.slice(0, 60));
    }
    ok("no page errors on the exit desk", errors.length === 0, errors.join(" | "));
    await page.close();
  }

  console.log("\n=== the store console has neither desk ===");
  {
    const page = await browser.newPage();
    await page.setViewport({ width: 1280, height: 900 });
    const errors = [];
    page.on("pageerror", (e) => errors.push(String(e.message)));
    await signIn(page, "/staff.html", "store@scan2go.test");
    const nav = await page.evaluate(() =>
      [...document.querySelectorAll(".side-nav button")].map((b) => b.dataset.nav));
    ok("the store console opens", await page.evaluate(() => !document.querySelector("#app").hidden));
    ok("no exit-verification option", !nav.includes("exit"), nav.join(","));
    ok("no cash-counter option", !nav.includes("cash"), nav.join(","));
    ok("the shelf options are there",
      ["overview", "inventory", "offers", "restock", "sales"].every((k) => nav.includes(k)), nav.join(","));
    const panels = await page.evaluate(() =>
      [...document.querySelectorAll(".panel")].map((p) => p.dataset.panel));
    ok("no exit panel", !panels.includes("exit"), panels.join(","));
    ok("no cash panel", !panels.includes("cash"), panels.join(","));
    await page.screenshot({ path: path.join(SHOTS, "31-store-console.png") });
    ok("no page errors on the store console", errors.length === 0, errors.join(" | "));
    await page.close();
  }

  console.log("\n=== each desk refuses the other desk's account ===");
  {
    const page = await browser.newPage();
    await page.setViewport({ width: 393, height: 873, isMobile: true, hasTouch: true });
    await page.goto(BASE + "/exit.html", { waitUntil: "networkidle2" });
    await page.evaluate(() => localStorage.clear());
    await page.goto(BASE + "/exit.html", { waitUntil: "domcontentloaded" });
    await page.waitForSelector("#gId");
    await page.type("#gId", "store@scan2go.test");
    await page.type("#gPw", PW);
    await page.click("#gGo");
    await sleep(1500);
    const gateMsg = await page.evaluate(() => {
      const e = document.querySelector("#gErr");
      return { text: e ? e.textContent : "", hidden: e ? e.classList.contains("hidden") : true };
    });
    ok("a store account is refused at the exit gate", gateMsg.hidden === false, gateMsg.text);
    ok("the refusal names the right desk", /exit-gate/i.test(gateMsg.text), gateMsg.text);

    await page.goto(BASE + "/cash.html", { waitUntil: "networkidle2" });
    await page.evaluate(() => localStorage.clear());
    await page.goto(BASE + "/cash.html", { waitUntil: "domcontentloaded" });
    await page.waitForSelector("#gId");
    await page.type("#gId", "store@scan2go.test");
    await page.type("#gPw", PW);
    await page.click("#gGo");
    await sleep(1500);
    const cashMsg = await page.evaluate(() => {
      const e = document.querySelector("#gErr");
      return { text: e ? e.textContent : "", hidden: e ? e.classList.contains("hidden") : true };
    });
    ok("a store account is refused at the cash counter", cashMsg.hidden === false, cashMsg.text);
    await page.close();
  }

  await browser.close();

  console.log("\n=== RESULT ===");
  if (problems.length) {
    console.log(problems.length + " FAILURES");
    problems.forEach((p) => console.log("  - " + p));
    process.exit(1);
  }
  console.log("BROWSER DESK CHECKS PASSED");
})().catch((e) => {
  console.log("crashed:", e);
  process.exit(2);
});
