/* Screenshot the scanner to verify the camera feed is full-brightness. */
const puppeteer = require("puppeteer");
const BASE = process.env.BASE || "http://127.0.0.1:8000";
const path = require("path");
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const browser = await puppeteer.launch({
    headless: "new",
    args: ["--no-sandbox", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 393, height: 873, deviceScaleFactor: 2, isMobile: true });
  await page.goto(BASE + "/", { waitUntil: "networkidle2" });
  const tok = await page.evaluate(async () => {
    const post = (u, x) => fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(x) }).then((r) => r.json());
    return post("/api/auth/login", { identifier: "customer@scan2go.test", password: "scan2go123" });
  });
  await page.evaluate((t) => {
    localStorage.setItem("s2g.access", t.access_token);
    localStorage.setItem("s2g.refresh", t.refresh_token);
    localStorage.setItem("s2g.user", JSON.stringify(t.user));
  }, tok);
  await page.goto(BASE + "/", { waitUntil: "networkidle2" });
  await page.waitForSelector("#cityGrid .city-card", { timeout: 20000 });
  await page.click("#cityGrid .city-card");
  await sleep(800);
  await page.click("#storeList .store-row");
  await sleep(800);
  await page.click("#branchList .branch-row");
  await page.waitForSelector("#view-scan.active", { timeout: 25000 });
  await sleep(3200); // camera negotiate + frame in

  // sample the video's actual pixels for brightness across the frame
  const bright = await page.evaluate(() => {
    const v = document.querySelector(".cam-mount video");
    if (!v) return null;
    const c = document.createElement("canvas");
    c.width = 60; c.height = 45;
    const ctx = c.getContext("2d");
    ctx.drawImage(v, 0, 0, c.width, c.height);
    const d = ctx.getImageData(0, 0, c.width, c.height).data;
    let sum = 0, n = 0;
    for (let i = 0; i < d.length; i += 4) { sum += (d[i] + d[i + 1] + d[i + 2]) / 3; n++; }
    return Math.round(sum / n);
  });
  console.log("mean pixel brightness (0-255):", bright);

  await page.screenshot({ path: path.join(__dirname, "..", "shots", "10-scan-bright.png") });
  console.log("shot saved: shots/10-scan-bright.png");
  await browser.close();
})();
