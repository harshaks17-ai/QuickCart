/* What does getUserMedia actually return in this environment? */
const puppeteer = require("puppeteer");
const BASE = process.env.BASE || "https://prozac-forbes-venue-some.trycloudflare.com";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const browser = await puppeteer.launch({
    headless: "new",
    args: ["--no-sandbox", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
  });
  const page = await browser.newPage();
  await page.setViewport({ width: 393, height: 873, isMobile: true });
  await browser.defaultBrowserContext().overridePermissions(BASE, ["camera"]);
  await page.goto(BASE + "/", { waitUntil: "networkidle2" });
  await sleep(1500);

  const env = await page.evaluate(() => ({
    isSecure: window.isSecureContext,
    hasMD: !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia),
    origin: location.origin,
  }));
  console.log("secureContext:", env.isSecure, "| mediaDevices.getUserMedia:", env.hasMD, "| origin:", env.origin);

  const devices = await page.evaluate(async () => {
    try {
      const d = await navigator.mediaDevices.enumerateDevices();
      return d.map((x) => x.kind + ":" + (x.label || "(no label)"));
    } catch (e) { return ["enumerateDevices failed: " + e.message]; }
  });
  console.log("devices:", devices);

  const tries = [
    ["exact environment", { video: { facingMode: { exact: "environment" } } }],
    ["ideal environment", { video: { facingMode: "environment" } }],
    ["any video", { video: true }],
  ];
  for (const [label, constraints] of tries) {
    const r = await page.evaluate(async (c) => {
      try {
        const s = await navigator.mediaDevices.getUserMedia(c);
        const t = s.getVideoTracks()[0];
        const out = { ok: true, label: t ? t.label : "?", settings: t ? t.getSettings() : {} };
        s.getTracks().forEach((x) => x.stop());
        return out;
      } catch (e) {
        return { ok: false, name: e.name, message: String(e.message || "").slice(0, 120) };
      }
    }, constraints);
    console.log(
      label.padEnd(20),
      r.ok ? "OK  " + JSON.stringify(r.settings).slice(0, 90) : "FAIL " + r.name + " - " + r.message
    );
  }

  await browser.close();
})();