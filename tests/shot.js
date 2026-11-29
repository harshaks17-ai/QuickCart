/* Render the customer app at Redmi 12 5G size and capture every screen. */
const puppeteer = require("puppeteer");
const fs = require("fs");
const path = require("path");

const BASE = process.env.BASE || "http://127.0.0.1:8000";
const OUT = process.env.OUT || path.join(__dirname, "..", "shots");
const PHONE = "9" + String(Date.now()).slice(-9);

fs.mkdirSync(OUT, { recursive: true });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

(async () => {
  const browser = await puppeteer.launch({
    headless: "new",
    args: ["--no-sandbox", "--disable-setuid-sandbox", "--use-fake-ui-for-media-stream"],
  });
  const page = await browser.newPage();
  // Redmi 12 5G: 1080x2400 @ ~2.75 dpr -> 393x873 css px
  await page.setViewport({ width: 393, height: 873, deviceScaleFactor: 2, isMobile: true, hasTouch: true });

  await page.evaluateOnNewDocument(() => {
    window.addEventListener("unhandledrejection", (e) => {
      const r = e.reason;
      console.error("UNHANDLED REJECTION: " + ((r && r.stack) || String(r)));
    });
    window.addEventListener("error", (e) => {
      console.error("WINDOW ERROR: " + e.message + " @ " + e.filename + ":" + e.lineno);
    });
  });

  const errors = [];
  page.on("pageerror", (e) => errors.push("pageerror: " + (e && e.message) + "\n" + (e && e.stack ? e.stack.split("\n").slice(0, 4).join("\n") : "")));
  page.on("requestfailed", (r) => { if (!/favicon/.test(r.url())) errors.push("requestfailed: " + r.url() + " " + (r.failure() || {}).errorText); });
  page.on("console", (m) => { if (m.type() === "error") errors.push("console: " + m.text()); });

  await page.goto(BASE + "/", { waitUntil: "networkidle2" });

  // sign in through the real API so we exercise the same path as the phone
  const tokens = await page.evaluate(async (phone) => {
    const post = (u, b) =>
      fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) }).then((r) => r.json());
    const req = await post("/api/auth/otp/request", { phone });
    if (!req.devCode && !req.dev_code) return { step: "request", req };
    const v = await post("/api/auth/otp/verify", { phone, code: req.devCode || req.dev_code });
    return { step: "verify", v };
  }, PHONE);
  const tok = tokens.v || {};
  if (!tok.accessToken && !tok.access_token) { console.error("login failed at", tokens.step, JSON.stringify(tokens)); process.exit(1); }
  tokens.accessToken = tok.accessToken || tok.access_token;
  tokens.refreshToken = tok.refreshToken || tok.refresh_token;
  tokens.user = tok.user;

  await page.evaluate((t) => {
    localStorage.setItem("s2g.access", t.accessToken);
    localStorage.setItem("s2g.refresh", t.refreshToken);
    localStorage.setItem("s2g.user", JSON.stringify(t.user));
    // a fresh launch: no live session marker, so the app must open on cities
    sessionStorage.removeItem("s2g.live");
  }, tokens);

  await page.goto(BASE + "/", { waitUntil: "networkidle2" });
  await sleep(2600); // splash

  const shot = async (name) => {
    await sleep(700);
    await page.screenshot({ path: path.join(OUT, name + ".png") });
    const m = await page.evaluate(() => ({
      scrollW: document.documentElement.scrollWidth,
      clientW: document.documentElement.clientWidth,
      view: (document.querySelector(".view.active") || {}).id || "-",
      bar: (document.getElementById("barTitle") || {}).textContent,
      sub: (document.getElementById("barSub") || {}).textContent,
      backVisible: !!document.querySelector("#btnBackTop"),
    }));
    const over = m.scrollW > m.clientW
      ? await page.evaluate(() => {
          const vw = document.documentElement.clientWidth;
          const out = [];
          document.querySelectorAll("body *").forEach((el) => {
            const r = el.getBoundingClientRect();
            if (r.width === 0 || r.height === 0) return;
            if (r.right > vw + 0.5) {
              out.push(
                el.tagName.toLowerCase() +
                  (el.id ? "#" + el.id : "") +
                  (typeof el.className === "string" && el.className.trim()
                    ? "." + el.className.trim().split(/\s+/).slice(0, 2).join(".")
                    : "") +
                  " right=" + r.right.toFixed(1)
              );
            }
          });
          return out.slice(0, 8);
        })
      : [];
    console.log(
      name.padEnd(12),
      "view=" + String(m.view).padEnd(16),
      "bar=" + String(m.bar).padEnd(22),
      "| " + String(m.sub).slice(0, 26).padEnd(26),
      "overflow=" + (m.scrollW - m.clientW),
      m.scrollW > m.clientW ? "  <-- HORIZONTAL OVERFLOW" : "  ok"
    );
    over.forEach((o) => console.log("        over:", o));
    return m;
  };

  await shot("01-cities");

  const CITY = process.env.CITY || "";
  // into a city -> store list
  await page.evaluate((want) => {
    const cards = Array.from(document.querySelectorAll("#cityGrid .city-card"));
    const target = want
      ? cards.find((c) => (c.textContent || "").toLowerCase().includes(want.toLowerCase()))
      : cards[0];
    if (target) target.click();
  }, CITY);
  await shot("02-stores");

  // into a store -> branch list
  await page.evaluate(() => {
    const s = document.querySelector("#storeList .store-row");
    if (s) s.click();
  });
  await shot("03-branches");

  // pick a branch -> scanner
  await page.evaluate(() => {
    const b = document.querySelector("#branchList .branch-row");
    if (b) b.click();
  });
  await sleep(2200);
  await page.screenshot({ path: path.join(OUT, "04-scan.png") });
  await sleep(1200);
  const scan = await page.evaluate(() => {
    const f = document.querySelector(".scan-frame");
    const v = document.querySelector(".scanner-half");
    const r = f ? f.getBoundingClientRect() : null;
    return {
      scrollW: document.documentElement.scrollWidth,
      clientW: document.documentElement.clientWidth,
      frame: r ? { x: Math.round(r.x), w: Math.round(r.width), h: Math.round(r.height) } : null,
      halfW: v ? Math.round(v.getBoundingClientRect().width) : null,
      bar: (document.getElementById("barTitle") || {}).textContent,
      sub: (document.getElementById("barSub") || {}).textContent,
    };
  });
  console.log(
    "04-scan      frame=" + JSON.stringify(scan.frame) + " halfW=" + scan.halfW +
      " overflow=" + (scan.scrollW - scan.clientW) +
      (scan.scrollW > scan.clientW ? "  <-- OVERFLOW" : "  ok") +
      "  bar=" + scan.bar + " / " + scan.sub
  );

  // profile
  await page.evaluate(() => document.getElementById("btnProfile").click());
  await shot("05-profile");

  // fresh launch behaviour: clear sessionStorage, reload -> must land on cities
  await page.evaluate(() => sessionStorage.clear());
  await page.reload({ waitUntil: "networkidle2" });
  await sleep(2600);
  await shot("06-relaunch-fresh");

  // reload inside a live session must return to the scanner
  await page.evaluate(() => sessionStorage.setItem("s2g.live", "1"));
  await page.reload({ waitUntil: "networkidle2" });
  await sleep(2600);
  await shot("07-reload-live");

  console.log(errors.length ? "\nERRORS:\n" + errors.join("\n") : "\nno console/page errors");
  await browser.close();
})();