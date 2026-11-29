/* Live-feed screenshot of the aligned scanner at phone size. */
const puppeteer = require("puppeteer");
const path = require("path");
const BASE = process.env.BASE || "https://prozac-forbes-venue-some.trycloudflare.com";
const PW = "scan2go123";
const OUT = process.env.OUT || path.join(__dirname, "..", "shots");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const browser = await puppeteer.launch({
    headless: "new",
    args: ["--no-sandbox", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 393, height: 873, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
  await browser.defaultBrowserContext().overridePermissions(BASE, ["camera"]);
  await page.goto(BASE + "/", { waitUntil: "networkidle2" });

  const tok = await page.evaluate(async (base, pw) => {
    const post = (u, b) => fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) }).then((r) => r.json());
    return post(base + "/api/auth/login", { identifier: "customer@scan2go.test", password: pw });
  }, BASE, PW);
  await page.evaluate((t) => {
    localStorage.setItem("s2g.access", t.access_token);
    localStorage.setItem("s2g.refresh", t.refresh_token);
    localStorage.setItem("s2g.user", JSON.stringify(t.user));
    localStorage.removeItem("s2g.branch");
  }, tok);
  await page.goto(BASE + "/", { waitUntil: "networkidle2" });
  await page.waitForSelector("#cityGrid .city-card", { timeout: 25000 });
  for (const sel of ["#cityGrid .city-card", "#storeList .store-row", "#branchList .branch-row"]) {
    await page.evaluate((s) => { const n = document.querySelector(s); if (n) n.click(); }, sel);
    await sleep(1200);
  }
  await page.waitForSelector("#view-scan.active", { timeout: 25000 });
  await sleep(3500);
  const fs = require("fs");
  fs.mkdirSync(OUT, { recursive: true });
  await page.screenshot({ path: path.join(OUT, "live-scan.png") });
  const info = await page.evaluate(() => {
    const v = document.querySelector("#camMount video");
    const f = document.querySelector("#scanFrame").getBoundingClientRect();
    return { video: v ? v.videoWidth + "x" + v.videoHeight : "none", frame: Math.round(f.width) + "x" + Math.round(f.height) };
  });
  console.log("live scan captured:", JSON.stringify(info));
  await browser.close();
})();