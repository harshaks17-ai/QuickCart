/* Reproduce the staff/admin login redirect exactly as a phone would hit it. */
const puppeteer = require("puppeteer");
const BASE = process.env.BASE || "https://prozac-forbes-venue-some.trycloudflare.com";
const PW = "scan2go123";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function attempt(browser, label, startPath, fill) {
  const page = await browser.newPage();
  await page.setViewport({ width: 393, height: 873, isMobile: true, hasTouch: true });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e && e.message)));
  await page.goto(BASE + startPath, { waitUntil: "networkidle2" });
  await sleep(1200);

  // Fill and submit in one evaluate. Splitting this across three evaluate calls
  // is fragile: a successful sign-in navigates away, which destroys the page's
  // execution context and makes the next evaluate throw.
  await page.evaluate((v) => {
    const id = document.querySelector(v.id);
    const pw = document.querySelector(v.pw);
    const go = document.querySelector(v.go);
    if (id) {
      id.value = v.value;
      id.dispatchEvent(new Event("input", { bubbles: true }));
    }
    if (pw) pw.value = v.pwValue;
    if (go) go.click();
  }, { id: fill.id, pw: fill.pw, go: fill.go, value: fill.value, pwValue: PW }).catch(() => {});

  // Wait for whichever happens first: the redirect away from the sign-in page,
  // or the error message the page shows when the credentials are refused.
  await page.waitForFunction(
    (p) => location.pathname !== p ||
      !!(document.querySelector("#gErr, #authErr, #pwErr") || {}).textContent,
    { timeout: 25000 },
    startPath
  ).catch(() => {});
  await sleep(900);

  const state = await page.evaluate(() => ({
    url: location.pathname + location.search,
    role: JSON.parse(localStorage.getItem("s2g.user") || "null")?.role || null,
    gateHidden: document.querySelector("#gate") ? document.querySelector("#gate").hidden : null,
    appHidden: document.querySelector("#app") ? document.querySelector("#app").hidden : null,
    err: (document.querySelector("#gErr, #authErr, #pwErr") || {}).textContent || "",
  })).catch(() => ({ url: "?", role: null, gateHidden: null, appHidden: null, err: "context lost" }));
  console.log(
    label.padEnd(34),
    "->", state.url.padEnd(22),
    "role=" + String(state.role).padEnd(10),
    "gateHidden=" + String(state.gateHidden).padEnd(6),
    state.err ? "err=\"" + state.err.slice(0, 40) + "\"" : ""
  );
  if (errors.length) console.log("      pageerrors:", errors.join(" | "));
  await page.close();
  return state;
}

async function isolated(label, startPath, fill) {
  // a fresh context per attempt: reusing one profile leaks the previous session
  // and the guard() redirect fires before the credentials are typed
  const browser = await puppeteer.launch({ headless: "new", args: ["--no-sandbox"] });
  try {
    return await attempt(browser, label, startPath, fill);
  } finally {
    await browser.close();
  }
}

(async () => {
  const shared = { id: "#pwId", pw: "#pwPw", go: "#pwGo" };
  console.log("=== shared /login-password.html page ===");
  await isolated("store via /login-password.html", "/login-password.html", { ...shared, value: "store@scan2go.test" });
  await isolated("admin via /login-password.html", "/login-password.html", { ...shared, value: "admin@scan2go.test" });
  await isolated("customer via /login-password.html", "/login-password.html", { ...shared, value: "customer@scan2go.test" });

  console.log("\n=== dedicated console gates ===");
  const gate = { id: "#gId", pw: "#gPw", go: "#gGo" };
  await isolated("store via /staff.html", "/staff.html", { ...gate, value: "store@scan2go.test" });
  await isolated("admin via /admin.html", "/admin.html", { ...gate, value: "admin@scan2go.test" });
})();