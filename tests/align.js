/* Measures scanner alignment: what the library samples vs what the customer
   sees inside the drawn reticle. Reports the mismatch per edge in stream px. */
const puppeteer = require("puppeteer");
const BASE = process.env.BASE || "https://prozac-forbes-venue-some.trycloudflare.com";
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
  const errs = [];
  page.on("pageerror", (e) => errs.push(String(e && e.message)));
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
    await page.waitForSelector(sel, { timeout: 20000 });
    await page.evaluate((s) => { const n = document.querySelector(s); if (n) n.click(); }, sel);
    await sleep(1200);
  }
  await page.waitForSelector("#view-scan.active", { timeout: 25000 });
  // the scanner may restart once to match the stream's true aspect, so poll for
  // a live video instead of sampling on a fixed sleep
  const live = async () => page.evaluate(() => {
    const v = document.querySelector("#camMount video");
    return !!(v && v.videoWidth > 0 && !v.paused);
  });
  let ok = false;
  for (let i = 0; i < 30 && !ok; i++) { await sleep(500); ok = await live(); }
  if (!ok) {
    // the app already retries on a visibility cycle; nudge it once, then re-poll
    await page.evaluate(() => {
      const v = document.querySelector("#camMount video");
      if (v) return;
      document.dispatchEvent(new Event("visibilitychange"));
    });
    for (let i = 0; i < 20 && !ok; i++) { await sleep(500); ok = await live(); }
  }
  await sleep(300);

  const m = await page.evaluate(() => {
    const frame = document.querySelector("#scanFrame");
    const ret = document.querySelector(".reticle");
    const video = document.querySelector("#camMount video");
    if (!frame || !ret || !video) return {
      err: "missing nodes",
      have: { frame: !!frame, reticle: !!ret, video: !!video },
      status: (document.querySelector("#scanStatus") || {}).textContent.trim().slice(0, 40),
      mountKids: Array.from((document.querySelector("#camMount") || {}).children || []).map((c) => c.tagName).join(","),
    };
    const f = frame.getBoundingClientRect();
    const r = ret.getBoundingClientRect();
    return {
      frame: { w: f.width, h: f.height },
      reticle: { x: r.x - f.x, y: r.y - f.y, w: r.width, h: r.height },
      stream: { w: video.videoWidth, h: video.videoHeight },
      cssVars: {
        qrW: getComputedStyle(frame).getPropertyValue("--qr-w"),
        qrH: getComputedStyle(frame).getPropertyValue("--qr-h"),
        qrTop: getComputedStyle(frame).getPropertyValue("--qr-top"),
      },
      // the qrbox the scanner was given (state lives in the app closure, so
      // re-derive it from the reticle the app painted)
      status: (document.querySelector("#scanStatus") || {}).textContent.trim().slice(0, 40),
    };
  });
  console.log(JSON.stringify(m, null, 1));

  if (!m.err) {
    const { frame: F, reticle: R, stream: S } = m;
    // what the library samples: element rect mapped by plain stretch
    const lib = {
      x0: R.x * (S.w / F.w), x1: (R.x + R.w) * (S.w / F.w),
      y0: R.y * (S.h / F.h), y1: (R.y + R.h) * (S.h / F.h),
    };
    // what the customer actually sees: cover map, stream scaled by
    // k = max(F.w/S.w, F.h/S.h), centred, then cropped to the frame
    const k = Math.max(F.w / S.w, F.h / S.h);
    const vis = {
      x0: (R.x - F.w / 2) / k + S.w / 2, x1: (R.x + R.w - F.w / 2) / k + S.w / 2,
      y0: (R.y - F.h / 2) / k + S.h / 2, y1: (R.y + R.h - F.h / 2) / k + S.h / 2,
    };
    const d = (a, b) => Math.abs(a - b);
    console.log("\nstream " + S.w + "x" + S.h + " | frame " + F.w.toFixed(0) + "x" + F.h.toFixed(0) + " | cover k=" + k.toFixed(4));
    console.log("left  edge off by " + d(lib.x0, vis.x0).toFixed(1) + " stream px");
    console.log("right edge off by " + d(lib.x1, vis.x1).toFixed(1) + " stream px");
    console.log("top   edge off by " + d(lib.y0, vis.y0).toFixed(1) + " stream px");
    console.log("bottom edge off by " + d(lib.y1, vis.y1).toFixed(1) + " stream px");
    const worst = Math.max(d(lib.x0, vis.x0), d(lib.x1, vis.x1), d(lib.y0, vis.y0), d(lib.y1, vis.y1));
    console.log(worst < 4 ? "ALIGNED (sub-4px on every edge)" : "MISALIGNED");
  }
  if (errs.length) console.log("pageerrors:", errs.slice(0, 3).join(" | "));
  await browser.close();
})();