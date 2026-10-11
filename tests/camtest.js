/* Does the scanner actually get a camera? Simulates two device profiles. */
const puppeteer = require("puppeteer");
const BASE = process.env.BASE || "https://prozac-forbes-venue-some.trycloudflare.com";
const PW = "scan2go123";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function run(browser, label, args) {
  const page = await browser.newPage();
  await page.setViewport({ width: 393, height: 873, isMobile: true, hasTouch: true });
  const ctx = browser.defaultBrowserContext();
  await ctx.overridePermissions(BASE, ["camera"]);
  const errs = [];
  page.on("pageerror", (e) => errs.push(String(e && e.message)));
  // app.js reports every camera failure through console.warn; capture it so a
  // dead camera shows the real DOMException instead of a generic status string
  const camWarns = [];
  page.on("console", (m) => { if (/scan2go|camera/i.test(m.text())) camWarns.push(m.text()); });
  await page.goto(BASE + "/", { waitUntil: "networkidle2" });

  const tok = await page.evaluate(async (base, pw) => {
    const post = (u, b) => fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) }).then((r) => r.json());
    // password login: the OTP endpoint is rate limited, which would throttle a rerun
    return post(base + "/api/auth/login", { identifier: "customer@scan2go.test", password: pw });
  }, BASE, PW);
  if (!tok || !tok.access_token) {
    console.log(label.padEnd(28), "LOGIN FAILED", JSON.stringify(tok).slice(0, 120));
    await page.close();
    return;
  }
  await page.evaluate((t) => {
    localStorage.setItem("s2g.access", t.access_token);
    localStorage.setItem("s2g.refresh", t.refresh_token);
    localStorage.setItem("s2g.user", JSON.stringify(t.user));
    // the saved location is now restored on launch, so clear it to force the
    // city -> store -> branch walk that the scanner test needs
    localStorage.removeItem("s2g.branch");
  }, tok);

  await page.goto(BASE + "/", { waitUntil: "networkidle2" });
  await sleep(2800);

  const step = async (sel, name) => {
    const ok = await page.evaluate((s) => {
      const n = document.querySelector(s);
      if (!n) return false;
      n.click();
      return true;
    }, sel);
    await sleep(1100);
    if (!ok) console.log("   (could not find " + name + ")");
  };
  await step("#cityGrid .city-card", "a city card");
  await step("#storeList .store-row", "a store card");
  await step("#branchList .branch-row", "a branch row");
  // the scanner may restart once to match the stream's true aspect, so give it
  // longer than a plain start before sampling
  await sleep(7000);

  const res = await page.evaluate(() => {
    const mount = document.querySelector("#camMount");
    const videos = Array.from(document.querySelectorAll("video"));
    const v = videos[0];
    return {
      status: ((document.querySelector("#scanStatus") || {}).textContent || "").trim(),
      videoCount: videos.length,
      videoW: v ? v.videoWidth : 0,
      videoH: v ? v.videoHeight : 0,
      playing: v ? !v.paused : false,
      videoParent: v ? (v.parentElement ? v.parentElement.id || v.parentElement.className : "-") : "-",
      hasScanner: typeof window.Html5Qrcode === "function",
      mountKids: mount ? Array.from(mount.children).map((c) => c.tagName.toLowerCase()).join(",") : "-",
      activeView: (document.querySelector(".view.active") || {}).id || "-",
      camMountExists: !!document.querySelector("#camMount"),
    };
  });
  console.log(
    label.padEnd(28),
    "view=" + res.activeView.padEnd(16),
    "videos=" + String(res.videoCount).padEnd(3),
    res.videoCount ? res.videoW + "x" + res.videoH + " playing=" + String(res.playing).padEnd(6) : "(none)".padEnd(10),
    "inParent=" + String(res.videoParent).slice(0, 14).padEnd(16),
    "status=" + res.status.slice(0, 34)
  );
  if (errs.length) console.log("   errors:", errs.slice(0, 2).join(" | "));
  if (camWarns.length) console.log("   camera:", camWarns.slice(0, 3).join(" | "));
  await page.close();
  return res;
}

(async () => {
  // a camera that advertises environment (typical Android phone)
  const b1 = await puppeteer.launch({
    headless: "new",
    args: ["--no-sandbox", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"],
  });
  await run(b1, "fake camera (environment)", []);
  await b1.close();

  // a camera that only offers "user": exact:environment must fail here
  const b2 = await puppeteer.launch({
    headless: "new",
    args: [
      "--no-sandbox", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
      "--use-fake-device-for-media-stream-config=" + JSON.stringify({ deviceCount: 1, videoInput: { deviceId: "1", label: "cam", facingMode: "user" } }),
    ],
  });
  await run(b2, "camera only facing:user", []);
  await b2.close();
})();