/* Scan2Go customer application - Daylight */
(function () {
  "use strict";

  const { $, $$, el, get, post, put, money, rupee, date, timeLeft, toast, icon, session } = S;

  const state = {
    view: null,
    stores: [],
    store: null,
    branch: null,
    cart: null,
    mode: "online",
    scanner: null,
    cameraOn: false,
    facing: "environment",
    lastCode: "",
    lastScanAt: 0,
    pendingOrder: null,
    payPoll: null,
    passTimer: null,
    splashDone: false,
  };

  /* ================================================================ splash */
  function runSplash() {
    const mark = $("#splashMark");
    mark.innerHTML = S.logo({ id: "sp", accent: "#FF5A1F", accent2: "#0E8F8F" });
    $("#authMark").innerHTML = S.logo({ id: "au", accent: "#FF5A1F", accent2: "#0E8F8F", spin: false });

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
        $("#splash").classList.add("done");
        setTimeout(() => { state.splashDone = true; resolve(); }, 520);
      }, 2000);
    });
  }

  /* ================================================================ views */
  function show(name) {
    const next = $("#view-" + name);
    if (!next || state.view === name) return;
    const prev = state.view ? $("#view-" + state.view) : null;
    if (prev) {
      prev.classList.add("leaving");
      setTimeout(() => prev.classList.remove("active", "leaving"), 260);
    }
    setTimeout(() => {
      next.classList.add("active");
      window.scrollTo({ top: 0 });
    }, prev ? 150 : 0);

    state.view = name;
    $("#topbar").hidden = !isSignedIn();
    stopTimers();

    if (name === "auth") stopCamera();
    if (name === "brands") { S.brandVars(state.store); loadStores(); }
    if (name === "branches") renderBranchView();
    if (name === "scan") startCamera();
    else if (name !== "scan") stopCamera();
    if (name === "checkout") renderCheckout();
    if (name === "orders") loadOrders();
    if (name === "bill") renderBill();
  }

  function stopTimers() {
    if (state.payPoll) { clearInterval(state.payPoll); state.payPoll = null; }
    if (state.passTimer) { clearInterval(state.passTimer); state.passTimer = null; }
  }

  function isSignedIn() {
    return !!(session.access && session.user && session.user.role === "customer");
  }

  /* ================================================================== boot */
  async function boot() {
    S.ripple(document);
    S.parallax(document.documentElement);

    icons();
    wireAuth();
    wireScan();
    wireCheckout();
    wireBill();
    wireNav();

    // resolve the session first so the splash never covers a ready screen
    let me = null;
    if (session.access) {
      try { me = await get("/api/auth/me"); } catch (e) { session.clear(); }
    }

    await runSplash();

    if (me) onSignedIn(me, true);
    else show("auth");

    S.registerSW();

    window.addEventListener("s2g:signed-out", () => {
      stopCamera();
      session.clear();
      toast("Please sign in again", "info");
      show("auth");
    });
  }

  function icons() {
    const set = {
      "#btnBrandHome": "store", "#btnOrders": "history", "#btnLogout": "logout",
      "#brBack": "arrowLeft", "#coBack": "arrowLeft", "#orBack": "arrowLeft",
      "#btnPay": "shield", "#btnPdf": "download", "#btnNewScan": "scan",
      "#btnBillOrders": "history", "#btnRefreshPass": "refresh", "#btnCheckout": "bolt",
      "#btnAuth": ["user", "Sign in"], "#btnSimPay": "bolt", "#btnCancelPay": "x",
      "#btnManual": "keyboard", "#btnFlip": "camera", "#scanClose": "x",
    };
    Object.keys(set).forEach((sel) => {
      const node = $(sel);
      if (!node) return;
      const v = set[sel];
      const name = Array.isArray(v) ? v[0] : v;
      node.innerHTML = icon(name);
      if (Array.isArray(v)) node.insertAdjacentHTML("beforeend", '<span class="sr-only">' + v[1] + "</span>");
    });
    $("#btnManual").innerHTML = icon("keyboard") + "<span>Type code</span>";
    $("#btnFlip").innerHTML = icon("camera") + "<span>Flip</span>";
    $("#btnCheckout").innerHTML = icon("bolt") + "<span>Checkout</span>";
    $("#btnPay").innerHTML = icon("shield") + "<span>Pay securely</span>";
    $("#btnPdf").innerHTML = icon("download") + "<span>PDF</span>";
    $("#btnNewScan").innerHTML = icon("scan") + "<span>Scan again</span>";
    $("#btnBillOrders").innerHTML = icon("history") + "<span>My orders</span>";
    $("#btnRefreshPass").innerHTML = icon("refresh") + "<span>Refresh pass</span>";
    $("#btnAuth").innerHTML = icon("user") + "<span>Sign in</span>";
    $("#btnSimPay").innerHTML = icon("bolt") + "<span>Pay now</span>";
    $("#btnCancelPay").innerHTML = icon("x") + "<span>Cancel payment</span>";

    $("#icShield").innerHTML = icon("shield");
    $("#icLock").innerHTML = icon("lock");
    $("#icClock").innerHTML = icon("clock");
    $("[data-ic='card']").innerHTML = icon("card");
    $("[data-ic='cash']").innerHTML = icon("cash");
  }

  /* ================================================================= auth */
  function wireAuth() {
    $$("#authTabs .tab").forEach((t) => t.addEventListener("click", () => setTab(t.dataset.tab)));

    $("#loginForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = $("#loginGo");
      const errBox = $("#loginErr");
      errBox.classList.add("hidden");
      busy(btn, true);
      try {
        const tokens = await post("/api/auth/login", {
          identifier: $("#loginId").value.trim(),
          password: $("#loginPw").value,
        });
        session.save(tokens);
        toast("Welcome, " + (tokens.user.full_name || "shopper").split(" ")[0], "ok");
        onSignedIn(tokens.user);
      } catch (err) { fail(errBox, err); } finally { busy(btn, false); }
    });

    $("#signupForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = $("#signupGo");
      const errBox = $("#signupErr");
      errBox.classList.add("hidden");
      busy(btn, true);
      try {
        const tokens = await post("/api/auth/signup", {
          full_name: $("#suName").value.trim(),
          phone: $("#suPhone").value.trim(),
          email: $("#suMail").value.trim() || null,
          password: $("#suPw").value,
        });
        session.save(tokens);
        toast("Account created. Pick your store.", "ok");
        onSignedIn(tokens.user);
      } catch (err) { fail(errBox, err); } finally { busy(btn, false); }
    });
  }

  function setTab(which) {
    $$("#authTabs .tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === which));
    $("#authTabs").dataset.active = which;
    $("#loginForm").classList.toggle("hidden", which !== "login");
    $("#signupForm").classList.toggle("hidden", which !== "signup");
  }

  function onSignedIn(user, silent) {
    if (!user || user.role !== "customer") {
      session.clear();
      toast("This app is for customer accounts.", "err");
      show("auth");
      return;
    }
    $("#topbar").hidden = false;
    const saved = session.branch;
    if (saved && saved.id) {
      show("scan");
      refreshCart().catch(() => {});
    } else {
      show("brands");
    }
    if (!silent) void 0;
  }

  function wireNav() {
    $("#btnLogout").addEventListener("click", async () => {
      try { await post("/api/auth/logout", { refresh_token: session.refresh }); } catch (e) {}
      session.clear();
      session.branch = null;
      state.cart = null;
      stopCamera();
      toast("Signed out", "info");
      show("auth");
    });
    $("#btnBrandHome").addEventListener("click", () => { stopCamera(); show("brands"); });
    $("#btnOrders").addEventListener("click", () => show("orders"));
    $("#btnAuth").addEventListener("click", () => show("auth"));
    $("#brBack").addEventListener("click", () => show("brands"));
    $("#coBack").addEventListener("click", () => show("scan"));
    $("#coChangeBranch").addEventListener("click", () => show("branches"));
    $("#btnCancelPay").addEventListener("click", () => show("checkout"));
    $("#orBack").addEventListener("click", () => show(session.branch ? "scan" : "brands"));
    $("#scanClose").addEventListener("click", () => {
      stopCamera();
      show(session.branch ? "brands" : "branches");
    });
    $("#btnBillOrders").addEventListener("click", () => show("orders"));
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

  /* =============================================================== stores */
  async function loadStores() {
    const host = S.clear($("#brandGrid"));
    host.appendChild(el("div", { class: "skeleton", style: "height:132px" }));
    host.appendChild(el("div", { class: "skeleton", style: "height:132px" }));
    try {
      state.stores = await get("/api/stores");
      S.clear(host);
      if (!state.stores.length) {
        host.appendChild(el("p", { class: "text-dim", text: "No stores are live right now." }));
        return;
      }
      state.stores.forEach((store, i) => {
        const card = el("button", {
          class: "brand-card tiltable enter",
          type: "button",
          style: { "--bc": store.accent || "#FF5A1F", animationDelay: i * 55 + "ms" },
        });
        card.innerHTML =
          '<div class="bc-logo">' + S.logo({
            id: "b" + i, accent: store.accent || "#FF5A1F",
            accent2: store.ink || "#14181F", plate: "#14181F",
          }) + "</div>" +
          '<div><div class="bc-name">' + esc(store.name) + "</div>" +
          '<div class="bc-tag">' + esc(store.tagline || "") + "</div></div>" +
          '<div class="bc-meta"><span class="pip"></span>' + store.branches.length +
          " location" + (store.branches.length > 1 ? "s" : "") + "</div>" +
          '<span class="bc-go">' + icon("arrowRight") + "</span>";
        card.addEventListener("click", () => pickStore(store));
        host.appendChild(card);
        S.tilt(card, 8);
      });
    } catch (err) {
      S.clear(host);
      host.appendChild(el("p", { class: "text-dim", text: err.message }));
    }
  }

  function pickStore(store) {
    state.store = store;
    S.brandVars(store);
    renderBranchView();
    show("branches");
  }

  /* ============================================================= branches */
  function renderBranchView() {
    const store = state.store;
    if (!store) return;
    S.brandVars(store);
    $("#brTitle").textContent = store.name + " locations";
    $("#brBadge").textContent = store.branches.length + " stores";
    $("#brHint").textContent = store.tagline ? store.tagline + ". Pick the store nearest to you." : "Pick the store nearest to you.";

    const host = S.clear($("#branchList"));
    store.branches.forEach((b, i) => {
      const row = el("button", {
        class: "branch-row enter lift",
        type: "button",
        style: { animationDelay: i * 60 + "ms" },
      });
      row.innerHTML =
        '<span class="br-pin">' + icon("pin") + "</span>" +
        '<span class="branch-info"><span class="branch-name">' + esc(b.name) + "</span>" +
        '<span class="branch-addr">' + esc(b.address) + "<br>" + esc(b.city) + " - " + esc(b.pincode) +
        " &middot; <span class='mono'>" + esc(b.code) + "</span></span></span>" +
        '<span class="branch-side"><span class="badge">' + (b.counter_count || 1) + " till" + ((b.counter_count || 1) > 1 ? "s" : "") + "</span>" +
        '<span class="branch-arrow">' + icon("arrowRight") + "</span></span>";
      row.addEventListener("click", () => chooseBranch(b));
      host.appendChild(row);
    });

    const start = el("button", { class: "btn btn-primary btn-block btn-lg mt-8 enter", type: "button" });
    start.innerHTML = icon("scan") + "<span>Start scanning here</span>";
    start.addEventListener("click", () => {
      const first = store.branches[0];
      if (first) chooseBranch(first);
    });
    host.appendChild(start);
  }

  async function chooseBranch(branch) {
    try {
      busy(branchRow(branch.id), true);
      const cart = await post("/api/cart/select-branch", { branch_id: branch.id });
      state.cart = cart;
      state.branch = branch;
      session.branch = { id: branch.id, name: branch.name, store: state.store ? state.store.name : "" };
      $("#barBrand").textContent = state.store ? state.store.name : "";
      $("#barBranch").textContent = branch.name;
      renderCart();
      toast("Shopping at " + branch.name, "ok");
      show("scan");
    } catch (err) {
      console.error("[scan2go] chooseBranch failed", err);
      toast(err.message, "err");
    } finally {
      busy(branchRow(branch.id), false);
    }
  }

  function branchRow(branchId) {
    return $$(".branch-row").find((r) => (r.textContent || "").indexOf(branchId) >= 0) || $("#branchList").lastChild;
  }

  /* =============================================================== scanner */
  function wireScan() {
    $("#btnFlip").addEventListener("click", () => {
      state.facing = state.facing === "environment" ? "user" : "environment";
      stopCamera();
      startCamera();
    });
    $("#btnManual").addEventListener("click", openManualEntry);
  }

  async function startCamera() {
    if (state.cameraOn) return;
    const mount = $("#camMount");
    if (!("Html5Qrcode" in window)) {
      scanStatus("Scanner library did not load. Use Type code.", "err");
      return;
    }
    try {
      state.scanner = new Html5Qrcode("camMount", { verbose: false });
      await state.scanner.start(
        { facingMode: state.facing },
        { fps: 12, qrbox: { width: 250, height: 150 }, aspectRatio: 1.35 },
        onScanSuccess,
        () => {}
      );
      state.cameraOn = true;
      scanStatus("Point at a product barcode");
    } catch (err) {
      state.cameraOn = false;
      scanStatus("Camera unavailable. Tap Type code instead.", "err");
      toast("No camera here. Use Type code to add items.", "info", 4200);
    }
  }

  function stopCamera() {
    if (state.scanner) {
      const s = state.scanner;
      state.scanner = null;
      s.stop().catch(() => {}).then(() => { try { s.clear(); } catch (e) {} }).catch(() => {});
    }
    state.cameraOn = false;
  }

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
    addToCart(code, 1);
  }

  function openManualEntry() {
    openModal("Enter barcode", [
      '<div class="field"><label for="manualCode">Barcode number</label>',
      '<input class="input mono" id="manualCode" inputmode="numeric" placeholder="8901234567890" /></div>',
      '<button class="btn btn-primary btn-block" id="manualAdd" type="button">' + icon("plus") + "<span>Add to basket</span></button>",
      '<p class="hint">No printer? The printable test sheet is at <a href="/barcodes.html" target="_blank" rel="noopener">/barcodes.html</a>.</p>',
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
    try {
      const cart = await post("/api/cart/items", { barcode: code, qty: qty || 1 });
      state.cart = cart;
      const line = cart.lines.find((l) => l.barcode === code);
      scanStatus(line ? line.name + " added" : "Added", "hit");
      renderCart(code);
      if (line) toast(line.name + "  " + rupee(line.total_paise), "ok", 1700);
      setTimeout(() => scanStatus("Point at a product barcode"), 2200);
    } catch (err) {
      scanStatus(err.message, "err");
      toast(err.message, "err", 4200);
      setTimeout(() => scanStatus("Point at a product barcode"), 3000);
    }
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
    if (!cart) return show("branches");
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
      busy(btn, false);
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
            await post("/api/checkout/confirm", {
              gateway_order_id: pay.gateway_order_id,
              gateway_payment_id: resp.razorpay_payment_id,
              gateway_signature: resp.razorpay_signature,
              method: resp.razorpay_payment_method || "upi",
            });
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
      try {
        order.exit_token = await post("/api/orders/" + order.order_id + "/exit-pass", {});
        loadQr(order.order_id);
        toast("Exit pass refreshed", "ok");
      } catch (err) { toast(err.message, "err"); }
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
    $("#billSub").textContent = rupee(o.subtotal_paise);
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
      loadQr(o.order_id);
      startPassTimer(o.exit_token.expires_at);
    } else {
      $("#exitPassCard").classList.add("hidden");
    }
  }

  function loadQr(orderId) {
    $("#qrImg").src = "/api/orders/" + orderId + "/exit-qr.png?t=" + Date.now();
  }

  function startPassTimer(expiresAt) {
    const node = $("#passTimer");
    if (state.passTimer) clearInterval(state.passTimer);
    const tick = () => {
      const left = timeLeft(expiresAt);
      node.textContent = "valid for " + left;
      node.className = "badge " + (left === "expired" ? "badge-danger" : "badge-warn");
      if (left === "expired") { clearInterval(state.passTimer); state.passTimer = null; }
    };
    tick();
    state.passTimer = setInterval(tick, 1000);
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
  function fail(box, err) {
    box.textContent = err && err.message ? err.message : "Something went wrong.";
    box.classList.remove("hidden");
  }

  document.addEventListener("DOMContentLoaded", boot);
})();