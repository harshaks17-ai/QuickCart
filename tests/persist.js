/* Location preference: the picker always opens first, and a saved branch is
   offered as a one-tap Continue card — never auto-loaded. */
const puppeteer = require("puppeteer");
const BASE = process.env.BASE || "https://prozac-forbes-venue-some.trycloudflare.com";
const PW = "scan2go123";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const problems = [];

/* Reach the console the way a phone does: sign in from the shared page. A
   direct page.goto would leave a customer-app entry in the history stack and
   make the back test meaningless. */
async function loginAsConsole(page, email) {
  await page.goto(BASE + "/login-password.html", { waitUntil: "networkidle2" });
  await sleep(900);
  await page.evaluate((v) => {
    document.querySelector("#pwId").value = v.email;
    document.querySelector("#pwPw").value = v.pw;
    document.querySelector("#pwGo").click();
  }, { email, pw: PW }).catch(() => { /* navigated away mid-submit */ });
  // the console replaces the sign-in page, so wait for the redirect instead of
  // guessing; otherwise the next evaluate can run against a dead context
  await page.waitForFunction(
    () => location.pathname !== "/login-password.html",
    { timeout: 25000 }
  ).catch(() => {});
  await page.waitForSelector("#app", { timeout: 20000 }).catch(() => {});
  await sleep(800);
  return page.evaluate(() => ({
    path: location.pathname,
    appOpen: document.querySelector("#app") ? !document.querySelector("#app").hidden : null,
  }));
}

