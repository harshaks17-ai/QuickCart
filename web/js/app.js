/* Scan2Go customer application - Daylight */
(function () {
  "use strict";

  const { $, $$, el, get, post, put, money, rupee, date, timeLeft, toast, icon, session } = S;

  const GOOGLE_CLIENT_ID = "";
  const state = {
    view: null,
    cities: [],
    city: null,
    stores: [],
    store: null,
    branch: null,
    cart: null,
    mode: "online",
    scanner: null,
    cameraOn: false,
    facing: "environment",
    streamAspect: 0,
    lastCode: "",
    lastScanAt: 0,
    pendingOrder: null,
    payPoll: null,
    passTimer: null,
    otpPhone: "",
    rating: 0,
  };

  /* ================================================================ splash */
  /* First visit plays the full intro (tile pops, ring draws, bars grow,
     beam sweeps, wordmark rises). Repeat visits show the finished logo
     straight away and only keep the beam moving. Tapping the logo replays. */
  function runSplash() {
    let seen = false;
    try { seen = localStorage.getItem("qc-intro-seen") === "1"; } catch (e) { /* private mode */ }
    if (!seen) {
      try { localStorage.setItem("qc-intro-seen", "1"); } catch (e) { /* ignore */ }
    }

    $("#splashMark").innerHTML = seen
      ? S.logo({ id: "sp", spin: false })
      : S.logo({ id: "sp", anim: true });
    $("#authMark").innerHTML = S.logo({ id: "au", spin: false });

    const splash = $("#splash");
    splash.classList.toggle("seen", seen);
    $("#splashMark").addEventListener("click", () => {
      try { localStorage.removeItem("qc-intro-seen"); } catch (e) { /* ignore */ }
      location.reload();
    });

    const steps = ["Waking the scanners", "Loading store catalogue", "Securing the payment line", "Ready"];
    let i = 0;
    const tick = setInterval(() => {
      i = (i + 1) % steps.length;
      const node = $("#splashStep");
      if (node) node.textContent = steps[i];
    }, 520);
    return new Promise((resolve) => {
      setTimeout(() => {
        clearInterval(tick);
        splash.classList.add("done");
        // take it out of the layout once faded, otherwise its animated bar can
        // leave a couple of phantom pixels of horizontal scroll behind
        setTimeout(() => { splash.style.display = "none"; resolve(); }, 520);
      }, seen ? 1000 : 2800);
    });
  }

  /* ================================================================ views */
  /* One browser history entry per screen. The first screen replaces the
     entry the app loaded at, so the very first hardware back exits the app
     cleanly instead of stepping through a phantom screen. Every deeper
     navigation pushes, so the phone's back button (or the in-app arrow)
     walks the picker, the scanner, the cart and the bill in reverse order. */
  let viewDepth = 0; // which of our history entries is on screen right now

  function goBack() {
    // pickers are top-level: never bounce back to the location page; city
    // changes happen only from the profile.
    if (state.view === "cities" || state.view === "stores") {
      if (state.view === "stores") show("profile");
      return;
    }
    // the browser stack is the only stack: one back() and the popstate
    // handler lands us on the screen we came from. At the root there is
    // nothing behind this screen — the hardware button leaves the app.
    if (viewDepth > 0) {
      try { history.back(); } catch (e) {}
      return;
    }
    if (state.view !== "cities" && state.view !== "auth") show("cities");
  }

  /* The browser or the phone back button moved us. */
  window.addEventListener("popstate", (e) => {
    const st = e.state || {};
    if (typeof st.i !== "number" || !st.v) return; // entry before the app: let it go
    viewDepth = st.i;
    let target = st.v;
    // a placed order has no "pay again" story: backing out of the bill goes
    // to the scanner rather than re-entering the finished payment screens
    if ((target === "pay" || target === "checkout") && state.view === "bill") target = "scan";
    if (target === state.view) return;
    show(target, true);
  });

  function show(name, fromPop, opts) {
    const next = $("#view-" + name);
    if (!next) return;
    if (state.view === name) return;

    const prev = state.view ? $("#view-" + state.view) : null;
    if (prev) {
      prev.classList.add("leaving");
      setTimeout(() => prev.classList.remove("active", "leaving"), 250);
    }

    if (!fromPop) {
      try {
        if (!prev) {
          // first screen after load: own the entry, depth 0
          history.replaceState({ v: name, i: 0 }, "", location.pathname + "?v=" + name);
          viewDepth = 0;
        } else if (opts && opts.replace) {
          // a screen that must not re-appear on back (signed in, placed an
          // order): overwrite the current entry instead of pushing
          history.replaceState({ v: name, i: viewDepth }, "", location.pathname + "?v=" + name);
        } else {
          history.pushState({ v: name, i: viewDepth + 1 }, "", location.pathname + "?v=" + name);
          viewDepth += 1;
        }
      } catch (e) { /* history unavailable */ }
    }

    // activate after the outgoing view is gone, and let layout settle
    const activate = () => {
      next.classList.add("active");
      window.scrollTo({ top: 0 });
      onViewReady(name);
    };
    if (prev) setTimeout(activate, 140);
    else activate();

    state.view = name;
    $("#topbar").hidden = !isSignedIn();
    syncBackButton();
    stopTimers();
  }

  /* The back arrow is only shown when the browser stack actually has a screen
     behind this one AND we are not on a top-level picker (city/store), since
     those are reached only from the profile and must not bounce back to the
     location page. */
  function syncBackButton() {
    const btn = $("#btnBackTop");
    if (!btn) return;
    const picker = state.view === "cities" || state.view === "stores";
    btn.hidden = picker || viewDepth === 0;
  }

  /* The top bar always describes where you are right now. Long supermarket
     names step their font down to fit instead of reading "Vijetha Super…". */
  function setBar(title, sub) {
    const t = $("#barTitle");
    t.textContent = title || "QuickCart";
    $("#barSub").textContent = sub || "";
    t.classList.remove("bar-compact", "bar-tiny");
    if (t.offsetParent && t.scrollWidth > t.clientWidth + 1) {
      t.classList.add("bar-compact");
      if (t.scrollWidth > t.clientWidth + 1) t.classList.add("bar-tiny");
    }
  }

  function barFor(name) {
    if (name === "scan") {
      return [state.store ? state.store.name : "QuickCart", state.branch ? state.branch.name : ""];
    }
    if (name === "branches") return [state.store ? state.store.name : "QuickCart", "Choose a location"];
    if (name === "stores") return [state.city ? state.city.name : "QuickCart", "Choose a store"];
    if (name === "checkout") return [state.branch ? state.branch.name : "QuickCart", "Review and pay"];
    if (name === "orders") return ["My orders", state.branch ? state.branch.store || "" : ""];
    if (name === "profile") {
      const u = session.user || {};
      return [u.full_name || "Profile", u.phone ? "+91 " + u.phone : u.email || ""];
    }
    if (name === "bill") return [state.branch ? state.branch.name : "QuickCart", "Digital bill"];
    return ["QuickCart", "Choose your city"];
  }

  function onViewReady(name) {
    setBar.apply(null, barFor(name));
    if (name === "cities") loadCities();
    if (name === "stores") renderStores();
    if (name === "branches") renderBranchView();
    if (name === "checkout") renderCheckout();
    if (name === "orders") loadOrders();
    if (name === "bill") renderBill();
    if (name === "profile") renderProfile();
    if (name === "auth") resetAuthErrors();
    if (name === "scan") {
      // the camera can only start once the view is actually laid out
      stopCamera();
      observeFrame();
      requestAnimationFrame(() => requestAnimationFrame(() => startCamera()));
    } else {
      stopCamera();
    }
  }

  function stopTimers() {
    if (state.payPoll) { clearInterval(state.payPoll); state.payPoll = null; }
    if (state.passTimer) { clearInterval(state.passTimer); state.passTimer = null; }
    if (state.billPoll) { clearInterval(state.billPoll); state.billPoll = null; }
  }

  function isSignedIn() {
    return !!(session.access && session.user && session.user.role === "customer");
  }

  /* ================================================================== boot */
  async function boot() {
    S.ripple(document);
    icons();
    wireAuth();
    wireCities();
    wireStores();
    wireScan();
    wireCheckout();
    wireBill();
    wireProfile();
    wireNav();

    let me = null;
    if (session.access) {
      try {
        me = await get("/api/auth/me");
      } catch (e) {
        // A network blip at launch must not log the shopper out: the phone is
        // offline for a second far too often, and re-signing-in every time is
        // the exact behaviour that made the app feel broken. A dead or revoked
        // token answers 401/403 — that is the case that clears the session.
        if (e && (e.status === 401 || e.status === 403)) session.clear();
        else if (session.user) me = session.user;
      }
    }

    await runSplash();

    if (me) await onSignedIn(me);
    else show("auth");

    loadAuthMethods();
    S.registerSW();

    window.addEventListener("s2g:signed-out", () => {
      stopCamera();
      session.clear();
      toast("Please sign in again", "info");
      show("auth", false, { replace: true });
    });
  }

  function icons() {
    const simple = {
      "#btnBackTop": "arrowLeft", "#btnOrders": "history",
      "#modalX": "x", "#btnPay": "shield",
      "#citySearchIcon": "search", "#storeSearchIcon": "search",
      "#citySearchClear": "x",
      "#pfOrdersIc": "receipt", "#pfStoreIc": "pin", "#pfHelpIc": "info", "#pfOutIc": "logout",
      "#pfChev1": "arrowRight", "#pfChev2": "arrowRight", "#pfChev3": "arrowRight", "#pfChev4": "arrowRight",
      "#scanClose": "x",
      ".rc-pin": "pin", ".rc-go": "arrowRight",
    };
    Object.keys(simple).forEach((sel) => {
      const node = $(sel);
      if (node) node.innerHTML = icon(simple[sel]);
    });

    const av = $("#btnProfile");
    const user = session.user;
    av.innerHTML = user
      ? '<span class="av-text">' + esc(initials(user.full_name || user.email || user.phone)) + "</span>"
      : icon("user");

    $("#btnFlip").innerHTML = icon("camera") + "<span>Flip</span>";
    $("#btnManual").innerHTML = icon("keyboard") + "<span>Type code</span>";
    $("#btnCheckout").innerHTML = icon("bolt") + "<span>Checkout</span>";
    $("#btnPay").innerHTML = icon("shield") + "<span>Pay securely</span>";
    $("#btnPdf").innerHTML = icon("download") + "<span>PDF</span>";
    $("#btnNewScan").innerHTML = icon("scan") + "<span>Scan again</span>";
    $("#btnBillOrders").innerHTML = icon("history") + "<span>My orders</span>";
    $("#btnRefreshPass").innerHTML = icon("refresh") + "<span>Refresh pass</span>";
    $("#btnSimPay").innerHTML = icon("bolt") + "<span>Pay now</span>";
    $("#btnCancelPay").innerHTML = icon("x") + "<span>Cancel payment</span>";
    $("#btnOtpSend").innerHTML = icon("send") + "<span>Send OTP</span>";
    $("#btnOtpVerify").innerHTML = icon("checkCircle") + "<span>Verify and continue</span>";
    $("#icShield").innerHTML = icon("shield");
    $("#icLock").innerHTML = icon("lock");
    $("#icClock").innerHTML = icon("clock");
    $("[data-ic='card']").innerHTML = icon("card");
    $("[data-ic='cash']").innerHTML = icon("cash");

    const rating = $("#fbRating");
    if (rating && !rating.childElementCount) {
      for (let i = 1; i <= 5; i++) {
        const btn = el("button", {
          class: "star", type: "button", "data-star": i,
          "aria-label": i + " star" + (i > 1 ? "s" : ""),
          html: icon("starO"),
        });
        btn.addEventListener("click", () => setRating(i));
        rating.appendChild(btn);
      }
    }
  }

  function setRating(n) {
    state.rating = n;
    $$("#fbRating .star").forEach((s) => s.classList.toggle("on", Number(s.dataset.star) <= n));
  }

  /* ================================================================= auth */
  async function loadAuthMethods() {
    try {
      const m = await get("/api/auth/methods");
      $("#btnGoogle").classList.toggle("unavailable", !m.google);
      $("#btnApple").classList.toggle("unavailable", !m.apple);
      $("#btnGoogle").title = m.google ? "Sign in with Google" : "Google sign-in is not configured on this server";
      $("#btnApple").title = m.apple ? "Sign in with Apple" : "Apple sign-in is not configured on this server";
    } catch (e) { /* defaults are fine */ }
  }

  function resetAuthErrors() {
    $("#authErr").classList.add("hidden");
  }

  function authError(message) {
    const box = $("#authErr");
    box.textContent = message;
    box.classList.remove("hidden");
  }

  function wireAuth() {
    $("#phInput").addEventListener("input", (e) => {
      const digits = e.target.value.replace(/\D/g, "").slice(0, 10);
      e.target.value = digits.length > 5 ? digits.slice(0, 5) + " " + digits.slice(5) : digits;
    });

    $("#btnOtpSend").addEventListener("click", sendOtp);
    $("#btnOtpVerify").addEventListener("click", verifyOtp);
    $("#otpInput").addEventListener("keydown", (e) => { if (e.key === "Enter") verifyOtp(); });
    $("#btnOtpBack").addEventListener("click", () => {
      $("#otpStep").classList.add("hidden");
      $("#phoneStep").classList.remove("hidden");
    });

    $("#btnPwLogin").addEventListener("click", passwordLogin);
    $("#pwPw").addEventListener("keydown", (e) => { if (e.key === "Enter") passwordLogin(); });
    $("#btnSignup").addEventListener("click", signUp);

    S.wirePasswordToggles();

    /* ?dev=1: one-tap test accounts so a helper never has to type the demo
       password on a phone keyboard (it is case-sensitive). */
    if ((location.search || "").indexOf("dev=1") >= 0) {
      const host = $("#devFill");
      if (host) {
        host.classList.remove("hidden");
        host.querySelectorAll("[data-fill]").forEach((p) => {
          p.addEventListener("click", () => {
            $("#pwId").value = p.dataset.fill;
            $("#pwPw").value = "scan2go123";
            passwordLogin();
          });
        });
      }
    }

    $("#btnGoogle").addEventListener("click", googleSignIn);
    $("#btnApple").addEventListener("click", appleSignIn);
  }

  async function sendOtp() {
    const phone = $("#phInput").value.replace(/\D/g, "");
    resetAuthErrors();
    if (phone.length !== 10) return authError("Enter a valid 10 digit mobile number.");
    busy($("#btnOtpSend"), true);
    try {
      const res = await post("/api/auth/otp/request", { phone: phone });
      state.otpPhone = phone;
      $("#otpPhone").textContent = res.phone_masked;
      $("#otpInput").value = "";
      $("#phoneField").classList.add("hidden");
      $("#otpStep").classList.remove("hidden");
      $("#otpDev").classList.toggle("hidden", !res.dev_code);
      if (res.dev_code) $("#otpDev").textContent = "Development server: your code is " + res.dev_code;
      $("#otpInput").focus();
    } catch (err) {
      authError(err.message);
    } finally {
      busy($("#btnOtpSend"), false);
    }
  }

  async function verifyOtp() {
    const code = $("#otpInput").value.replace(/\D/g, "");
    resetAuthErrors();
    if (code.length < 4) return authError("Enter the code we sent you.");
    busy($("#btnOtpVerify"), true);
    try {
      const tokens = await post("/api/auth/otp/verify", { phone: state.otpPhone, code: code });
      session.save(tokens);
      toast("Signed in", "ok");
      onSignedIn(tokens.user);
    } catch (err) {
      authError(err.message);
    } finally {
      busy($("#btnOtpVerify"), false);
    }
  }

  async function passwordLogin() {
    resetAuthErrors();
    const identifier = $("#pwId").value.trim();
    const password = $("#pwPw").value;
    if (!identifier || !password) return authError("Enter your mobile or email and password.");
    busy($("#btnPwLogin"), true);
    try {
      const tokens = await post("/api/auth/login", { identifier: identifier, password: password });
      session.save(tokens);
      icons();
      toast("Welcome back", "ok");
      onSignedIn(tokens.user);
    } catch (err) {
      authError((err.status === 401 || err.code === "bad_credentials")
        ? "Wrong mobile or password. Check both — and note the password is case-sensitive."
        : err.message);
    } finally {
      busy($("#btnPwLogin"), false);
    }
  }

  async function signUp() {
    resetAuthErrors();
    const payload = {
      full_name: $("#suName").value.trim(),
      phone: $("#suPhone").value.replace(/\D/g, ""),
      email: $("#suMail").value.trim() || null,
      password: $("#suPw").value,
    };
    if (!payload.full_name || payload.phone.length !== 10 || payload.password.length < 8) {
      return authError("Name, a 10 digit mobile and an 8 character password are needed.");
    }
    busy($("#btnSignup"), true);
    try {
      const tokens = await post("/api/auth/signup", payload);
      session.save(tokens);
      icons();
      toast("Account created", "ok");
      onSignedIn(tokens.user);
    } catch (err) {
      authError(err.message);
    } finally {
      busy($("#btnSignup"), false);
    }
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

  async function googleSignIn() {
    resetAuthErrors();
    if (!GOOGLE_CLIENT_ID) {
      return authError("Google sign-in is not configured on this server yet.");
    }
    try {
      await loadGoogleScript();
      window.google.accounts.id.initialize({
        client_id: GOOGLE_CLIENT_ID,
        callback: async (resp) => {
          try {
            const tokens = await post("/api/auth/oauth/google", { id_token: resp.credential });
            session.save(tokens);
            icons();
            toast("Signed in with Google", "ok");
            onSignedIn(tokens.user);
          } catch (err) { authError(err.message); }
        },
      });
      window.google.accounts.id.renderButton($("#googleIdentity"), { theme: "outline", size: "large" });
      window.google.accounts.id.prompt();
    } catch (err) {
      authError(err.message);
    }
  }

  async function appleSignIn() {
    resetAuthErrors();
    try {
      const res = await get("/api/auth/apple/authorize");
      window.location.href = res.url;
    } catch (err) {
      authError(err.message);
    }
  }

async function onSignedIn(user, silent) {
  if (!user || user.role !== "customer") {
    // a store or admin account opened the customer app: send it home rather
    // than showing a sign-in screen they cannot get past
    if (user && (user.role === "store" || user.role === "admin" || user.role === "gate" || user.role === "cashier")) {
      location.href = user.role === "store" ? "/staff.html"
        : user.role === "admin" ? "/admin.html"
        : user.role === "gate" ? "/exit.html"
        : "/cash.html";
      return;
    }
    session.clear();
    authError("This app is for customer accounts.");
    show("auth");
    return;
  }
  $("#topbar").hidden = false;
  icons();
  // A saved location is restored automatically so the city/store picker is
  // not shown again; it can only be changed from the profile page.
  await checkSavedLocation();
  if (resumeData) {
    await continueAtSavedLocation();
    return;
  }
  show("cities", false, { replace: true });
}

  function wireNav() {
    $("#btnBackTop").addEventListener("click", goBack);
    $("#btnProfile").addEventListener("click", () => show("profile"));
    $("#btnOrders").addEventListener("click", () => show("orders"));
    $("#coChangeBranch").addEventListener("click", () => { forgetLocation(); show("cities"); });
    $("#btnCancelPay").addEventListener("click", goBack);
    $("#btnBillOrders").addEventListener("click", () => show("orders"));
    $("#scanClose").addEventListener("click", () => { stopCamera(); show(state.store ? "branches" : "cities"); });
    $("#btnNewScan").addEventListener("click", async () => {
      try {
        state.cart = await post("/api/cart/select-branch", { branch_id: session.branch.id });
      } catch (e) {}
      renderCart();
      show("scan");
    });
    const scrim = $(".modal-scrim");
    if (scrim) scrim.addEventListener("click", closeModal);
    $("#modalX").addEventListener("click", closeModal);
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeModal(); });
  }

  /* ============================================================== cities */
  function wireCities() {
    const input = $("#citySearch");
    let timer = null;
    input.addEventListener("input", () => {
      $("#citySearchClear").classList.toggle("hidden", !input.value);
      clearTimeout(timer);
      timer = setTimeout(() => runSearch(input.value.trim()), 220);
    });
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") runSearch(input.value.trim()); });
    $("#citySearchClear").addEventListener("click", () => {
      input.value = "";
      $("#citySearchClear").classList.add("hidden");
      runSearch("");
    });
    $("#resumeCard").addEventListener("click", continueAtSavedLocation);
  }

  async function runSearch(q) {
    const results = $("#searchResults");
    if (!q) {
      results.classList.add("hidden");
      S.clear(results);
      renderCities();
      return;
    }
    try {
      const res = await get("/api/stores/search?q=" + encodeURIComponent(q));
      S.clear(results);
      results.classList.remove("hidden");
      if (!res.cities.length && !res.stores.length) {
        results.appendChild(el("div", { class: "card card-pad center-text text-dim", text: "No city or store matches that." }));
      }
      if (res.cities.length) {
        results.appendChild(el("p", { class: "label", text: "Cities" }));
        const row = el("div", { class: "chip-row" });
        res.cities.forEach((city) => {
          const chip = el("button", { class: "city-chip", type: "button", text: city });
          chip.addEventListener("click", () => pickCityByName(city));
          row.appendChild(chip);
        });
        results.appendChild(row);
      }
      if (res.stores.length) {
        results.appendChild(el("p", { class: "label mt-16", text: "Stores" }));
        const stack = el("div", { class: "stack gap-10" });
        res.stores.forEach((store) => stack.appendChild(storeRow(store, cityFor(store))));
        results.appendChild(stack);
      }
    } catch (err) {
      toast(err.message, "err");
    }
  }

  function cityFor(store) {
    const names = (store.branches || []).map((b) => b.city);
    for (let i = 0; i < names.length; i++) {
      if ((store.branches[i].city || "").toLowerCase() === ($("#citySearch").value || "").toLowerCase()) return store.branches[i].city;
    }
    return names[0] || "";
  }

  async function loadCities() {
    const host = S.clear($("#cityGrid"));
    host.appendChild(el("div", { class: "skeleton", style: "height:74px" }));
    host.appendChild(el("div", { class: "skeleton", style: "height:74px" }));
    try {
      state.cities = await get("/api/cities");
      renderCities();
    } catch (err) {
      S.clear(host);
      host.appendChild(el("p", { class: "text-dim", text: err.message }));
    }
  }

  function renderCities() {
    const host = S.clear($("#cityGrid"));
    if (!state.cities.length) {
      host.innerHTML = "";
      host.appendChild(el("div", { class: "card card-pad center-text text-dim", text: "Could not load the city list. Pull down to refresh." }));
      return;
    }
    /* states that actually have stores lead the page */
    const groups = {};
    state.cities.forEach((c) => {
      const bucket = c.state || "Other";
      groups[bucket] = groups[bucket] || { cities: [], stores: 0 };
      groups[bucket].cities.push(c);
      groups[bucket].stores += c.store_count || 0;
    });
    const buckets = Object.keys(groups).sort((a, b) => {
      if ((groups[b].stores > 0) !== (groups[a].stores > 0)) return groups[b].stores - groups[a].stores;
      return a.localeCompare(b);
    });
    buckets.forEach((bucket) => {
      const g = groups[bucket];
      const hasStores = g.stores > 0;
      host.appendChild(el("p", {
        class: "label",
        html: esc(bucket) +
          '<span class="text-dim" style="margin-left:8px;font-weight:500">' +
          (hasStores ? g.stores + " store" + (g.stores > 1 ? "s" : "") : "no stores yet") +
          "</span>",
      }));
      const grid = el("div", { class: "city-grid-inner" });
      g.cities
        .sort((a, b) => (b.store_count || 0) - (a.store_count || 0) || a.name.localeCompare(b.name))
        .forEach((city) => {
          const n = city.store_count || 0;
          const card = el("button", { class: "city-card lift" + (n ? " has-stores" : ""), type: "button" });
          card.innerHTML =
            '<span class="city-ic">' + icon("pin") + "</span>" +
            '<span class="stack grow" style="min-width:0"><b>' + esc(city.name) + "</b>" +
            '<small class="text-dim">' +
            (n
              ? n + " store" + (n > 1 ? "s" : "") + " &middot; " + city.branch_count + " location" + (city.branch_count > 1 ? "s" : "")
              : "No stores available") +
            "</small></span>" +
            '<span class="chev">' + icon(n ? "arrowRight" : "clock") + "</span>";
          card.addEventListener("click", () => pickCity(city));
          grid.appendChild(card);
          S.tilt(card, 5);
        });
      host.appendChild(grid);
    });
  }

  function pickCity(city) {
    state.city = city;
    state.stores = city.stores || [];
    const nStores = state.stores.length;
    const nLocs = city.branch_count || 0;
    $("#stTitle").textContent = "Stores in " + city.name;
    $("#stBadge").textContent = nStores + (nStores === 1 ? " store" : " stores");
    $("#stHint").textContent = nLocs + (nLocs === 1 ? " location" : " locations") +
      " open. Pick the store you are shopping at.";
    setBar(city.name, city.state || "");
    renderStores();
    show("stores");
  }

  async function pickCityByName(name) {
    const list = state.cities.length ? state.cities : await get("/api/cities");
    const city = list.find((c) => c.name.toLowerCase() === name.toLowerCase()) || list[0];
    if (city) pickCity(city);
  }

  /* ============================================================== stores */
  function wireStores() {
    $("#storeSearch").addEventListener("input", (e) => {
      const q = e.target.value.trim().toLowerCase();
      $$("#storeList .store-row").forEach((row) => {
        row.classList.toggle("hidden", q && !row.dataset.name.includes(q));
      });
    });
  }

  function renderStores() {
    const host = S.clear($("#storeList"));
    if (!state.stores.length) {
      host.appendChild(el("div", { class: "card card-pad center-text text-dim", text: "No Scan2Go store in this city yet." }));
      return;
    }
    state.stores.forEach((store, i) => {
      const row = storeRow(store, state.city ? state.city.name : "", i);
      host.appendChild(row);
    });
  }

  function storeRow(store, city, i) {
    const row = el("button", {
      class: "store-row store-card lift enter",
      type: "button",
      dataset: { name: (store.name + " " + (store.code || "")).toLowerCase() },
      style: { "--bc": store.accent, "--bi": store.ink, animationDelay: (i || 0) * 55 + "ms" },
    });
    const all = (store.branches || []).filter((b) => b.is_active);
    const local = all.filter((b) => !city || b.city === city);
    const shown = local.length ? local : all;
    const here = local.length > 0;
    const tills = shown.reduce((n, b) => n + (b.counter_count || 1), 0);
    const short = (b) => b.name.replace(new RegExp("^" + store.name + "\\s*", "i"), "");
    const pills = shown.slice(0, 3).map((b) => '<span class="sc-pill">' + esc(short(b)) + "</span>");

    row.innerHTML =
      '<span class="sc-sheen" aria-hidden="true"></span>' +
      '<span class="sc-head">' +
      S.emblem(store, "store-logo sc-logo") +
      '<span class="stack grow" style="min-width:0">' +
      '<b class="title-md truncate">' + esc(store.name) + "</b>" +
      '<small class="text-dim truncate">' + esc(store.tagline || "") + "</small>" +
      "</span>" +
      '<span class="sc-chev">' + icon("arrowRight") + "</span>" +
      "</span>" +
      '<span class="sc-tags">' +
      '<span class="sc-tag is-strong">' + shown.length + (shown.length === 1 ? " location" : " locations") +
      (here && city ? " in " + esc(city) : "") + "</span>" +
      '<span class="sc-tag">' + tills + " billing counter" + (tills === 1 ? "" : "s") + "</span>" +
      '<span class="sc-tag is-live">Scan &amp; pay</span>' +
      "</span>" +
      '<span class="sc-branches"><span class="sc-br-label">' +
      (here ? "Popular here" : "Locations") + "</span><span class=\"sc-pills\">" + pills.join("") +
      (shown.length > 3 ? '<span class="sc-pill is-more">+' + (shown.length - 3) + "</span>" : "") +
      "</span></span>" +
      '<span class="sc-cta">See locations' + icon("arrowRight") + "</span>";

    row.setAttribute("aria-label", store.name + ", " + shown.length + " locations");
    row.addEventListener("click", () => {
      state.store = store;
      S.brandVars(store);
      renderBranchView();
      show("branches");
    });
    S.tilt(row, 4);
    return row;
  }

  /* ============================================================ branches */
  function renderBranchView() {
    const store = state.store;
    if (!store) return;
    S.brandVars(store);
    const hero = $("#brHero");
    hero.innerHTML =
      S.emblem(store, "store-hero-logo") +
      '<span class="stack grow" style="min-width:0"><b class="title-md">' + esc(store.name) + "</b>" +
      '<small class="text-dim">' + esc(store.tagline || "") + "</small></span>";
    hero.style.setProperty("--bc", store.accent);

    const city = state.city ? state.city.name : "";
    const list = (store.branches || []).filter((b) => b.is_active && (!city || b.city === city));
    const host = S.clear($("#branchList"));
    (list.length ? list : (store.branches || []).filter((b) => b.is_active)).forEach((b, i) => {
      const row = el("button", { class: "branch-row lift enter", type: "button", style: { animationDelay: i * 55 + "ms" } });
const tills = (b.counter_count || 1);
      row.innerHTML =
        '<span class="br-pin">' + icon("pin") + "</span>" +
        '<span class="branch-info"><span class="branch-name">' + esc(b.name) + "</span>" +
        '<span class="branch-addr">' + esc(b.address) +
        "<br>" + esc(b.city) + " - " + esc(b.pincode) +
        ' &middot; <span class="mono">' + esc(b.code) + "</span></span></span>" +
        '<span class="branch-side"><span class="badge">' + tills +
        (tills === 1 ? " till" : " tills") + "</span>" +
        '<span class="branch-arrow">' + icon("arrowRight") + "</span></span>";
      row.addEventListener("click", () => chooseBranch(b));
      host.appendChild(row);
    });
  }

  async function chooseBranch(branch) {
    try {
      const cart = await post("/api/cart/select-branch", { branch_id: branch.id });
      state.cart = cart;
      state.branch = branch;
      // remember the choice so the app never asks again
      session.branch = {
        id: branch.id,
        name: branch.name,
        city: branch.city,
        store: state.store ? state.store.name : "",
        storeId: state.store ? state.store.id : null,
      };
      setBar(state.store ? state.store.name : "QuickCart", branch.name);
      renderCart();
      toast("Shopping at " + branch.name, "ok");
      show("scan");
    } catch (err) {
      toast(err.message, "err");
    }
  }

  /* The chosen location is a lasting preference: it lives in localStorage, so
     the picker is shown once. Profile -> "Change city or store", or signing
     out, is what clears it. */
  function forgetLocation() {
    session.branch = null;
    // the Continue card must not outlive the preference it was built from
    resumeData = null;
    renderResumeCard();
  }

  /* A chosen location is a lasting preference, and the picker always opens
     first: a fresh open must land on the choose-a-supermarket dashboard, never
     straight inside last time's store. The saved choice is surfaced as a
     one-tap Continue card. Only a branch that has genuinely disappeared from
     the catalogue is forgotten; a dropped connection must NOT erase the
     preference, the card simply stays and works offline. */
  let resumeData = null; // validated saved location awaiting a tap

  function renderResumeCard() {
    const card = $("#resumeCard");
    if (!card) return;
    const saved = resumeData
      ? (resumeData.offline ? resumeData.saved : resumeData.branch)
      : session.branch;
    if (!saved) { card.classList.add("hidden"); return; }
    $("#resumeBranch").textContent = saved.name || "";
    $("#resumeStore").textContent = [saved.store || "", saved.city || ""].filter(Boolean).join(" · ");
    $("#resumeKicker").textContent = resumeData && resumeData.offline
      ? "You are offline — shopping saved anyway"
      : "Pick up where you shopped last time";
    card.classList.remove("hidden");
  }

  async function checkSavedLocation() {
    resumeData = null;
    const saved = session.branch;
    if (!saved || !saved.id) { renderResumeCard(); return; }

    let stores;
    try {
      stores = await get("/api/stores");
    } catch (e) {
      // cannot check: keep the preference and offer to continue, which will
      // recover on its own once the connection is back
      resumeData = { saved, offline: true };
      renderResumeCard();
      return;
    }

    for (const store of stores || []) {
      const hit = (store.branches || []).find((b) => b.id === saved.id);
      if (hit) {
        // the preference stores its own copy of the store name; refresh both
        resumeData = { branch: hit, store, saved: Object.assign({}, saved, { store: store.name }) };
        break;
      }
    }
    if (!resumeData) {
      // the branch was removed from the catalogue: that is a real change, so
      // the old preference is worthless and no card is offered
      forgetLocation();
    }
    renderResumeCard();
  }

  async function continueAtSavedLocation() {
    const card = $("#resumeCard");
    if (!resumeData) await checkSavedLocation();
    if (!resumeData || (card && card.dataset.busy)) return;
    if (card) { card.dataset.busy = "1"; card.classList.add("busy"); }
    try {
      if (resumeData.offline) {
        resumeOffline(resumeData.saved);
      } else {
        const { branch, store } = resumeData;
        state.store = store;
        state.branch = branch;
        state.city = { name: branch.city };
        S.brandVars(store);
        setBar(store.name, branch.name);
        // the basket may have been converted to an order last session; a
        // failure here is not a reason to throw away the location
        try {
          state.cart = await get("/api/cart");
        } catch (e) {
          try {
            state.cart = await post("/api/cart/select-branch", { branch_id: branch.id });
          } catch (e2) { state.cart = null; }
        }
        renderCart();
        toast("Shopping at " + branch.name, "ok");
      }
      resumeData = null;
      renderResumeCard();
      show("scan");
    } catch (err) {
      toast(err.message, "err");
    } finally {
      if (card) { delete card.dataset.busy; card.classList.remove("busy"); }
    }
  }

  function resumeOffline(saved) {
    state.branch = {
      id: saved.id, name: saved.name, city: saved.city,
      address: "", pincode: "", code: "", is_active: true, counter_count: 1,
    };
    state.store = saved.store ? { id: saved.storeId, name: saved.store, accent: "#FF5A1F" } : null;
    state.city = { name: saved.city };
    setBar(saved.store || "QuickCart", saved.name);
    renderCart();
  }

  /* ============================================================== scanner */
  function wireScan() {
    $("#btnFlip").addEventListener("click", () => {
      state.facing = state.facing === "environment" ? "user" : "environment";
      stopCamera();
      startCamera();
    });
    $("#btnManual").addEventListener("click", openManualEntry);
  }

  /* html5-qrcode drives its own video element. It maps its scan box onto the
     stream with a plain stretch of that element's box, while our reticle is
     drawn over the frame. Those two rectangles only describe the same piece of
     the stream when the element's box has the stream's own aspect ratio, so the
     mount is letterboxed inside the 4:3 frame to match whatever the device
     actually opened. Real phones hand back 16:9 even when 4:3 is asked for. */

  /* The live camera viewport inside the frame: the mount box at the stream's
     aspect, centred. */
  function cameraBox() {
    const frame = $("#scanFrame");
    const fw = frame ? frame.clientWidth : 0;
    const fh = frame ? frame.clientHeight : 0;
    const sa = state.streamAspect || 4 / 3;
    let w = fw;
    let h = fw / sa;
    if (h > fh) { h = fh; w = fh * sa; }
    return { fw: fw, fh: fh, w: Math.round(w), h: Math.round(h), left: Math.round((fw - w) / 2), top: Math.round((fh - h) / 2) };
  }

  /* Size and place the mount so its box has the stream's aspect. Without this
     the video is cover-cropped to 4:3 while the scanner samples a stretched
     copy of the full stream, and the two drift apart on any 16:9 device. */
  function fitCameraToStream(mount, vp) {
    mount.style.left = vp.left + "px";
    mount.style.top = vp.top + "px";
    mount.style.width = vp.w + "px";
    mount.style.height = vp.h + "px";
  }

  /* The scan box, in mount coordinates. */
  function qrboxSize() {
    const vp = cameraBox();
    const boxW = Math.max(160, Math.round(vp.w * 0.8));
    const boxH = Math.max(100, Math.round(boxW * 0.62));
    const w = Math.min(boxW, vp.w - 20);
    const h = Math.min(boxH, vp.h - 30);
    return { w: w, h: h, top: Math.round((vp.h - h) / 2), left: Math.round((vp.w - w) / 2) };
  }

  /* The reticle is drawn inside the frame, so its top must include the mount's
     own offset within that frame. */
  function paintReticle(box, mount) {
    const frame = $("#scanFrame");
    if (!frame) return;
    const vp = cameraBox();
    frame.style.setProperty("--qr-w", box.w + "px");
    frame.style.setProperty("--qr-h", box.h + "px");
    frame.style.setProperty("--qr-top", (vp.top + box.top) + "px");
    // html5-qrcode draws its own highlight; hide it so only our reticle shows
    mount.style.setProperty("--hide-overlay", "1");
    frame.classList.add("aligned");
  }

  /* The shade sits over the mount, so it uses mount-local coordinates. */
  function alignScannerVideo(mount, box) {
    mount.style.setProperty("--qr-top", box.top + "px");
    mount.style.setProperty("--qr-h", box.h + "px");
    mount.style.setProperty("--qr-w", box.w + "px");
  }

  /* Keep the reticle locked to the frame whatever its size becomes. */
  let frameObserver = null;

  function observeFrame() {
    const frame = $("#scanFrame");
    const mount = $("#camMount");
    if (!frame || !mount) return;
    if (frameObserver) frameObserver.disconnect();
    const repaint = () => {
      if (!frame.clientWidth || !frame.clientHeight) return;
      fitCameraToStream(mount, cameraBox());
      const box = qrboxSize();
      paintReticle(box, mount);
      if (state.cameraOn) alignScannerVideo(mount, box);
    };
    if (window.ResizeObserver) {
      frameObserver = new ResizeObserver(repaint);
      frameObserver.observe(frame);
    }
    window.addEventListener("orientationchange", () => setTimeout(repaint, 220));
    repaint();
  }

  async function startCamera() {
    if (state.cameraOn) return;
    const mount = $("#camMount");
    const frame = $("#scanFrame");
    if (!mount || !frame) return;

    // the container must have a real size before the scanner starts
    if (!frame.clientWidth || !frame.clientHeight) {
      setTimeout(startCamera, 120);
      return;
    }
    if (!("Html5Qrcode" in window)) {
      scanStatus("Scanner library did not load. Use Type code.", "err");
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      scanStatus("Camera needs a secure (https) connection.", "err");
      return;
    }

    // "exact" makes the browser reject the request outright when a device
    // cannot promise that facing mode, which kills the camera on plenty of
    // phones. Ask for it as a preference, then take whatever is offered.
    const constraints = { facingMode: state.facing === "user" ? "user" : "environment" };

    const box = qrboxSize();
    fitCameraToStream(mount, cameraBox());
    paintReticle(box, mount);

    try {
      state.scanner = new Html5Qrcode("camMount", { verbose: false });
      await state.scanner.start(constraints, camConfig(box), onScanSuccess, () => {});
    } catch (firstErr) {
      // a device that refuses the preferred facing mode still often has a usable
      // camera, so drop the preference and try again before giving up
      if (!/NotAllowed|Permission/i.test(String(firstErr && (firstErr.name || firstErr.message) || ""))) {
        try { state.scanner.clear(); } catch (e) { /* nothing mounted yet */ }
        try {
          state.scanner = new Html5Qrcode("camMount", { verbose: false });
          await state.scanner.start({ video: true }, camConfig(box), onScanSuccess, () => {});
        } catch (retryErr) {
          return reportCameraError(retryErr);
        }
      } else {
        return reportCameraError(firstErr);
      }
    }

    state.cameraOn = true;
    alignScannerVideo(mount, box);
    scanStatus("Point at a product barcode");
    await correctStreamAspect(mount);
  }

  function camConfig(box) {
    return { fps: 10, disableFlip: true, qrbox: { width: box.w, height: box.h } };
  }

  /* The device decides the real stream size; asking for 4:3 is only a hint.
     Once the video is live, measure it and, if it is not the aspect we laid the
     mount out for, restart once against the true aspect. Without this the
     scanner samples a stretched slice of the stream while the reticle marks a
     cover-cropped one, and on a 16:9 phone the two are nowhere near each other. */
  async function correctStreamAspect(mount) {
    const video = mount.querySelector("video");
    if (!video) return;

    const measure = () => {
      const w = video.videoWidth;
      const h = video.videoHeight;
      return w && h ? w / h : 0;
    };

    let sa = measure();
    if (!sa && video.readyState < 1) {
      await new Promise((resolve) => {
        const done = () => { video.removeEventListener("loadedmetadata", done); resolve(); };
        video.addEventListener("loadedmetadata", done);
        setTimeout(done, 1500);
      });
      sa = measure();
    }
    if (!sa) return;

    // a rounding-level difference is not worth a visible restart
    if (Math.abs(sa - (state.streamAspect || 4 / 3)) < 0.02) {
      state.streamAspect = sa;
      return;
    }

    state.streamAspect = sa;
    // the old scanner must be fully torn down before a new one claims the
    // same mount, or the replacement starts on a container still being cleared
    await stopCamera();
    fitCameraToStream(mount, cameraBox());
    const box = qrboxSize();
    paintReticle(box, mount);

    try {
      state.scanner = new Html5Qrcode("camMount", { verbose: false });
      await state.scanner.start(
        { facingMode: state.facing === "user" ? "user" : "environment" },
        camConfig(box),
        onScanSuccess,
        () => {}
      );
      state.cameraOn = true;
      alignScannerVideo(mount, box);
      scanStatus("Point at a product barcode");
    } catch (e) {
      reportCameraError(e);
    }
  }

  function reportCameraError(err) {
    state.cameraOn = false;
    const why = String((err && (err.name || err.message)) || "");
    if (/NotAllowed|Permission/i.test(why)) {
      scanStatus("Camera blocked. Allow it in your browser settings.", "err");
      toast("Camera permission was blocked. Allow camera for this site and retry.", "err", 5200);
    } else if (/NotFound|NotReadable/i.test(why)) {
      scanStatus("No camera found on this device.", "err");
      toast("No camera on this device. Use Type code instead.", "info", 4200);
    } else if (/Overconstrained/i.test(why)) {
      scanStatus("This camera cannot be used for scanning.", "err");
      toast("This device's camera cannot be opened. Use Type code instead.", "info", 4200);
    } else if (/secure|Insecure|https/i.test(why)) {
      scanStatus("Camera needs https. Open the secure link.", "err");
      toast("The camera only works over https.", "err", 5000);
    } else {
      scanStatus("Camera unavailable. Tap Type code instead.", "err");
    }
    console.warn("[scan2go] camera start failed:", err);
  }

  /* Re-try the camera after a permission change or a background/foreground cycle. */
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible" && state.view === "scan" && !state.cameraOn) {
      requestAnimationFrame(() => requestAnimationFrame(() => startCamera()));
    }
  });

  function stopCamera() {
    state.cameraOn = false;
    const s = state.scanner;
    state.scanner = null;
    if (!s) return Promise.resolve();
    // html5-qrcode throws synchronously when the scanner never started, and
    // stop() is async. Callers that immediately build a replacement scanner on
    // the same mount must await this, or the new scanner starts on a container
    // that is still being torn down.
    return Promise.resolve()
      .then(() => s.stop())
      .catch(() => {})
      .then(() => { try { s.clear(); } catch (e) { /* already gone */ } })
      .catch(() => {});
  }

  window.addEventListener("resize", () => {
    const mount = $("#camMount");
    if (!mount) return;
    const box = qrboxSize();
    paintReticle(box, mount);
    if (state.cameraOn) alignScannerVideo(mount, box);
  });

  function scanStatus(text, kind) {
    const node = $("#scanStatus");
    if (!node) return;
    $("#scanHintText").textContent = text;
    node.className = "scan-status" + (kind ? " " + kind : "");
  }

  function onScanSuccess(text) {
    const code = String(text || "").trim();
    if (!code) return;
    const now = Date.now();
    if (code === state.lastCode && now - state.lastScanAt < 2500) return;
    state.lastCode = code;
    state.lastScanAt = now;
    // a barcode already in the basket must never be added a second time
    if (state.cart && (state.cart.lines || []).some((l) => l.barcode === code)) {
      scanStatus("Already in your basket", "hit");
      toast("Already in your basket", "info", 1700);
      setTimeout(() => scanStatus("Point at a product barcode"), 2200);
      return;
    }
    addToCart(code, 1);
  }

  function openManualEntry() {
    openModal("Enter barcode", [
      '<div class="field"><label for="manualCode">Barcode number</label>',
      '<input class="input mono" id="manualCode" inputmode="numeric" placeholder="8901234567890" /></div>',
      '<button class="btn btn-primary btn-block" id="manualAdd" type="button">' + icon("plus") + "<span>Add to basket</span></button>",
      '<p class="hint">Printable test barcodes are at <a href="/barcodes.html" target="_blank" rel="noopener">/barcodes.html</a>.</p>',
    ].join(""));
    const input = $("#manualCode");
    setTimeout(() => input.focus(), 120);
    const submit = () => {
      const v = input.value.trim();
      if (!v) return;
      closeModal();
      onScanSuccess(v);
    };
    $("#manualAdd").addEventListener("click", submit);
    input.addEventListener("keydown", (e) => { if (e.key === "Enter") submit(); });
  }

  async function addToCart(code, qty) {
    scanStatus("Looking up " + code);
    let details = null;
    try {
      details = await post("/api/cart/scan", { barcode: code });
    } catch (e) {
      scanStatus(e.message, "err");
      toast(e.message, "err", 4200);
      setTimeout(() => scanStatus("Point at a product barcode"), 3000);
      return;
    }
    // show product details on scan — name, weight, batch dates
    const parts = [];
    if (details.name) parts.push(details.name);
    if (details.weight_g) parts.push(details.weight_g + " g");
    if (details.manufactured_date) parts.push("Mfg " + details.manufactured_date.slice(0, 10));
    if (details.expiry_date) parts.push("Exp " + details.expiry_date.slice(0, 10));
    scanStatus(parts.join(" · ") || "Found", "hit");
    renderScanDetail(details, false);
    try {
      const cart = await post("/api/cart/items", { barcode: code, qty: qty || 1 });
      state.cart = cart;
      const line = cart.lines.find((l) => l.barcode === code);
      if (line) toast(line.name + "  " + rupee(line.total_paise), "ok", 1700);
      renderScanDetail(details, true);
      renderCart(code);
      setTimeout(() => scanStatus("Point at a product barcode"), 2600);
    } catch (err) {
      if (err.code === "already_in_cart") {
        renderScanDetail(details, true);
        scanStatus("Already in your basket", "hit");
        toast("Already in your basket — use + to add more", "info", 2200);
        setTimeout(() => scanStatus("Point at a product barcode"), 2200);
        return;
      }
      renderScanDetail(details, false);
      scanStatus(err.message, "err");
      toast(err.message, "err", 4200);
      setTimeout(() => scanStatus("Point at a product barcode"), 3000);
    }
  }

  /* Persistent card of the last scanned product: what it is, how much it
     weighs, when it was made and when it expires. */
  function renderScanDetail(d, inBasket) {
    const card = $("#scanDetail");
    if (!card || !d) return;
    card.classList.remove("hidden");
    $("#sdName").textContent = d.name || "Unknown product";
    $("#sdSub").textContent = ((d.brand || "") + " · " + (d.barcode || "")).replace(/^ · | · $/g, "") || " ";
    $("#sdWeight").textContent = d.weight_g ? d.weight_g + " g" : "not listed";
    $("#sdMfg").textContent = d.manufactured_date ? d.manufactured_date.slice(0, 10) : "not listed";
    $("#sdExp").textContent = d.expiry_date ? d.expiry_date.slice(0, 10) : "not listed";
    $("#sdPrice").textContent = d.price_paise ? rupee(d.price_paise) : "-";
    const badge = $("#sdBadge");
    badge.textContent = inBasket ? "in basket" : "scanning…";
    badge.className = "badge " + (inBasket ? "badge-ok" : "badge-warn");
  }

  /* ================================================================= cart */
  function renderCart(pulseBarcode) {
    const cart = state.cart;
    if (!cart) return;
    $("#cartCount").textContent = cart.item_count;
    const totalNode = $("#sheetTotal");
    const prev = Number(totalNode.dataset.v || 0);
    S.countTo(totalNode, prev, cart.total_paise, 520, rupee);
    totalNode.dataset.v = cart.total_paise;

    const host = $("#cartLines");
    const emptyNode = $("#cartEmpty");
    emptyNode.classList.toggle("hidden", cart.item_count !== 0);
    S.clear(host);
    if (cart.item_count > 0) {
      cart.lines.forEach((line, i) => {
        const node = el("div", { class: "line enter", style: { animationDelay: i * 45 + "ms" } });
        node.innerHTML =
          '<div class="line-thumb" style="--hue:' + hueOf(line) + '">' + esc(initials(line.name)) + "</div>" +
          '<div class="line-main"><div class="line-name">' + esc(line.name) + "</div>" +
          '<div class="line-meta"><span class="mono">' + esc(line.barcode) + "</span>" +
          (line.weight_g ? ' <span class="text-dim">' + line.weight_g + " g × " + line.qty + " = " + line.total_weight_g + " g</span>" : "") +
          (line.manufactured_date || line.expiry_date
            ? '<span class="text-dim">mfg ' + esc((line.manufactured_date || "-").slice(0, 10)) +
              " · exp " + esc((line.expiry_date || "-").slice(0, 10)) + "</span>"
            : "") +
          (line.discount_paise > 0 ? '<span class="tag-off">-' + money(line.discount_paise) + "</span>" : "") +
          (line.price_changed ? '<span class="tag-warn">price changed</span>' : "") +
          "</div></div>" +
          '<div class="stack gap-6" style="align-items:flex-end">' +
          '<div class="line-price">' + rupee(line.total_paise) + "</div>" +
          '<div class="stepper"><button type="button" data-act="dec" aria-label="Decrease">' + icon("minus") + "</button>" +
          '<span class="qty">' + line.qty + "</span>" +
          '<button type="button" data-act="inc" aria-label="Increase">' + icon("plus") + "</button></div></div>";
        node.addEventListener("click", (e) => {
          const act = e.target.closest("[data-act]");
          if (!act) return;
          changeQty(line, act.dataset.act === "inc" ? line.qty + 1 : line.qty - 1, node);
        });
        host.appendChild(node);
        if (pulseBarcode === line.barcode) node.classList.add("pulse");
      });
    }

    $("#miniSub").textContent = rupee(cart.subtotal_paise);
    $("#miniTotal").textContent = rupee(cart.total_paise);
    $("#miniSave").textContent = rupee(cart.saved_paise);
    $("#miniSaveRow").hidden = cart.saved_paise <= 0;
    const mw = $("#miniWeight");
    if (mw) mw.textContent = (cart.total_weight_g || 0) + " g";
    $("#btnCheckout").disabled = cart.item_count === 0;

    const strip = S.clear($("#offersStrip"));
    cart.applied_offers.forEach((o) => {
      strip.appendChild(el("span", {
        class: "badge badge-save",
        html: icon("tag") + esc(o.name) + " -" + money(o.discount_paise),
      }));
    });
  }

  function hueOf(line) {
    let h = 0;
    for (let i = 0; i < line.name.length; i++) h = (h * 31 + line.name.charCodeAt(i)) % 360;
    return h;
  }

  async function changeQty(line, qty, node) {
    try {
      S.haptics(8);
      const cart = qty <= 0
        ? await post("/api/cart/items/remove", { product_id: line.product_id })
        : await put("/api/cart/items/" + line.product_id, { qty: qty });
      state.cart = cart;
      renderCart();
    } catch (err) {
      node.animate(
        [{ transform: "translateX(0)" }, { transform: "translateX(-8px)" },
         { transform: "translateX(8px)" }, { transform: "translateX(0)" }],
        { duration: 250 }
      );
      toast(err.message, "err");
    }
  }

  async function refreshCart() {
    if (!session.branch) return;
    state.cart = await get("/api/cart");
    renderCart();
  }

  /* ============================================================= checkout */
  function wireCheckout() {
    $$(".pay-option").forEach((btn) =>
      btn.addEventListener("click", () => {
        state.mode = btn.dataset.mode;
        $$(".pay-option").forEach((b) => b.classList.toggle("active", b === btn));
        $("#btnPay").innerHTML = icon("shield") + "<span>" +
          (state.mode === "cash" ? "Place cash order" : "Pay " + rupee(state.cart ? state.cart.total_paise : 0)) +
          "</span>";
      })
    );
    $("#btnCheckout").addEventListener("click", () => show("checkout"));
    $("#btnPay").addEventListener("click", startCheckout);
  }

  function renderCheckout() {
    const cart = state.cart;
    if (!cart) return show("cities");
    $("#coBranch").textContent = cart.branch_name + " / " + cart.store_name;
    S.clear($("#coLines")).innerHTML = cart.lines.map((l) =>
      '<li class="mini-line"><span class="ml-name">' + esc(l.name) +
      ' <span class="ml-qty">x' + l.qty + "</span></span>" +
      '<span class="ml-amt">' + rupee(l.total_paise) + "</span></li>").join("");

    const offers = S.clear($("#coOffers"));
    if (cart.applied_offers.length) {
      cart.applied_offers.forEach((o) => {
        offers.appendChild(el("div", {
          class: "row between text-sm",
          html: '<span class="badge badge-save">' + icon("tag") + esc(o.name) + "</span>" +
            '<span class="mono tnum signal">-' + rupee(o.discount_paise) + "</span>",
        }));
      });
    } else {
      offers.appendChild(el("p", { class: "text-dim text-sm", text: "No offer applies to this basket." }));
    }

    $("#coGst").innerHTML = cart.gst_breakup.map((g) =>
      '<div class="gst-row"><b>CGST ' + (g.gst_percent / 2) + "%</b><span>on " + rupee(g.taxable_paise) +
      "</span><span>" + rupee(g.cgst_paise) + "</span></div>" +
      '<div class="gst-row"><b>SGST ' + (g.gst_percent / 2) + "%</b><span>on " + rupee(g.taxable_paise) +
      "</span><span>" + rupee(g.sgst_paise) + "</span></div>").join("");

    $("#coSub").textContent = rupee(cart.subtotal_paise);
    $("#coDisc").textContent = "- " + rupee(cart.discount_total_paise);
    $("#coDiscRow").hidden = cart.discount_total_paise <= 0;
    const cw = $("#coWeight");
    if (cw) cw.textContent = (cart.total_weight_g || 0) + " g";
    $("#coTotal").textContent = rupee(cart.total_paise);
    $("#btnPay").innerHTML = icon("shield") + "<span>" +
      (state.mode === "cash" ? "Place cash order" : "Pay " + rupee(cart.total_paise)) + "</span>";
  }

  async function startCheckout() {
    const btn = $("#btnPay");
    busy(btn, true);
    try {
      const key = "co-" + Date.now() + "-" + Math.random().toString(36).slice(2, 8);
      const res = await post("/api/checkout", { payment_mode: state.mode, idempotency_key: key });
      state.pendingOrder = res.order;
      if (state.mode === "cash") { show("bill"); return; }
      show("pay");
      beginPayment(res.payment);
    } catch (err) {
      toast(err.message, "err", 4600);
      if (err.code === "stock_unavailable" || err.code === "out_of_stock") refreshCart().catch(() => {});
    } finally {
      busy(btn, false);
    }
  }

  /* ============================================================== payment */
  function beginPayment(pay) {
    $("#paySheet").hidden = false;
    $("#payAmount").textContent = rupee(pay.amount_paise);
    $("#payOrder").textContent = pay.order_no;
    $("#payTitle").textContent = "Complete the payment";
    $("#paySub").textContent = "Secured by " + (pay.gateway === "razorpay" ? "Razorpay" : "Scan2Go test gateway");

    if (pay.gateway === "razorpay") { openRazorpay(pay); return; }

    const btn = $("#btnSimPay");
    btn.hidden = false;
    btn.innerHTML = icon("bolt") + "<span>Pay " + rupee(pay.amount_paise) + " (test)</span>";
    $("#payHint").textContent = "Test mode, no real money. The server verifies a signed payment reference.";
    btn.onclick = () => runSimulatedPayment(pay);
  }

  function loadScript(src) {
    return new Promise((resolve, reject) => {
      if (document.querySelector('script[src="' + src + '"]')) return resolve(true);
      const s = document.createElement("script");
      s.src = src;
      s.onload = () => resolve(true);
      s.onerror = () => reject(new Error("Could not load the payment gateway script."));
      document.head.appendChild(s);
    });
  }

  async function openRazorpay(pay) {
    try {
      $("#payHint").textContent = "Opening Razorpay checkout...";
      await loadScript("https://checkout.razorpay.com/v1/checkout.js");
      const rz = new window.Razorpay({
        key: pay.key_id,
        amount: pay.amount_paise,
        currency: pay.currency,
        order_id: pay.gateway_order_id,
        name: "Scan2Go",
        description: "Order " + pay.order_no,
        theme: { color: "#FF5A1F" },
        modal: { ondismiss: () => show("checkout") },
        handler: async (resp) => {
          try {
            const order = await post("/api/checkout/confirm", {
              gateway_order_id: pay.gateway_order_id,
              gateway_payment_id: resp.razorpay_payment_id,
              gateway_signature: resp.razorpay_signature,
              method: resp.razorpay_payment_method || "upi",
            });
            state.pendingOrder = order;
            toast("Payment verified", "ok");
            show("bill");
          } catch (err) {
            toast(err.message, "err", 4600);
            watchPayment(pay.order_id);
          }
        },
      });
      rz.open();
    } catch (err) {
      toast(err.message, "err");
      watchPayment(pay.order_id);
    }
  }

  async function runSimulatedPayment(pay) {
    const btn = $("#btnSimPay");
    busy(btn, true);
    $("#payTitle").textContent = "Verifying payment";
    $("#paySub").textContent = "Checking the signature on our servers";
    try {
      const paymentId = "pay_" + Math.random().toString(36).slice(2, 12) + Date.now().toString(36);
      const signature = await hmacHex(pay.gateway_order_id + "|" + paymentId, pay.signature_secret || "");
      const order = await post("/api/checkout/confirm", {
        gateway_order_id: pay.gateway_order_id,
        gateway_payment_id: paymentId,
        gateway_signature: signature,
        method: "upi",
      });
      state.pendingOrder = order;
      S.haptics(30);
      toast("Payment verified", "ok");
      show("bill");
    } catch (err) {
      toast(err.message, "err", 4600);
      watchPayment(pay.order_id);
    } finally {
      busy(btn, false);
    }
  }

  async function hmacHex(message, secret) {
    if (!secret || !(window.crypto && window.crypto.subtle)) return "";
    const enc = new TextEncoder();
    const key = await window.crypto.subtle.importKey(
      "raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]
    );
    const sig = await window.crypto.subtle.sign("HMAC", key, enc.encode(message));
    return Array.from(new Uint8Array(sig)).map((b) => b.toString(16).padStart(2, "0")).join("");
  }

  function watchPayment(orderId) {
    if (state.payPoll) return;
    state.payPoll = setInterval(async () => {
      try {
        const st = await get("/api/checkout/status/" + orderId);
        if (st.verified) {
          clearInterval(state.payPoll);
          state.payPoll = null;
          state.pendingOrder = st;
          toast("Payment confirmed", "ok");
          show("bill");
        }
      } catch (err) {}
    }, 3000);
  }

  /* ================================================================== bill */
  function wireBill() {
    $("#btnRefreshPass").addEventListener("click", async () => {
      const order = state.pendingOrder;
      if (!order || !order.order_id) return;
      const ok = await renewPass(order);
      toast(ok ? "Exit pass refreshed" : "This pass has already been used at the gate.",
        ok ? "ok" : "info", ok ? 2600 : 4200);
    });
    $("#btnPdf").addEventListener("click", () => {
      if (state.pendingOrder) downloadPdf(state.pendingOrder.order_id);
    });
  }

  async function renderBill() {
    const order = state.pendingOrder;
    if (!order) return show("scan");

    if (order.order_id && !order.items) {
      try {
        const detail = await get("/api/orders/" + order.order_id);
        state.pendingOrder = Object.assign({}, order, detail);
      } catch (err) {}
    }
    const o = state.pendingOrder;
    const paid = o.status === "paid" || o.status === "completed";

    $("#billOrbCore").className = "so-core" + (paid ? "" : " pending");
    $("#billOrbCore").innerHTML = icon(paid ? "check" : "clock");
    $("#billTitle").textContent = paid ? "Payment successful" : "Pay at the counter";
    $("#billSub").textContent = paid
      ? "Show the pass at the exit gate"
      : "Hand this bill to the cashier. Your exit pass unlocks after they confirm the cash.";

    $("#passOrder").textContent = o.order_no || "-";
    $("#billNo").textContent = (o.bill && o.bill.bill_no) || "Issued after payment";
    $("#billMrp").textContent = rupee(o.subtotal_paise);
    $("#billDisc").textContent = "- " + rupee(o.discount_total_paise);
    $("#billDiscRow").hidden = o.discount_total_paise <= 0;
    $("#billTotal").textContent = rupee(o.total_paise);

    S.clear($("#billLines")).innerHTML = (o.items || []).map((l) =>
      '<li class="mini-line"><span class="ml-name">' + esc(l.name) +
      ' <span class="ml-qty">x' + l.qty + "</span>" +
      (l.discount_paise ? ' <span class="tag-off">-' + money(l.discount_paise) + "</span>" : "") +
      '</span><span class="ml-amt">' + rupee(l.total_paise) + "</span></li>").join("");

    $("#billGst").innerHTML = (o.gst_breakup || []).map((g) =>
      '<div class="gst-row"><b>GST ' + g.gst_percent + "%</b><span>taxable " + rupee(g.taxable_paise) +
      "</span><span>" + rupee(g.cgst_paise + g.sgst_paise) + "</span></div>").join("");

    if (o.exit_token && o.exit_token.code) {
      $("#exitPassCard").classList.remove("hidden");
      const pc = $("#passCode");
      if (pc) { pc.hidden = false; pc.textContent = "Pass code: " + String(o.exit_token.code).slice(0, 48) + (o.exit_token.code.length > 48 ? "…" : ""); }
      loadQr(o.order_id);
      startPassTimer(o.exit_token.expires_at, o);
    } else if (paid) {
      // paid but the pass has not landed yet (async verify): mint one now
      try {
        o.exit_token = await post("/api/orders/" + o.order_id + "/exit-pass", {});
        state.pendingOrder = o;
        $("#exitPassCard").classList.remove("hidden");
        loadQr(o.order_id);
        startPassTimer(o.exit_token.expires_at, o);
      } catch (err) {
        $("#exitPassCard").classList.add("hidden");
      }
    } else {
      $("#exitPassCard").classList.add("hidden");
      // cash / async payment: the QR appears the moment staff confirm.
      // Poll quietly so the pass shows up without a manual refresh tap.
      if (state.billPoll) clearInterval(state.billPoll);
      const orderId = o.order_id;
      state.billPoll = setInterval(async () => {
        if (state.view !== "bill" || !orderId) { clearInterval(state.billPoll); state.billPoll = null; return; }
        try {
          const fresh = await get("/api/orders/" + orderId);
          if (fresh.status === "paid" || fresh.status === "completed") {
            clearInterval(state.billPoll);
            state.billPoll = null;
            state.pendingOrder = Object.assign({}, state.pendingOrder, fresh);
            renderBill();
          }
        } catch (err) { /* keep polling quietly */ }
      }, 3000);
    }
  }

  async function loadQr(orderId) {
    const img = $("#qrImg");
    const hint = $("#passHint");
    const tryFetch = async () => {
      const res = await fetch("/api/orders/" + orderId + "/exit-qr.png?t=" + Date.now(), {
        headers: { Authorization: "Bearer " + (session.access || "") },
      });
      if (!res.ok) throw new Error("qr fetch failed");
      const blob = await res.blob();
      if (!blob.size) throw new Error("qr empty");
      return blob;
    };
    try {
      let blob;
      try { blob = await tryFetch(); }
      catch (e) { blob = await tryFetch(); } // one retry: tunnel blips hide QRs
      const url = URL.createObjectURL(blob);
      if (img.dataset.blobUrl) URL.revokeObjectURL(img.dataset.blobUrl);
      img.dataset.blobUrl = url;
      img.src = url;
      if (hint) hint.textContent = "Show this at the exit gate. One scan only.";
    } catch (e) {
      img.removeAttribute("src");
      if (hint) hint.textContent = "QR could not load — use Refresh pass below, or show your order number at the gate.";
      toast("Exit QR could not load. Tap Refresh pass.", "err", 4000);
    }
  }

  function startPassTimer(expiresAt, order) {
    const node = $("#passTimer");
    if (state.passTimer) clearInterval(state.passTimer);
    let renewing = false;
    const tick = () => {
      const left = timeLeft(expiresAt);
      node.textContent = "valid for " + left;
      node.className = "badge " + (left === "expired" ? "badge-danger" : "badge-warn");
      if (left !== "expired") return;
      clearInterval(state.passTimer);
      state.passTimer = null;
      /* The pass is short-lived by design. A shopper who took a minute to
         walk to the gate must not hold a dead QR, so the pass renews itself
         and the QR on screen is replaced with the fresh one. */
      if (renewing || !order || !order.order_id) return;
      renewing = true;
      renewPass(order).then((ok) => {
        if (ok) toast("Exit pass renewed", "ok", 2200);
      });
    };
    tick();
    state.passTimer = setInterval(tick, 1000);
  }

  async function renewPass(order) {
    try {
      const fresh = await post("/api/orders/" + order.order_id + "/exit-pass", {});
      order.exit_token = fresh;
      state.pendingOrder = order;
      const pc = $("#passCode");
      if (pc) { pc.hidden = false; pc.textContent = "Pass code: " + String(fresh.code).slice(0, 48) + (fresh.code.length > 48 ? "…" : ""); }
      loadQr(order.order_id);
      startPassTimer(fresh.expires_at, order);
      return true;
    } catch (err) {
      // the order may already have been checked out at the gate
      const node = $("#passTimer");
      if (node) { node.textContent = "pass used"; node.className = "badge badge-ok"; }
      return false;
    }
  }

  async function downloadPdf(orderId) {
    try {
      const res = await fetch("/api/orders/" + orderId + "/bill.pdf", {
        headers: { Authorization: "Bearer " + session.access },
      });
      if (!res.ok) throw new Error("Bill is not ready yet.");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = el("a", { href: url, download: ((state.pendingOrder.bill && state.pendingOrder.bill.bill_no) || "bill") + ".pdf" });
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 4000);
      toast("Bill downloaded", "ok");
    } catch (err) { toast(err.message, "err"); }
  }

  /* ================================================================ orders */
  async function loadOrders() {
    const host = S.clear($("#ordersList"));
    host.appendChild(el("div", { class: "skeleton", style: "height:110px" }));
    try {
      const res = await get("/api/orders?limit=25");
      S.clear(host);
      if (!res.orders.length) {
        host.appendChild(el("div", { class: "card card-pad center-text", text: "No orders yet. Start scanning." }));
        return;
      }
      res.orders.forEach((o, i) => {
        const card = el("div", { class: "card order-card enter", style: { animationDelay: i * 50 + "ms" } });
        const badgeCls = o.status === "paid" || o.status === "completed" ? "badge-ok"
          : o.status === "cancelled" ? "badge-danger" : "badge-warn";
        card.innerHTML =
          '<div class="order-head"><span class="order-no">' + esc(o.order_no) + "</span>" +
          '<span class="badge ' + badgeCls + '">' + esc(String(o.status).replace("_", " ")) + "</span>" +
          '<span class="grow"></span><b class="mono">' + rupee(o.total_paise) + "</b></div>" +
          '<div class="order-lines-preview"><span>' + esc(o.store_name) + " / " + esc(o.branch_name) +
          " - " + o.item_count + " item" + (o.item_count > 1 ? "s" : "") + "</span>" +
          "<span>" + esc(date(o.placed_at, true)) + "</span></div>";
        const row = el("div", { class: "row gap-10" });
        const viewBtn = el("button", { class: "btn btn-ghost btn-sm grow", html: icon("receipt") + "<span>Bill</span>" });
        viewBtn.addEventListener("click", () => {
          get("/api/orders/" + o.order_id).then((detail) => { state.pendingOrder = detail; show("bill"); })
            .catch((e) => toast(e.message, "err"));
        });
        const pdfBtn = el("button", { class: "btn btn-ghost btn-sm grow", html: icon("download") + "<span>PDF</span>" });
        pdfBtn.addEventListener("click", () => downloadPdf(o.order_id));
        row.appendChild(viewBtn);
        row.appendChild(pdfBtn);
        card.appendChild(row);
        host.appendChild(card);
      });
    } catch (err) {
      S.clear(host);
      host.appendChild(el("p", { class: "text-dim", text: err.message }));
    }
  }

  /* =============================================================== profile */
  function wireProfile() {
    $("#pfOrders").addEventListener("click", () => show("orders"));
    $("#pfChangeStore").addEventListener("click", () => {
    // an explicit change must clear the saved choice, otherwise the next launch
    // restores the location the user just asked to change
    forgetLocation();
    stopCamera();
    show("cities");
  });
    $("#pfHelp").addEventListener("click", () => {
      openModal("How the exit pass works", [
        '<div class="stack gap-12" style="font-size:14px;line-height:1.6">',
        "<p><b>1.</b> Pay online and the pass is issued instantly. Pay cash and the cashier confirms it first.</p>",
        "<p><b>2.</b> The QR is short lived and works <b>exactly once</b>.</p>",
        "<p><b>3.</b> Show it at the exit gate. Staff scan it and the bill is matched to your basket.</p>",
        "<p><b>4.</b> Stock is only reduced after the payment is verified on our servers.</p>",
        "</div>",
      ].join(""));
    });
    $("#pfLogout").addEventListener("click", signOut);
    $("#btnFeedback").addEventListener("click", sendFeedback);
  }

  function signOut() {
    post("/api/auth/logout", { refresh_token: session.refresh })
      .catch(() => {})
      .finally(() => {
        session.clear();
        forgetLocation();
        state.cart = null;
        state.city = null;
        state.store = null;
        stopCamera();
        icons();
        toast("Signed out", "info");
        show("auth", false, { replace: true });
      });
  }

  function renderProfile() {
    const user = session.user || {};
    const branch = session.branch;
    const store = state.store;
    const city = state.city;
    const initialsText = initials(user.full_name || user.email || user.phone);
    const email = user.email || "Not added";
    const phone = user.phone ? "+91 " + user.phone : "Not added";
    const memberSince = user.created_at ? date(user.created_at) : "-";
    const shoppingAt = branch ? (branch.store || store?.name || "") + " / " + (branch.name || "") : "Not set";
    const location = city ? city.name : (branch ? branch.city : "Not set");
    $("#pfCard").innerHTML =
      '<div class="pf-head">' +
      '<span class="pf-avatar">' + esc(initialsText) + "</span>" +
      '<span class="stack grow" style="min-width:0">' +
      '<b class="title-md truncate">' + esc(user.full_name || "Scan2Go customer") + "</b>" +
      '<small class="text-dim truncate">' + esc(email) + "</small>" +
      '<small class="text-dim truncate">' + esc(phone) + "</small>" +
      "</span></div>" +
      '<div class="divider"></div>' +
      '<div class="kv"><span>Full name</span><b>' + esc(user.full_name || "-") + "</b></div>" +
      '<div class="kv"><span>Email</span><b>' + esc(email) + "</b></div>" +
      '<div class="kv"><span>Mobile</span><b>' + esc(phone) + "</b></div>" +
      '<div class="kv"><span>Sign-in method</span><b>' + (user.email ? "Email + mobile" : "Mobile OTP") + "</b></div>" +
      '<div class="kv"><span>Shopping at</span><b>' + esc(shoppingAt) + "</b></div>" +
      '<div class="kv"><span>City</span><b>' + esc(location) + "</b></div>" +
      (branch && branch.address ? '<div class="kv"><span>Branch address</span><b>' + esc(branch.address) + "</b></div>" : "") +
      '<div class="kv"><span>Member since</span><b>' + esc(memberSince) + "</b></div>";
  }

  async function sendFeedback() {
    const err = $("#fbErr");
    err.classList.add("hidden");
    const message = $("#fbMessage").value.trim();
    if (message.length < 4) {
      err.textContent = "Please write a few words first.";
      err.classList.remove("hidden");
      return;
    }
    busy($("#btnFeedback"), true);
    try {
      await post("/api/feedback", {
        category: $("#fbCategory").value,
        rating: state.rating,
        message: message,
        context: session.branch ? session.branch.store + " / " + session.branch.name : null,
      });
      $("#fbMessage").value = "";
      state.rating = 0;
      $$("#fbRating .star").forEach((s) => s.classList.remove("on"));
      toast("Thank you, your feedback was sent", "ok");
      loadFeedbackHistory();
    } catch (e) {
      err.textContent = e.message;
      err.classList.remove("hidden");
    } finally {
      busy($("#btnFeedback"), false);
    }
  }

  async function loadFeedbackHistory() {
    const host = S.clear($("#fbHistory"));
    try {
      const rows = await get("/api/feedback/mine");
      $("#fbCount").textContent = rows.length + " sent";
      if (!rows.length) return;
      host.appendChild(el("p", { class: "label", text: "Your recent feedback" }));
      rows.slice(0, 5).forEach((r) => {
        host.appendChild(el("div", {
          class: "fb-row",
          html: '<div class="row between"><b class="text-sm">' + esc(r.category) + "</b>" +
            '<small class="text-dim">' + esc(date(r.created_at, true)) + "</small></div>" +
            '<p class="text-sm" style="margin-top:4px">' + esc(r.message) + "</p>" +
            '<span class="badge ' + (r.status === "new" ? "badge-warn" : "badge-ok") + '">' +
            esc(r.status === "new" ? "received" : r.status) + "</span>",
        }));
      });
    } catch (e) { /* silent */ }
  }

  /* ================================================================ modal */
  function openModal(title, html) {
    $("#modalTitle").textContent = title;
    $("#modalBody").innerHTML = html;
    $("#modalRoot").hidden = false;
  }
  function closeModal() { $("#modalRoot").hidden = true; }

  /* ================================================================ utils */
  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function initials(name) {
    return String(name || "?").split(/\s+/).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
  }
  function busy(node, on) {
    if (!node) return;
    if (on) {
      node.dataset.html = node.innerHTML;
      node.setAttribute("disabled", "");
      node.style.pointerEvents = "none";
      node.innerHTML = '<span class="spinner"></span><span>Working</span>';
    } else {
      node.innerHTML = node.dataset.html || node.innerHTML;
      node.removeAttribute("disabled");
      node.style.pointerEvents = "";
    }
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();