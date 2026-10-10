/* Scan2Go customer application */
(function () {
  "use strict";

  const { $, $$, el, api, get, post, put, del, money, rupee, date, timeLeft, toast, icon, session } = S;

  const state = {
    view: null,
    stores: [],
    branch: null,
    cart: null,
    mode: "online",
    scanner: null,
    cameraOn: false,
    facing: "environment",
    lastCode: "",
    lastScanAt: 0,
    pendingOrder: null,
    payTimer: null,
    payPoll: null,
    passTimer: null,
  };

  /* ================================================================ views */
  function show(name) {
    const next = $("#view-" + name);
    if (!next || state.view === name) return;
    const prev = state.view ? $("#view-" + state.view) : null;
    if (prev) {
      prev.classList.add("leaving");
      setTimeout(() => {
        prev.classList.remove("active", "leaving");
      }, 280);
    }
    setTimeout(() => {
      next.classList.add("active");
      window.scrollTo({ top: 0, behavior: "instant" in window ? "instant" : "auto" });
    }, prev ? 160 : 0);
    state.view = name;
    $("#topbar").hidden = name === "auth";
    stopTimers();
    if (name === "branch") loadStores();
    if (name === "scan") startCamera();
    else stopCamera();
    if (name === "checkout") renderCheckout();
    if (name === "orders") loadOrders();
    if (name === "bill") renderBill();
  }

  function stopTimers() {
    if (state.payTimer) { clearTimeout(state.payTimer); state.payTimer = null; }
    if (state.payPoll) { clearInterval(state.payPoll); state.payPoll = null; }
    if (state.passTimer) { clearInterval(state.passTimer); state.passTimer = null; }
  }

  /* ================================================================= auth */
  function setTab(which) {
    $$(".tab").forEach((t) => t.classList.toggle("active", t.dataset.tab === which));
    $(".tabs").dataset.active = which;
    $("#loginForm").classList.toggle("hidden", which !== "login");
    $("#signupForm").classList.toggle("hidden", which !== "signup");
  }

  async function boot() {
    hydrateIcons();
    S.ripple(document);
    S.tilt($(".auth-card"), 5);
    S.parallax($("#aurora"));

    wireAuth();
    wireScan();
    wireCartSheet();
    wireCheckout();
    wireBill();
    wireNav();
    setTab("login");

    try {
      if (session.access) {
        const me = await get("/api/auth/me");
        onSignedIn(me);
      } else {
        show("auth");
      }
    } catch (e) {
      session.clear();
      show("auth");
    }
    S.registerSW();
    window.addEventListener("s2g:signed-out", () => {
      stopCamera();
      session.clear();
      toast("Please sign in again", "info");
      show("auth");
    });
  }

  function hydrateIcons() {
    const map = {
      "#btnBranch": "pin", "#btnOrders": "history", "#btnLogout": "logout",
      "#btnBackAuth": ["arrowLeft", "Change account"],
      "#btnFlip": "camera", "#btnScanAgain": "refresh",
      "#coBack": "arrowLeft", "#btnBillOrders": "history", "#btnNewScan": "scan",
      "#orBack": "arrowLeft", "#modalX": "x",
    };
    Object.keys(map).forEach((sel) => {
      const node = $(sel);
      if (!node) return;
      const v = map[sel];
      node.innerHTML = icon(Array.isArray(v) ? v[0] : v);
      if (Array.isArray(v)) node.insertAdjacentHTML("beforeend", "<span class='sr-only'>" + v[1] + "</span>");
    });
    $("#btnManual").innerHTML = icon("keyboard") + "<span>Type code</span>";
    $("#btnCheckout").innerHTML = icon("bolt") + "<span>Checkout</span>";
    $("#btnPay").innerHTML = icon("shield") + "<span>Pay securely</span>";
    $("#btnRefreshPass").innerHTML = icon("refresh") + "<span>Refresh pass</span>";
    $("#btnPdf").innerHTML = icon("download") + "<span>PDF</span>";
    $("#btnBillOrders").innerHTML = icon("history") + "<span>My orders</span>";
    $("#btnNewScan").innerHTML = icon("scan") + "<span>Scan again</span>";
    $("#btnBackAuth").innerHTML = icon("arrowLeft") + "<span>Use another account</span>";
    $("#btnSimPay").innerHTML = icon("bolt") + "<span>Pay now</span>";
    $("#btnCancelPay").innerHTML = icon("x") + "<span>Cancel payment</span>";

    $("#icShield").innerHTML = icon("shield");
    $("#icLock").innerHTML = icon("lock");
    $("[data-slot='ic1']").innerHTML = icon("bolt") + "UPI, card or cash";
    $("[data-slot='ic2']").innerHTML = icon("tag") + "Live offers";
    $("[data-slot='ic3']").innerHTML = icon("shield") + "Verified exit";
    $("[data-ic='card']").innerHTML = icon("card");
    $("[data-ic='cash']").innerHTML = icon("cash");
  }

  function wireAuth() {
    $$(".tab").forEach((t) => t.addEventListener("click", () => setTab(t.dataset.tab)));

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
        toast("Welcome back, " + (tokens.user.full_name || "shopper").split(" ")[0], "ok");
        onSignedIn(tokens.user);
      } catch (err) {
        fail(errBox, err);
      } finally {
        busy(btn, false);
      }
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
      } catch (err) {
        fail(errBox, err);
      } finally {
        busy(btn, false);
      }
    });
  }

  function onSignedIn(user) {
    if (!user || user.role !== "customer") {
      session.clear();
      toast("This account is not a customer account.", "err");
      show("auth");
      return;
    }
    $("#topbar").hidden = false;
    const b = session.branch;
    show(b ? "scan" : "branch");
    if (b) refreshCart().catch(() => {});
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
    $("#btnBranch").addEventListener("click", () => { stopCamera(); show("branch"); });
    $("#btnOrders").addEventListener("click", () => show("orders"));
    $("#btnBackAuth").addEventListener("click", () => { session.clear(); session.branch = null; show("auth"); });
    $("#btnBillOrders").addEventListener("click", () => show("orders"));
    $("#btnNewScan").addEventListener("click", () => {
      api("/api/cart/select-branch", { method: "POST", body: { branch_id: session.branch.id } })
        .then((cart) => { state.cart = cart; renderCart(); show("scan"); })
        .catch(() => show("scan"));
    });
    $("#orBack").addEventListener("click", () => show(session.branch ? "scan" : "branch"));
    $("#coBack").addEventListener("click", () => show("scan"));
    $("#coChangeBranch").addEventListener("click", () => show("branch"));
    $("#btnCancelPay").addEventListener("click", () => show("checkout"));

    const scrim = $(".modal-scrim");
    if (scrim) scrim.addEventListener("click", closeModal);
    $("#modalX").addEventListener("click", closeModal);
  }

  /* =============================================================== branch */
  async function loadStores() {
    const host = $("#storeList");
    host.innerHTML = '<div class="skeleton" style="height:150px"></div><div class="skeleton" style="height:150px"></div>';
    try {
      state.stores = await get("/api/stores");
      S.clear(host);
      if (!state.stores.length) {
        host.appendChild(el("p", { class: "text-dim", text: "No active branches right now." }));
        return;
      }
      state.stores.forEach((store, idx) => {
        const card = el("div", { class: "card store-card enter-" + Math.min(idx + 1, 4) });
        card.innerHTML =
          '<div class="store-head">' +
          '<div class="store-logo">' + esc(store.logo_text || store.code.slice(0, 3)) + "</div>" +
          '<div class="stack grow"><b class="title-md">' + esc(store.name) + "</b>" +
          '<span class="text-dim text-sm">' + store.branches.length + " branch" + (store.branches.length > 1 ? "es" : "") + " open</span></div>" +
          "</div>" +
          '<div class="branch-grid"></div>';
        const grid = card.querySelector(".branch-grid");
        store.branches.forEach((b) => {
          const bc = el("button", { class: "branch-card tiltable", type: "button" });
          bc.innerHTML =
            '<div class="bc-top"><span class="bc-ic">' + icon("store") + "</span>" +
            '<span class="stack grow"><b>' + esc(b.name) + '</b><small class="text-dim">' + esc(b.code) + "</small></span></div>" +
            '<div class="bc-meta"><span>' + icon("pin") + " " + esc(b.address) + "</span>" +
            "<span>" + esc(b.city) + " - " + esc(b.pincode) + "</span></div>" +
            '<span class="bc-go">' + icon("arrowRight") + "</span>";
          bc.querySelectorAll(".bc-meta span")[0].style.display = "flex";
          bc.querySelectorAll(".bc-meta span")[0].style.alignItems = "center";
          bc.querySelectorAll(".bc-meta span")[0].style.gap = "6px";
          bc.querySelectorAll(".bc-meta svg").forEach((s) => { s.style.width = "13px"; s.style.height = "13px"; });
          bc.addEventListener("click", () => pickBranch(b, store));
          grid.appendChild(bc);
          S.tilt(bc, 7);
        });
        host.appendChild(card);
      });
      S.stagger(host.children, 80);
    } catch (err) {
      S.clear(host);
      host.appendChild(el("p", { class: "text-dim", text: err.message }));
    }
  }

  async function pickBranch(branch, store) {
    try {
      busy($("#storeList"), true);
      const cart = await post("/api/cart/select-branch", { branch_id: branch.id });
      state.cart = cart;
      state.branch = branch;
      session.branch = { id: branch.id, name: branch.name, store: store.name };
      renderCart();
      toast("Shopping at " + branch.name, "ok");
      show("scan");
    } catch (err) {
      toast(err.message, "err");
    } finally {
      busy($("#storeList"), false);
    }
  }

  /* ============================================================= scanner */
  function wireScan() {
    $("#btnFlip").addEventListener("click", () => {
      state.facing = state.facing === "environment" ? "user" : "environment";
      stopCamera();
      startCamera();
    });
    $("#btnScanAgain").addEventListener("click", () => { stopCamera(); startCamera(); });
    $("#btnManual").addEventListener("click", openManualEntry);
  }

  async function startCamera() {
    if (state.cameraOn) return;
    const mount = $("#camMount");
    const hint = $("#scanHint");
    if (!("Html5Qrcode" in window)) {
      hint.innerHTML = "<span>Scanner library failed to load. Use Type code.</span>";
      return;
    }
    try {
      state.scanner = new Html5Qrcode("camMount", { verbose: false });
      await state.scanner.start(
        { facingMode: state.facing },
        { fps: 12, qrbox: { width: 260, height: 160 }, aspectRatio: 1.2 },
        onScanSuccess,
        () => {}
      );
      state.cameraOn = true;
      hint.innerHTML = '<div class="ring-pulse"></div><span>Point at a product barcode</span>';
    } catch (err) {
      state.cameraOn = false;
      hint.innerHTML = "<span>Camera unavailable. Tap Type code to enter a barcode.</span>";
      toast("Camera not available. Use Type code instead.", "info", 4200);
    }
  }

  function stopCamera() {
    if (state.scanner && state.cameraOn) {
      state.scanner.stop().catch(() => {}).then(() => state.scanner.clear()).catch(() => {});
    }
    state.scanner = null;
    state.cameraOn = false;
  }

  function onScanSuccess(text) {
    const code = String(text || "").trim();
    if (!code) return;
    const now = Date.now();
    if (code === state.lastCode && now - state.lastScanAt < 2500) return;
    state.lastCode = code;
    state.lastScanAt = now;
    S.haptics(18);
    $("#scanHint").innerHTML = '<div class="ring-pulse"></div><span>Adding ' + esc(code) + "</span>";
    addToCart(code, 1);
  }

  function openManualEntry() {
    openModal("Enter barcode", `
      <div class="field">
        <label for="manualCode">Barcode number</label>
        <input class="input mono" id="manualCode" inputmode="numeric" placeholder="8901234567890" />
      </div>
      <div class="row gap-10">
        <button class="btn btn-primary grow" id="manualAdd" type="button">${icon("plus")}<span>Add to basket</span></button>
      </div>
      <p class="hint">Tip: the print sheet at <a href="/barcodes.html" target="_blank" rel="noopener">/barcodes.html</a> has test barcodes to scan.</p>
    `);
    const input = $("#manualCode");
    input.focus();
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
    try {
      const cart = await post("/api/cart/items", { barcode: code, qty: qty || 1 });
      state.cart = cart;
      renderCart(code);
      const line = cart.lines.find((l) => l.barcode === code);
      toast(line ? line.name + " added" : "Added", "ok", 1600);
    } catch (err) {
      toast(err.message, "err", 4200);
    }
  }

  /* =========================================================== cart sheet */
  function wireCartSheet() {
    const sheet = $("#cartSheet");
    const grip = $("#sheetGrip");
    const stage = $("#scannerStage");
    let startY = 0, startH = 0, dragging = false;

    const H_MIN = () => Math.max(300, window.innerHeight * 0.34);
    const H_MAX = () => Math.min(window.innerHeight * 0.92, window.innerHeight - 70);

    const apply = (h) => {
      sheet.style.height = h + "px";
      stage.style.setProperty("--sheet-h", h + "px");
    };

    grip.addEventListener("pointerdown", (e) => {
      dragging = true;
      startY = e.clientY;
      startH = sheet.getBoundingClientRect().height;
      sheet.classList.add("dragging");
      grip.setPointerCapture(e.pointerId);
    });
    grip.addEventListener("pointermove", (e) => {
      if (!dragging) return;
      apply(Math.max(H_MIN(), Math.min(H_MAX(), startH - (e.clientY - startY))));
    });
    const end = (e) => {
      if (!dragging) return;
      dragging = false;
      sheet.classList.remove("dragging");
      const h = sheet.getBoundingClientRect().height;
      const mid = (H_MIN() + H_MAX()) / 2;
      apply(h < mid ? H_MIN() : H_MAX());
      try { grip.releasePointerCapture(e.pointerId); } catch (err) {}
    };
    grip.addEventListener("pointerup", end);
    grip.addEventListener("pointercancel", end);
    grip.addEventListener("click", (e) => {
      if (e.target.closest("button")) return;
      const h = sheet.getBoundingClientRect().height;
      apply(h < H_MAX() - 40 ? H_MAX() : H_MIN());
    });

    window.addEventListener("resize", () => {
      if (window.innerWidth >= 900) {
        sheet.style.height = "";
        stage.style.removeProperty("--sheet-h");
      } else if (!sheet.style.height) {
        apply(Math.round(window.innerHeight * 0.42));
      }
    });
    if (window.innerWidth < 900) apply(Math.round(window.innerHeight * 0.42));
  }

  function renderCart(pulseBarcode) {
    const cart = state.cart;
    if (!cart) return;
    $("#cartCount").textContent = cart.item_count;
    const totalNode = $("#sheetTotal");
    const prev = Number(totalNode.dataset.v || 0);
    S.countTo(totalNode, prev, cart.total_paise, 520, rupee);
    totalNode.dataset.v = cart.total_paise;

    const host = S.clear($("#cartLines"));
    cart.lines.forEach((line, i) => {
      const node = el("li", { class: "line enter", style: { animationDelay: i * 45 + "ms" } });
      node.innerHTML =
        '<div class="line-thumb">' + esc(initials(line.name)) + "</div>" +
        '<div class="line-main">' +
        '<div class="line-name">' + esc(line.name) + "</div>" +
        '<div class="line-meta"><span class="mono">' + esc(line.barcode) + "</span>" +
        (line.discount_paise > 0 ? '<span class="tag-off">-' + money(line.discount_paise) + "</span>" : "") +
        (line.price_changed ? '<span class="tag-warn">price changed</span>' : "") +
        "</div></div>" +
        '<div class="stack gap-6" style="align-items:flex-end">' +
        '<div class="line-price">' + rupee(line.total_paise) + "</div>" +
        '<div class="stepper">' +
        '<button type="button" data-act="dec" aria-label="Decrease">' + icon("minus") + "</button>" +
        '<span class="qty">' + line.qty + "</span>" +
        '<button type="button" data-act="inc" aria-label="Increase">' + icon("plus") + "</button>" +
        "</div></div>";
      node.addEventListener("click", (e) => {
        const act = e.target.closest("[data-act]");
        if (!act) return;
        const next = act.dataset.act === "inc" ? line.qty + 1 : line.qty - 1;
        changeQty(line, next, node);
      });
      node.addEventListener("contextmenu", (e) => { e.preventDefault(); removeLine(line, node); });
      host.appendChild(node);
      if (pulseBarcode === line.barcode) node.classList.add("pulse");
    });

    $("#cartEmpty").classList.toggle("hidden", cart.item_count > 0);
    $("#miniSub").textContent = rupee(cart.subtotal_paise);
    $("#miniTotal").textContent = rupee(cart.total_paise);
    $("#miniSave").textContent = rupee(cart.saved_paise);
    $("#miniSaveRow").hidden = cart.saved_paise <= 0;
    $("#btnCheckout").disabled = cart.item_count === 0;

    const strip = S.clear($("#offersStrip"));
    cart.applied_offers.forEach((o) => {
      strip.appendChild(el("span", { class: "badge badge-save", html: icon("tag") + esc(o.name) + " -" + money(o.discount_paise) }));
    });
    if (cart.lines.length > 3) {
      strip.appendChild(el("span", { class: "badge", html: icon("bolt") + "Tap a stepper to change quantity" }));
    }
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
        [{ transform: "translateX(0)" }, { transform: "translateX(-8px)" }, { transform: "translateX(8px)" }, { transform: "translateX(0)" }],
        { duration: 260 }
      );
      toast(err.message, "err");
    }
  }

  async function removeLine(line, node) {
    node.classList.add("removing");
    try {
      state.cart = await post("/api/cart/items/remove", { product_id: line.product_id });
      setTimeout(() => renderCart(), 200);
    } catch (err) {
      toast(err.message, "err");
      renderCart();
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
      })
    );
    $("#btnCheckout").addEventListener("click", () => show("checkout"));
    $("#btnPay").addEventListener("click", startCheckout);
  }

  function renderCheckout() {
    const cart = state.cart;
    if (!cart) return show("branch");
    $("#coBranch").textContent = cart.branch_name + " / " + cart.store_name;
    S.clear($("#coLines")).innerHTML = cart.lines
      .map((l) => '<li class="mini-line"><span class="ml-name">' + esc(l.name) +
        ' <span class="ml-qty">x' + l.qty + "</span></span>" +
        '<span class="ml-amt">' + rupee(l.total_paise) + "</span></li>")
      .join("");

    const offers = S.clear($("#coOffers"));
    if (cart.applied_offers.length) {
      cart.applied_offers.forEach((o) => {
        offers.appendChild(el("div", {
          class: "row between text-sm",
          html: '<span class="badge badge-save">' + icon("tag") + esc(o.name) + "</span>" +
            '<span class="mono tnum lime">-' + rupee(o.discount_paise) + "</span>",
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
      if (state.mode === "cash") {
        busy(btn, false);
        show("bill");
        return;
      }
      state.pendingPayment = res.payment;
      busy(btn, false);
      show("pay");
      beginPayment(res.payment);
    } catch (err) {
      busy(btn, false);
      toast(err.message, "err", 4600);
      if (err.code === "stock_unavailable" || err.code === "out_of_stock") {
        refreshCart().catch(() => {});
      }
    }
  }

  /* =============================================================== payment */
  function beginPayment(pay) {
    $("#paySheet").hidden = false;
    $("#payAmount").textContent = rupee(pay.amount_paise);
    $("#payOrder").textContent = pay.order_no;
    $("#payTitle").textContent = "Complete the payment";
    $("#paySub").textContent = "Secured by " + (pay.gateway === "razorpay" ? "Razorpay" : "Scan2Go test gateway");

    if (pay.gateway === "razorpay") {
      openRazorpay(pay);
      return;
    }

    const btn = $("#btnSimPay");
    btn.hidden = false;
    btn.innerHTML = icon("bolt") + "<span>Pay " + rupee(pay.amount_paise) + " (test)</span>";
    $("#payHint").textContent = "Test mode: no real money moves. The server verifies a signed payment reference.";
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
        prefill: {},
        theme: { color: "#7c3aed" },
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
      const secret = pay.signature_secret || pay.signature_hint;
      const signature = await hmacHex(pay.gateway_order_id + "|" + paymentId, secret);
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
    if (!secret) return "";
    if (window.crypto && window.crypto.subtle) {
      const enc = new TextEncoder();
      const key = await window.crypto.subtle.importKey(
        "raw", enc.encode(secret), { name: "HMAC", hash: "SHA-256" }, false, ["sign"]
      );
      const sig = await window.crypto.subtle.sign("HMAC", key, enc.encode(message));
      return Array.from(new Uint8Array(sig)).map((b) => b.toString(16).padStart(2, "0")).join("");
    }
    return "";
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
      } catch (err) { /* keep polling */ }
    }, 3000);
    state.payTimer = setTimeout(() => {
      clearInterval(state.payPoll);
      state.payPoll = null;
      $("#payHint").textContent = "Still confirming. We will keep checking in the background.";
    }, 20000);
  }

  /* ================================================================== bill */
  function wireBill() {
    $("#btnRefreshPass").addEventListener("click", async () => {
      const order = state.pendingOrder;
      if (!order || !order.order_id) return;
      try {
        const pass = await post("/api/orders/" + order.order_id + "/exit-pass", {});
        order.exit_token = pass;
        loadQr(order.order_id);
        toast("Exit pass refreshed", "ok");
      } catch (err) {
        toast(err.message, "err");
      }
    });
    $("#btnPdf").addEventListener("click", () => {
      const order = state.pendingOrder;
      if (!order) return;
      downloadPdf(order.order_id);
    });
  }

  async function renderBill() {
    const order = state.pendingOrder;
    if (!order) return show("scan");

    if (order.order_id && !order.items) {
      try {
        const detail = await get("/api/orders/" + order.order_id);
        state.pendingOrder = Object.assign({}, order, detail);
      } catch (err) { /* fall back to summary */ }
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
    const img = $("#qrImg");
    img.src = "/api/orders/" + orderId + "/exit-qr.png?t=" + Date.now();
  }

  function startPassTimer(expiresAt) {
    const node = $("#passTimer");
    if (state.passTimer) clearInterval(state.passTimer);
    const tick = () => {
      const left = timeLeft(expiresAt);
      node.textContent = "valid for " + left;
      node.className = "badge " + (left === "expired" ? "badge-danger" : "badge-warn");
      if (left === "expired") {
        clearInterval(state.passTimer);
        state.passTimer = null;
      }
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
      const a = el("a", { href: url, download: (state.pendingOrder.bill && state.pendingOrder.bill.bill_no || "bill") + ".pdf" });
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 4000);
      toast("Bill downloaded", "ok");
    } catch (err) {
      toast(err.message, "err");
    }
  }

  /* =============================================================== orders */
  async function loadOrders() {
    const host = S.clear($("#ordersList"));
    host.appendChild(el("div", { class: "skeleton", style: "height:110px" }));
    try {
      const res = await get("/api/orders?limit=25");
      S.clear(host);
      if (!res.orders.length) {
        host.appendChild(el("div", {
          class: "card card-pad center-text",
          text: "No orders yet. Start scanning.",
        }));
        return;
      }
      res.orders.forEach((o, i) => {
        const card = el("div", { class: "card order-card enter", style: { animationDelay: i * 50 + "ms" } });
        const badgeCls = o.status === "paid" || o.status === "completed" ? "badge-ok"
          : o.status === "cancelled" ? "badge-danger" : "badge-warn";
        card.innerHTML =
          '<div class="order-head">' +
          '<span class="order-no">' + esc(o.order_no) + "</span>" +
          '<span class="badge ' + badgeCls + '">' + esc(o.status.replace("_", " ")) + "</span>" +
          '<span class="grow"></span>' +
          '<b class="mono">' + rupee(o.total_paise) + "</b></div>" +
          '<div class="order-lines-preview"><span>' + esc(o.branch_name) + " / " + esc(o.store_name) +
          " - " + o.item_count + " item" + (o.item_count > 1 ? "s" : "") + "</span>" +
          "<span>" + esc(date(o.placed_at, true)) + "</span></div>";
        const row = el("div", { class: "row gap-10" });
        const viewBtn = el("button", { class: "btn btn-ghost btn-sm grow", html: icon("receipt") + "<span>Bill</span>" });
        viewBtn.addEventListener("click", () => {
          get("/api/orders/" + o.order_id).then((detail) => {
            state.pendingOrder = detail;
            show("bill");
          }).catch((e) => toast(e.message, "err"));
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
      node.setAttribute("disabled", "disabled");
      node.innerHTML = '<span class="spinner"></span><span>Working</span>';
      node.style.pointerEvents = "none";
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