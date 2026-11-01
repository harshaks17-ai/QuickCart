/* Screenshot the console dash-head on a phone: account chip + sign-out. */
const puppeteer = require("puppeteer");
const BASE = process.env.BASE || "http://127.0.0.1:8000";
const path = require("path");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function consoleShot(browser, gotoPath, fill, file, label, role) {
  const page = await browser.newPage();
  await page.setViewport({ width: 393, height: 873, deviceScaleFactor: 2, isMobile: true });
  await page.goto(BASE + gotoPath, { waitUntil: "networkidle2" });
  await page.evaluate((v) => {
    document.querySelector("#gId").value = v.id;
    document.querySelector("#gPw").value = "scan2go123";
    document.querySelector("#gGo").click();
  }, { id: fill });
  await page.waitForSelector("#app:not([hidden])", { timeout: 25000 }).catch(() => {});
  await sleep(1200);
  const chip = await page.evaluate(() => ({
    chip: !!document.getElementById("acctChip"),
    name: (document.getElementById("acctName") || {}).textContent,
    role: (document.getElementById("acctRole") || {}).textContent,
    out: document.getElementById("btnOutM") ? getComputedStyle(document.getElementById("btnOutM")).display !== "none" : false,
  }));
  console.log(label, JSON.stringify(chip));
  await page.screenshot({ path: path.join(__dirname, "..", "shots", file) });
  console.log("  shot:", file);
  // mobile sign out actually works?
  const before = page.url();
  await page.evaluate(() => document.getElementById("btnOutM").click());
  await sleep(2500);
  const after = await page.evaluate(() => ({
    signedOut: !!(document.querySelector("#gate") && !document.querySelector("#gate").hidden),
    url: location.pathname,
  }));
  console.log("  after btnOutM:", JSON.stringify(after), before === "http://127.0.0.1:8000" + gotoPath ? "" : "");
  await page.close();
}

(async () => {
  const browser = await puppeteer.launch({ headless: "new", args: ["--no-sandbox"] });
  await consoleShot(browser, "/staff.html", "9000000002", "11-staff-chip.png", "staff:");
  await consoleShot(browser, "/admin.html", "9000000001", "12-admin-chip.png", "admin:");
  await browser.close();
})();
