/* Verify the camera pane fills the full half-screen. */
const puppeteer = require("puppeteer");
const BASE = process.env.BASE || "http://127.0.0.1:8000";
const PW = "scan2go123";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const browser = await puppeteer.launch({
    headless: "new",
    args: ["--no-sandbox", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 393, height: 873, isMobile: true, hasTouch: true });
  await browser.defaultBrowserContext().overridePermissions(BASE, ["camera"]);
  await page.goto(BASE + "/", { waitUntil: "networkidle2" });
  const tok = await page.evaluate(async (base, pw) => {
    const r = await fetch(base + "/api/auth/login", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ identifier: "customer@scan2go.test", password: pw }),
    });
    return r.json();
  }, BASE, PW);
  await page.evaluate((t) => {
    localStorage.setItem("s2g.access", t.access_token);
    localStorage.setItem("s2g.refresh", t.refresh_token);
    localStorage.setItem("s2g.user", JSON.stringify(t.user));
    localStorage.removeItem("s2g.branch");
  }, tok);
  await page.goto(BASE + "/", { waitUntil: "networkidle2" });

  // navigate through picker to scanner
  const navigate = async (sel) => {
    await page.waitForSelector(sel, { timeout: 25000 });
    await page.evaluate((s) => { const n = document.querySelector(s); if (n) n.click(); }, sel);
    await sleep(1200);
  };
  await navigate("#cityGrid .city-card");
  await navigate("#storeList .store-row");
  await navigate("#branchList .branch-row");
  await page.waitForSelector("#view-scan.active", { timeout: 25000 });

  // poll for a live video
  const live = async () => page.evaluate(() => {
    const v = document.querySelector("#camMount video");
    return !!(v && v.videoWidth > 0 && !v.paused);
  });
  let ok = false;
  for (let i = 0; i < 40 && !ok; i++) { await sleep(500); ok = await live(); }

  const report = await page.evaluate(() => {
    const half = document.querySelector(".scanner-half");
    const frame = document.querySelector("#scanFrame");
    const window = document.querySelector("#scanWindow");
    const mount = document.querySelector("#camMount");
    const vid = document.querySelector("#camMount video");
    const tools = document.querySelector(".scan-tools");
    const getRect = (el) => el ? el.getBoundingClientRect() : null;
    const frameStyle = getComputedStyle(frame);
    const halfStyle = getComputedStyle(half);
    return {
      halfW: Math.round(half.clientWidth), halfH: Math.round(half.clientHeight),
      frameW: Math.round(frame.clientWidth), frameH: Math.round(frame.clientHeight),
      frameWidthPctOfHalf: frame.clientWidth / half.clientWidth,
      frameHeightPctOfHalf: frame.clientHeight / half.clientHeight,
      frameStyle: { width: frameStyle.width, height: frameStyle.height },
      videoW: vid ? vid.videoWidth : 0, videoH: vid ? vid.videoHeight : 0,
      videoPlaying: !!(vid && !vid.paused),
      toolsVisible: !!(tools && tools.offsetParent !== null),
      status: (document.querySelector("#scanStatus") || {}).textContent.trim(),
    };
  });
  console.log(JSON.stringify(report, null, 2));

  // assertions
  const checks = [];
  checks.push(`frame fills half width  : ${report.frameWidthPctOfHalf >= 0.99 ? "PASS" : "FAIL"}`);
  checks.push(`frame fills half height : ${report.frameHeightPctOfHalf >= 0.98 ? "PASS" : "FAIL"}`);
  checks.push(`video live              : ${report.videoPlaying ? "PASS" : "FAIL"}`);
  checks.push(`video >= frame width    : ${report.videoW >= report.frameW * 0.95 ? "PASS" : "FAIL"}`);
  console.log("\nChecks:");
  checks.forEach((c) => console.log("  " + c));
  console.log("status:", report.status);

  await browser.close();
  process.exit(checks.every((c) => c.includes("PASS")) ? 0 : 1);
})();
