/* QuickCart sign-in pages: hub, password, create account. */
(function () {
  "use strict";

  const { $, post, toast, icon, session } = S;
  const GOOGLE_CLIENT_ID = "";

  function mark() {
    const node = $("#mark");
    if (node) node.innerHTML = S.logo({ id: "lg" + Math.random().toString(36).slice(2, 6), accent: "#FF5A1F", accent2: "#0E8F8F", spin: false });
  }

  function err(box, message) {
    if (!box) { toast(message, "err"); return; }
    box.textContent = message;
    box.classList.remove("hidden");
  }

  function busy(node, on) {
    if (!node) return;
    if (on) {
      node.dataset.html = node.innerHTML;
      node.setAttribute("disabled", "");
      node.innerHTML = '<span class="spinner"></span><span>Working</span>';
    } else {
      node.innerHTML = node.dataset.html || node.innerHTML;
      node.removeAttribute("disabled");
    }
  }

  /* Each role has its own home. Sending a store or admin account to the customer
     app looked like a failed login: that app rejects them and shows the sign-in
     screen again. */
  const HOME = {
    store: "/staff.html",
    admin: "/admin.html",
    gate: "/exit.html",
    cashier: "/cash.html",
    customer: "/",
  };

  function homeFor(user) {
    const role = (user && user.role) || "customer";
    return HOME[role] || HOME.customer;
  }

  function done(tokens) {
    session.save(tokens);
    toast("Signed in", "ok");
    // replace, not assign: leaving a sign-in page in the history stack means the
    // phone's back button walks out of the console and into the customer app
    location.replace(homeFor(tokens.user));
  }

  /* The shared sign-in pages deliberately do NOT bounce an already-signed-in
     user away. Sending them to their old home made switching role impossible:
     a customer session opened /login-password.html and was immediately thrown
     back to the customer app, so a staff or admin password could never be
     typed. Signing in simply replaces the session and routes by the new role. */
  function guard() { /* intentionally a no-op */ }

  /* --------------------------------------------------------------- shared */
  async function loadMethods() {
    try {
      const m = await get("/api/auth/methods");
      ["#btnGoogle", "#btnApple"].forEach((sel) => {
        const node = $(sel);
        if (!node) return;
        const on = sel === "#btnGoogle" ? m.google : m.apple;
        node.classList.toggle("unavailable", !on);
        node.title = on ? "" : "Not configured on this server yet";
      });
    } catch (e) { /* defaults fine */ }
  }

  function loadGoogleScript() {
    return new Promise((resolve, reject) => {
      if (window.google) return resolve(true);
      const s = document.createElement("script");
      s.src = "https://accounts.google.com/gsi/client";
      s.async = true;
      s.onload = () => resolve(true);
      s.onerror = () => reject(new Error("Could not reach Google sign-in."));
      document.head.appendChild(s);
    });
  }

  async function googleSignIn(errBox) {
    if (!GOOGLE_CLIENT_ID) return err(errBox || $("#authErr") || $("#suErr"), "Google sign-in is not configured on this server yet.");
    try {
      await loadGoogleScript();
      window.google.accounts.id.initialize({
        client_id: GOOGLE_CLIENT_ID,
        callback: async (resp) => {
          try {
            done(await post("/api/auth/oauth/google", { id_token: resp.credential }));
          } catch (e) { err($("#authErr") || $("#suErr"), e.message); }
        },
      });
      const host = $("#googleIdentity");
      if (host) {
        window.google.accounts.id.renderButton(host, { theme: "outline", size: "large" });
        window.google.accounts.id.prompt();
      }
    } catch (e) {
      err(errBox, e.message);
    }
  }

  async function appleSignIn(errBox) {
    try {
      const res = await get("/api/auth/apple/authorize");
      location.href = res.url;
    } catch (e) { err(errBox, e.message); }
  }

  /* ------------------------------------------------------------------- otp */
  function wireOtp() {
    const send = $("#btnOtpSend");
    const verifyBtn = $("#btnOtpVerify");
    const back = $("#btnOtpBack");
    const phone = $("#phInput");
    if (!send) return;
    let sentTo = "";

    phone.addEventListener("input", (e) => {
      const d = e.target.value.replace(/\D/g, "").slice(0, 10);
      e.target.value = d.length > 5 ? d.slice(0, 5) + " " + d.slice(5) : d;
    });

    send.addEventListener("click", async () => {
      const errBox = $("#authErr");
      errBox.classList.add("hidden");
      const digits = phone.value.replace(/\D/g, "");
      if (digits.length !== 10) return err(errBox, "Enter a valid 10 digit mobile number.");
      busy(send, true);
      try {
        const res = await post("/api/auth/otp/request", { phone: digits });
        sentTo = digits;
        $("#otpPhone").textContent = res.phone_masked;
        $("#otpInput").value = "";
        phone.parentElement.parentElement.classList.add("hidden");
        $("#otpStep").classList.remove("hidden");
        const dev = $("#otpDev");
        dev.classList.toggle("hidden", !res.dev_code);
        if (res.dev_code) dev.textContent = "Development server: your code is " + res.dev_code;
        $("#otpInput").focus();
      } catch (e) { err(errBox, e.message); } finally { busy(send, false); }
    });

    $("#otpInput").addEventListener("keydown", (e) => { if (e.key === "Enter") verify(); });
    verifyBtn.addEventListener("click", verify);
    back.addEventListener("click", () => {
      $("#otpStep").classList.add("hidden");
      phone.parentElement.parentElement.classList.remove("hidden");
    });

    async function verify() {
      const errBox = $("#authErr");
      errBox.classList.add("hidden");
      const code = $("#otpInput").value.replace(/\D/g, "");
      if (code.length < 4) return err(errBox, "Enter the code we sent you.");
      busy(verifyBtn, true);
      try {
        done(await post("/api/auth/otp/verify", { phone: sentTo, code: code }));
      } catch (e) { err(errBox, e.message); } finally { busy(verifyBtn, false); }
    }
  }

  /* -------------------------------------------------------------- password */
  function wirePassword() {
    const form = $("#pwForm");
    if (!form) return;
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const errBox = $("#pwErr");
      errBox.classList.add("hidden");
      const btn = $("#pwGo");
      const identifier = $("#pwId").value.trim();
      const password = $("#pwPw").value;
      if (!identifier || !password) return err(errBox, "Enter your mobile or email and password.");
      busy(btn, true);
      try {
        done(await post("/api/auth/login", { identifier: identifier, password: password }));
      } catch (ex) {
        err(errBox, (ex.status === 401 || ex.code === "bad_credentials")
          ? "Wrong mobile or password. Check both — and note the password is case-sensitive."
          : ex.message);
      } finally { busy(btn, false); }
    });
  }

  /* ?dev=1 on the url reveals one-tap test-account pills so a helper never has
     to type the demo password on a phone keyboard (it is case-sensitive). */
  function wireDevFill() {
    if ((location.search || "").indexOf("dev=1") < 0) return;
    const host = $("#devFill");
    if (!host) return;
    host.classList.remove("hidden");
    host.querySelectorAll("[data-fill]").forEach((p) => {
      p.addEventListener("click", () => {
        const id = $("#pwId");
        const pw = $("#pwPw");
        if (!id || !pw) return;
        id.value = p.dataset.fill;
        pw.value = "scan2go123";
        $("#pwGo").click();
      });
    });
  }

  /* ----------------------------------------------------------------- signup */
  function wireSignup() {
    const form = $("#suForm");
    if (!form) return;
    const pw = $("#suPw");
    pw.addEventListener("input", () => {
      const v = pw.value;
      const score =
        (v.length >= 8 ? 1 : 0) + (/[A-Za-z]/.test(v) ? 1 : 0) + (/\d/.test(v) ? 1 : 0) + (v.length >= 12 ? 1 : 0);
      const bar = $("#pwBar");
      bar.style.width = Math.min(100, score * 25) + "%";
      bar.className = ["", "w1", "w2", "w3", "w4"][score];
      $("#pwHint").textContent = score >= 3
        ? "Good password."
        : "Use at least 8 characters with a letter and a number.";
    });

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const errBox = $("#suErr");
      errBox.classList.add("hidden");
      const btn = $("#suGo");
      const phone = $("#suPhone").value.replace(/\D/g, "");
      const payload = {
        full_name: $("#suName").value.trim(),
        phone: phone,
        email: $("#suMail").value.trim() || null,
        password: $("#suPw").value,
      };
      if (!payload.full_name) return err(errBox, "Please enter your name.");
      if (phone.length !== 10) return err(errBox, "Enter a valid 10 digit mobile number.");
      if (payload.password.length < 8) return err(errBox, "Password must be at least 8 characters.");
      busy(btn, true);
      try {
        done(await post("/api/auth/signup", payload));
      } catch (ex) { err(errBox, ex.message); } finally { busy(btn, false); }
    });
  }

  /* ------------------------------------------------------------------ boot */
  function startLogin() {
    mark();
    S.ripple(document);
    guard();
    wireOtp();
    wirePassword();
    wireSignup();
    wireDevFill();
    S.wirePasswordToggles();
    loadMethods();

    const back = $("#btnBack");
    if (back) back.innerHTML = icon("arrowLeft");
    const g = $("#btnGoogle");
    if (g) g.addEventListener("click", () => googleSignIn($("#authErr") || $("#suErr")));
    const a = $("#btnApple");
    if (a) a.addEventListener("click", () => appleSignIn($("#authErr")));
    S.registerSW();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", startLogin);
  else startLogin();

  function get(path) { return S.get(path); }
})();