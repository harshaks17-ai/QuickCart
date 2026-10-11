/* Walk the whole flow pressing the back button on every screen. */
const puppeteer = require("puppeteer");

const BASE = process.env.BASE || "http://127.0.0.1:8000";
const PHONE = "9" + String(Date.now()).slice(-9);
const CITY = process.env.CITY || "Bengaluru";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const browser = await puppeteer.launch({ headless: "new", args: ["--no-sandbox"] });
  const page = await browser.newPage();
  await page.setViewport({ width: 393, height: 873, deviceScaleFactor: 2, isMobile: true, hasTouch: true });

  const problems = [];
  page.on("pageerror", (e) => problems.push("pageerror: " + (e && e.message)));
  page.on("console", (m) => { if (m.type() === "error") problems.push("console: " + m.text()); });

  await page.goto(BASE + "/", { waitUntil: "networkidle2" });
  const tok = await page.evaluate(async (phone) => {
    const post = (u, x) => fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(x) }).then((r) => r.json());
    const q = await post("/api/auth/otp/request", { phone });
    return post("/api/auth/otp/verify", { phone, code: q.dev_code });
  }, PHONE);
  await page.evaluate((t) => {
    localStorage.setItem("s2g.access", t.access_token);
    localStorage.setItem("s2g.refresh", t.refresh_token);
    localStorage.setItem("s2g.user", JSON.stringify(t.user));
  }, tok);
  await page.goto(BASE + "/", { waitUntil: "networkidle2" });
  await sleep(2500);

  // restoreLocation may still be resolving; start from wherever it settles
  const view = () => page.evaluate(() => (document.querySelector(".view.active") || {}).id || "-");
  if ((await view()) === "view-cities") await page.waitForSelector("#cityGrid .city-card", { timeout: 20000 });
  const backVisible = () => page.evaluate(() => {
    const b = document.getElementById("btnBackTop");
    if (!b) return false;
    const r = b.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(b).visibility !== "hidden";
  });

  const pressBack = async (where) => {
    await page.evaluate(() => document.getElementById("btnBackTop").click());
    await sleep(750);
    const v = await view();
    console.log("  back from " + where.padEnd(16) + " -> " + v);
    return v;
  };

  const screens = [];
  void screens;

console.log("walk forward:");
const forward = [];
  // the app restores a saved location before it renders anything, so wait for
  // the grid rather than assuming it is already there
  await page.waitForSelector("#cityGrid .city-card", { timeout: 20000 });

  for (const step of ["city", "store", "branch"]) {
    if (step === "city") {
      await page.evaluate((want) => {
        const cards = Array.from(document.querySelectorAll("#cityGrid .city-card"));
        const t = cards.find((c) => (c.textContent || "").toLowerCase().includes(want.toLowerCase())) || cards[0];
        if (t) t.click();
      }, CITY);
    } else {
    await page.evaluate((sel) => {
      const n = document.querySelector(sel);
      if (n) n.click();
    }, step === "store" ? "#storeList .store-row" : "#branchList .branch-row");
  }
  await sleep(step === "branch" ? 1600 : 900);
  forward.push(await view());
}
console.log("  " + forward.join(" -> "));

console.log("\nback button:");
const backward = [];
for (let i = 0; i < forward.length; i++) {
  const from = await view();
  const visible = await backVisible();
  if (!visible) problems.push("no visible back button on " + from);
  await page.evaluate(() => document.getElementById("btnBackTop").click());
  await sleep(800);
  const to = await view();
  backward.push(to);
  const expected = forward[forward.length - 2 - i];
  console.log("  " + from.padEnd(16) + " -> " + to.padEnd(16) + (expected === to ? "" : "   expected " + expected));
  if (to === from) problems.push("back button did nothing on " + from);
}

console.log("\nprofile and orders:");
await page.evaluate(() => document.getElementById("btnProfile").click());
await sleep(900);
await page.evaluate(() => document.getElementById("btnOrders").click());
await sleep(900);
console.log("  reached " + (await view()));
await page.evaluate(() => document.getElementById("btnBackTop").click());
await sleep(800);
console.log("  back -> " + (await view()) + ((await view()) === "view-profile" ? "" : "   expected view-profile"));

console.log("\nphone/browser back gesture:");
await page.goBack({ waitUntil: "domcontentloaded" });
await sleep(2600);
console.log("  goBack -> " + (await view()));

console.log("\nscreens visited: " + forward.concat(backward).join(" -> "));
console.log(problems.length ? "PROBLEMS:\n  " + problems.join("\n  ") : "back button ok on every screen");
await browser.close();
})();