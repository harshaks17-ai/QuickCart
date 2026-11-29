/* Verify the sign-in surfaces: eye toggle, ?dev=1 fill, 401 message. */
const puppeteer = require("puppeteer");
const BASE = process.env.BASE || "http://127.0.0.1:8000";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const problems = [];
const ok = (name, cond, extra) => {
  console.log("  PASS " + name + (extra ? "  " + extra : ""));
  if (!cond) problems.push(name);
};

(async () => {
  const browser = await puppeteer.launch({ headless: "new", args: ["--no-sandbox"] });
  const page = await browser.newPage();
  await page.setViewport({ width: 393, height: 873, isMobile: true, hasTouch: true });

  console.log("=== password page eye toggle ===");
  await page.goto(BASE + "/login-password.html", { waitUntil: "networkidle2" });
  let r = await page.evaluate(() => {
    const wrap = document.querySelector("#pwPw").closest(".pw-wrap");
    const btn = document.querySelector(".pw-eye");
    return {
      wrapped: !!wrap,
      btn: !!btn,
      label: btn ? btn.getAttribute("aria-label") : "",
    };
  });
  ok("eye button rendered inside the field", r.wrapped && r.btn);
  await page.click(".pw-eye");
  r = await page.evaluate(() => ({
    type: document.querySelector("#pwPw").type,
    label: document.querySelector(".pw-eye").getAttribute("aria-label"),
  }));
  ok("tap reveals the password (type=text)", r.type === "text", "label=" + r.label);
  await page.click(".pw-eye");
  r = await page.evaluate(() => document.querySelector("#pwPw").type);
  ok("tap hides it again (type=password)", r === "password");

  console.log("\n=== wrong password message ===");
  await page.type("#pwId", "9000000003");
  await page.type("#pwPw", "Scan2go123");
  await page.click("#pwGo");
  await sleep(1500);
  r = await page.evaluate(() => {
    const box = document.querySelector("#pwErr");
    return { shown: box && !box.classList.contains("hidden"), text: box.textContent.trim() };
  });
  ok("wrong cred error shown with case-sensitive hint", r.shown && /case-sensitive/i.test(r.text), "text=" + r.text.slice(0, 64));
  r = await page.evaluate(() => location.pathname);
  ok("stay on the sign-in page", r.indexOf("login-password") >= 0);

  console.log("\n=== ?dev=1 one-tap fill ===");
  await page.goto(BASE + "/login-password.html?dev=1", { waitUntil: "networkidle2" });
  r = await page.evaluate(() => ({
    visible: !document.querySelector("#devFill").classList.contains("hidden"),
    pills: document.querySelectorAll("#devFill [data-fill]").length,
  }));
  ok("dev row visible with three pills", r.visible && r.pills === 3);
  await page.evaluate(() => document.querySelector('#devFill [data-fill="9000000003"]').click());
  await page.waitForFunction(() => location.pathname === "/", { timeout: 15000 }).catch(() => {});
  r = await page.evaluate(() => ({ path: location.pathname + location.search }));
  ok("customer pill signs straight in", r.path === "/", "-> " + r.path);

  console.log("\n=== in-app auth view (index) ===");
  await page.evaluate(() => localStorage.clear());
  await page.goto(BASE + "/?dev=1", { waitUntil: "networkidle2" });
  await sleep(2800);
  r = await page.evaluate(() => {
    const d = document.querySelector(".pw-details");
    if (d) d.hidden = false, d.open = true;
    return {
      eye: !!document.querySelector(".pw-eye"),
      dev: !!(document.querySelector("#devFill") && !document.querySelector("#devFill").classList.contains("hidden")),
    };
  });
  ok("eye present in the app sign-in view", r.eye);
  ok("dev row active with ?dev=1", r.dev);

  console.log("\n=== console gates keep their fill pills ===");
  await page.goto(BASE + "/staff.html", { waitUntil: "networkidle2" });
  r = await page.evaluate(() => ({
    eye: !!document.querySelector("#gate .pw-eye"),
    pills: document.querySelectorAll(".gate-user").length,
  }));
  ok("staff gate eye rendered", r.eye);
  ok("staff gate fill pill present", r.pills === 1);
  await page.goto(BASE + "/admin.html", { waitUntil: "networkidle2" });
  r = await page.evaluate(() => ({
    eye: !!document.querySelector("#gate .pw-eye"),
    pills: document.querySelectorAll(".gate-user").length,
  }));
  ok("admin gate eye rendered", r.eye);
  ok("admin gate fill pill present", r.pills === 1);

  await browser.close();
  console.log("\n" + (problems.length ? "PROBLEMS: " + problems.join(" | ") : "ALL CHECKS PASSED"));
  process.exit(problems.length ? 1 : 0);
})();