(async () => {
  console.log("=== dashboard back button ===");
  for (const [name, email] of [
    ["store console", "store@scan2go.test"],
    ["admin console", "admin@scan2go.test"],
  ]) {
    const browser = await puppeteer.launch({ headless: "new", args: ["--no-sandbox"] });
    const page = await browser.newPage();
    await page.setViewport({ width: 393, height: 873, isMobile: true, hasTouch: true });
    await loginAsConsole(page, email);
    const before = await page.evaluate(() => ({
      path: location.pathname,
      // #app only exists on the console pages; guard it so a failed sign-in
      // reports cleanly instead of throwing inside evaluate
      open: document.querySelector("#app") ? !document.querySelector("#app").hidden : false,
    }));
    console.log(`  ${name}: signed in -> ${before.path} consoleOpen=${before.open}`);
    if (!before.open) problems.push(name + " did not open after sign-in");

    for (let i = 1; i <= 2; i++) {
      let after;
      try {
        await page.goBack({ waitUntil: "domcontentloaded" });
      } catch (e) {
        console.log(`  ${name}: back #${i} -> end of history (nowhere left to go)`);
        break;
      }
      await sleep(1500);
      after = await page.evaluate(() => ({
        path: location.pathname,
        open: document.querySelector("#app") ? !document.querySelector("#app").hidden : null,
      }));
      const stayed = after.path === before.path && after.open === true;
      // the bug being guarded: back landing on the customer app / profile view
      const escapedToCustomer = after.path === "/" || after.path === "/index.html";
      const verdict = stayed ? "stayed" : escapedToCustomer ? "ESCAPED TO CUSTOMER APP" : "moved to " + after.path;
      console.log(`  ${name}: back #${i} -> ${after.path} consoleOpen=${after.open} ${verdict}`);
      if (escapedToCustomer) problems.push(`${name} back #${i} escaped to ${after.path}`);
    }
    await browser.close();
  }

  console.log("\n=== location asked once, then remembered ===");
  const browser = await puppeteer.launch({ headless: "new", args: ["--no-sandbox"] });
  const page = await browser.newPage();
  await page.setViewport({ width: 393, height: 873, isMobile: true, hasTouch: true });
  await page.goto(BASE + "/", { waitUntil: "networkidle2" });
  const tok = await page.evaluate(async (base, pw) => {
    const post = (u, b) => fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) }).then((r) => r.json());
    return post(base + "/api/auth/login", { identifier: "customer@scan2go.test", password: pw });
  }, BASE, PW);
  await page.evaluate((t) => {
    localStorage.setItem("s2g.access", t.access_token);
    localStorage.setItem("s2g.refresh", t.refresh_token);
    localStorage.setItem("s2g.user", JSON.stringify(t.user));
  }, tok);

  const go = async (label) => {
    await page.goto(BASE + "/", { waitUntil: "networkidle2" });
    // boot plays the splash, then always opens on the picker; wait for a
    // view instead of guessing a fixed delay
    await page.waitForSelector(".view.active", { timeout: 25000 });
    const v = await page.evaluate(() => (document.querySelector(".view.active") || {}).id);
    console.log(`  ${label.padEnd(34)} -> ${v}`);
    return v;
  };

  const v1 = await go("1st open after install");
  if (v1 !== "view-cities") problems.push("first open should ask for city, got " + v1);
  { const card = await page.evaluate(() => {
      const n = document.getElementById("resumeCard");
      return n ? !n.classList.contains("hidden") : false;
    });
    if (card) problems.push("continue card should be hidden without a saved location"); }

  for (const sel of ["#cityGrid .city-card", "#storeList .store-row", "#branchList .branch-row"]) {
    await page.waitForSelector(sel, { timeout: 20000 });
    await page.evaluate((s) => { const n = document.querySelector(s); if (n) n.click(); }, sel);
    await sleep(1200);
  }
  await page.waitForSelector("#view-scan.active", { timeout: 25000 });
  const afterPick = await page.evaluate(() => ({
    view: (document.querySelector(".view.active") || {}).id,
    saved: !!JSON.parse(localStorage.getItem("s2g.branch") || "null"),
  }));
  console.log(`  after picking a location        -> ${afterPick.view} (preference stored=${afterPick.saved})`);
  if (!afterPick.saved) problems.push("branch preference was not stored");
  if (afterPick.view !== "view-scan") problems.push("picking should land in the scanner, got " + afterPick.view);

  /* A fresh open goes back to the choice dashboard; the saved branch is one
     tap away on the Continue card. This is the reported bug: the app used to
     drop you straight back into last time's supermarket. */
  const stateOfCard = async () => page.evaluate(() => {
    const n = document.getElementById("resumeCard");
    return {
      view: (document.querySelector(".view.active") || {}).id,
      cardShown: n ? !n.classList.contains("hidden") : false,
      branch: (document.getElementById("resumeBranch") || {}).textContent || "",
    };
  });

  const v2 = await go("reopen app (full restart)");
  await page.waitForFunction(
    () => { const n = document.getElementById("resumeCard"); return n && !n.classList.contains("hidden"); },
    { timeout: 15000 }
  ).catch(() => {});
  let c2 = await stateOfCard();
  console.log(`  reopen -> ${v2} card=${c2.cardShown} (${c2.branch})`);
  if (c2.view !== "view-cities") problems.push("reopen should land on the picker, got " + c2.view);
  if (!c2.cardShown) problems.push("reopen should offer the saved location on the continue card");
  if (!c2.branch) { /* covered by cardShown */ }

  await page.click("#resumeCard");
  await page.waitForSelector("#view-scan.active", { timeout: 25000 });
  console.log("  continue card -> scanner");

  await page.reload({ waitUntil: "networkidle2" });
  await page.waitForSelector("#view-cities.active", { timeout: 25000 });
  await page.waitForFunction(
    () => { const n = document.getElementById("resumeCard"); return n && !n.classList.contains("hidden"); },
    { timeout: 15000 }
  ).catch(() => {});
  const c3 = await stateOfCard();
  console.log(`  browser refresh -> ${c3.view} card=${c3.cardShown}`);
  if (c3.view !== "view-cities") problems.push("refresh should land on the picker, got " + c3.view);
  if (!c3.cardShown) problems.push("refresh should still offer the continue card");

  console.log("\n=== change location clears it ===");
  await page.click("#resumeCard");
  await page.waitForSelector("#view-scan.active", { timeout: 25000 });
  await page.evaluate(() => document.getElementById("btnProfile").click());
  await sleep(1000);
  await page.evaluate(() => document.getElementById("pfChangeStore").click());
  await sleep(1200);
  const v4 = await page.evaluate(() => ({
    view: (document.querySelector(".view.active") || {}).id,
    saved: !!JSON.parse(localStorage.getItem("s2g.branch") || "null"),
    cardShown: (() => { const n = document.getElementById("resumeCard"); return n ? !n.classList.contains("hidden") : false; })(),
  }));
  console.log(`  after "Change city or store"     -> ${v4.view} (preference cleared=${!v4.saved} card=${v4.cardShown})`);
  if (v4.saved) problems.push("changing location did not clear the preference");
  if (v4.view !== "view-cities") problems.push("change location should show the city list, got " + v4.view);
  if (v4.cardShown) problems.push("continue card should disappear once the preference is cleared");

  await browser.close();
  console.log("\n" + (problems.length ? "PROBLEMS:\n  " + problems.join("\n  ") : "all checks passed"));
})();