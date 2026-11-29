/* Screenshot the password page with the eye toggle and dev fill visible. */
const puppeteer = require("puppeteer");
const BASE = process.env.BASE || "http://127.0.0.1:8000";
const path = require("path");

(async () => {
  const browser = await puppeteer.launch({ headless: "new", args: ["--no-sandbox"] });
  const page = await browser.newPage();
  await page.setViewport({ width: 393, height: 873, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  await page.goto(BASE + "/login-password.html?dev=1", { waitUntil: "networkidle2" });
  await page.evaluate(() => document.querySelector("#devFill").classList.remove("hidden"));
  // open the details if the page hides them; this page does not, but be safe
  await page.evaluate(() => { const d = document.querySelector(".pw-details"); if (d && "open" in d) d.open = true; });
  await page.evaluate(() => {
    const i = document.querySelector("#pwPw");
    i.value = "scan2go123";
    let e = document.createEvent("KeyboardEvent");
    e.initEvent("input", true, true); // ensure any heavers see a value
  });
  await page.screenshot({ path: path.join(__dirname, "..", "shots", "08-password-eye.png") });
  console.log("shot saved");
  await browser.close();
})();
