/* Scan2Go store console */
(function () {
  "use strict";

  const { $, $$, el, get, post, patch, money, rupee, date, toast, icon, session } = S;

  const state = {
    panel: "overview",
    inventory: null,
    offers: [],
    offerPicks: [],
    scanner: null,
    camOn: false,
    rsScanner: null,
    rsCamOn: false,
  };

  const NAV = [
    ["overview", "chart", "Overview"],
    ["exit", "qr", "Exit verification"],
    ["cash", "cash", "Cash counter"],
    ["inventory", "box", "Inventory"],
    ["offers", "tag", "Offers"],
    ["restock", "plus", "Restock"],
    ["sales", "bolt", "Sales report"],
  ];

  const PANEL_SUB = {
    overview: "Branch operations at a glance",
    exit: "Verify the customer's exit pass",
    cash: "Cash payments waiting to be confirmed",
    inventory: "What is on your shelves",
    offers: "Price promotions for this branch",
    restock: "Receive stock and see movements",
    sales: "The last 30 days at your branch",
  };

  /* ----------------------------------------------------------------- boot */
  async function boot() {
    S.ripple(document);
    ["#dashMark", "#sideMark"].forEach((sel, i) => {
      const node = $(sel);
      if (node) node.innerHTML = S.logo({ id: "st" + i, accent: "#FF5A1F", accent2: "#0E8F8F", spin: false });
    });
    icons();

    $("#gGo").addEventListener("click", login);
    $("#gPw").addEventListener("keydown", (e) => { if (e.key === "Enter") login(); });
    $$(".gate-user").forEach((g) => g.addEventListener("click", () => {
      $("#gId").value = g.dataset.fill;
      $("#gPw").focus();
    }));
    S.wirePasswordToggles();
    $("#btnOutM").innerHTML = icon("logout");
    $("#btnOutM").addEventListener("click", logout);
    $("#btnOut").addEventListener("click", logout);
    $("#btnRefresh").addEventListener("click", () => renderPanel(state.panel));
    $("#btnQrCam").addEventListener("click", toggleCam);
    $("#qrGo").addEventListener("click", () => verify($("#qrManual").value.trim()));
    $("#qrManual").addEventListener("keydown", (e) => { if (e.key === "Enter") verify($("#qrManual").value.trim()); });
    $("#cashGo").addEventListener("click", confirmCashByNo);
    $("#rsGo").addEventListener("click", doRestock);
    $("#btnRsCam").addEventListener("click", toggleRsCam);
    $("#btnRestock").addEventListener("click", () => go("restock"));
    $("#invQ").addEventListener("input", debounce(renderInventory, 220));
    $("#invLow").addEventListener("click", () => {
      $("#invLow").classList.toggle("on");
      renderInventory();
    });
    $("#npGo").addEventListener("click", addShelfProduct);
    $("#ofGo").addEventListener("click", addOffer);
    $("#ofType").addEventListener("change", renderOfferTypeFields);
    $("#ofSearch").addEventListener("input", debounce(renderOfferPicker, 180));
    $("#ofStack").addEventListener("click", () => $("#ofStack").classList.toggle("on"));
    $("#ofChips").addEventListener("click", (e) => {
      const btn = e.target.closest ? e.target.closest("[data-unpick]") : null;
      if (!btn) return;
      state.offerPicks = state.offerPicks.filter((it) => it.product_id !== btn.dataset.unpick);
      renderOfferPicker();
    });

    buildNav();

    /* live view: the counter refreshes itself every 15s while the console is open */
    setInterval(() => {
      if ($("#app").hidden || document.visibilityState !== "visible") return;
      if (state.panel === "overview") loadOverview(true);
      else if (state.panel === "cash") loadCash();
    }, 15000);

    if (session.access) {
      try {
        const me = await get("/api/auth/me");
        // only a store account may sit in this console; gate/cashier logins
        // belong on their own desks, anything else gets the gate screen
        if (me && me.role === "store") enter(me);
        else if (me && me.role === "gate") location.replace("/exit.html");
        else if (me && me.role === "cashier") location.replace("/cash.html");
        else session.clear();
      } catch (e) { session.clear(); }
    }
  }

  function icons() {
    $("#gGo").innerHTML = icon("shield") + "<span>Sign in</span>";
    $("#btnOut").innerHTML = icon("logout") + "<span>Sign out</span>";
    $("#btnRefresh").innerHTML = icon("refresh") + "<span>Refresh</span>";
    $("#btnQrCam").innerHTML = icon("camera") + "<span>Start camera</span>";
    $("#qrGo").innerHTML = icon("checkCircle") + "<span>Verify pass</span>";
    $("#cashGo").innerHTML = icon("check") + "<span>Confirm cash</span>";
    $("#rsGo").innerHTML = icon("plus") + "<span>Add to stock</span>";
    $("#btnRestock").innerHTML = icon("plus") + "<span>Restock item</span>";
    $("#btnRsCam").innerHTML = icon("camera") + "<span>Scan barcode</span>";
    $("#npGo").innerHTML = icon("box") + "<span>Put on the shelf</span>";
    $("#ofGo").innerHTML = icon("tag") + "<span>Create offer</span>";
  }

  function buildNav() {
    const side = S.clear($("#sideNav"));
    const tabs = S.clear($("#mTabs"));
    NAV.forEach(([key, ic, label]) => {
      const b = el("button", { type: "button", html: icon(ic) + "<span>" + label + "</span>" });
      b.addEventListener("click", () => go(key));
      b.dataset.nav = key;
      side.appendChild(b);
      const t = el("button", { type: "button", html: icon(ic) + "<span>" + label + "</span>" });
      t.addEventListener("click", () => go(key));
      t.dataset.nav = key;
      tabs.appendChild(t);
    });
    $$("[data-goto]").forEach((b) => b.addEventListener("click", () => go(b.dataset.goto)));
  }

  /* ----------------------------------------------------------------- auth */
  async function login() {
    const btn = $("#gGo");
    const err = $("#gErr");
    err.classList.add("hidden");
    btn.setAttribute("disabled", "");
    btn.innerHTML = '<span class="spinner"></span><span>Signing in</span>';
    try {
      const tokens = await post("/api/auth/login", {
        identifier: $("#gId").value.trim(),
        password: $("#gPw").value,
      });
      session.save(tokens);
      if (tokens.user.role !== "store") {
        session.clear();
        if (tokens.user.role === "gate") { location.replace("/exit.html"); return; }
        if (tokens.user.role === "cashier") { location.replace("/cash.html"); return; }
        err.textContent = tokens.user.role === "admin"
          ? "That is an admin account. Open the Admin console."
          : "This console is for store staff only.";
        err.classList.remove("hidden");
        return;
      }
      enter(tokens.user);
    } catch (e) {
      err.textContent = (e.status === 401 || e.code === "bad_credentials")
        ? "Wrong mobile or password. Check both — the password is case-sensitive."
        : e.message;
      err.classList.remove("hidden");
    } finally {
      btn.removeAttribute("disabled");
      icons();
    }
  }

  function enter(user) {
    $("#gate").hidden = true;
    $("#app").hidden = false;
    $("#whoName").textContent = user.full_name || user.phone;
    $("#whoBranch").textContent = (user.branch_name || "No branch") + (user.store_name ? " / " + user.store_name : "");
    // mobile header: profile + sign-out live in the sidebar on desktop, but the
    // sidebar is hidden under 1000px, so the chip is the only profile on a phone
    $("#acctName").textContent = user.full_name || user.phone || "Staff";
    $("#acctRole").textContent = "Store staff";
    $("#acctAv").textContent = ((user.full_name || user.phone || "?").trim()[0] || "?").toUpperCase();
    go("overview");
    trapBack();
  }

  /* The console is a single screen, so the phone's back gesture must not walk
     out into the customer app or land on a stale half-signed-in page. Swallow
     it while the console is open; the nav links are the way out. */
  function trapBack() {
    try {
      history.replaceState({ qcConsole: true }, "", location.pathname);
      history.pushState({ qcConsole: true }, "", location.pathname);
    } catch (e) { /* history unavailable */ }
  }

  window.addEventListener("popstate", (e) => {
    if (!$("#app") || $("#app").hidden) return;
    if (!(e.state && e.state.qcConsole)) {
      // pushed back past our sentinel entry: put it back so back stays inert
      try { history.pushState({ qcConsole: true }, "", location.pathname); } catch (err) {}
    }
  });

  async function logout() {
    try { await post("/api/auth/logout", { refresh_token: session.refresh }); } catch (e) {}
    session.clear();
    stopCam();
    location.reload();
  }

  /* ---------------------------------------------------------------- panel */
  function go(key) {
    state.panel = key;
    $$(".panel").forEach((p) => p.classList.toggle("active", p.dataset.panel === key));
    $$("[data-nav]").forEach((b) => b.classList.toggle("active", b.dataset.nav === key));
    const meta = NAV.find((n) => n[0] === key);
    $("#pTitle").textContent = meta ? meta[2] : "";
    $("#pSub").textContent = PANEL_SUB[key] || "";
    renderPanel(key);
    window.scrollTo({ top: 0 });
  }

  function renderPanel(key) {
    if (key === "overview") return loadOverview();
    if (key === "inventory") return loadInventory();
    if (key === "offers") return loadOffers();
    if (key === "exit") return startCam();
    if (key === "cash") return loadCash();
    if (key === "sales") return loadSales();
    if (key === "restock") return loadMovements();
  }

  /* -------------------------------------------------------------- overview */
  async function loadOverview(silent) {
    try {
      const [sum, top, cash] = await Promise.all([
        get("/api/staff/summary"),
        get("/api/staff/top-sellers?days=30&limit=6"),
        get("/api/staff/pending-cash"),
      ]);
      const tiles = [
        ["box", "Skus live", String(sum.branch_name), ""],
        ["cash", "Revenue today", rupee(sum.revenue_today_paise), sum.orders_today + " paid orders", "cyan"],
        ["clock", "Cash pending", String(sum.pending_cash_count), "waiting at the counter", "amber"],
        ["alert", "Low stock", String(sum.low_stock_count), "items to reorder", "lime"],
      ];
      S.clear($("#statTiles")).innerHTML = tiles.map(([ic, k, v, s, tone]) =>
        '<div class="stat enter ' + (tone || "") + '"><div class="st-ic">' + icon(ic) + "</div>" +
        '<div class="st-val">' + esc(v) + "</div><div class=\"st-key\">" + esc(k) + "</div>" +
        (s ? '<div class="st-sub">' + esc(s) + "</div>" : "") + "</div>").join("");

      const max = Math.max.apply(null, top.map((t) => t.units_sold).concat([1]));
      S.clear($("#topList")).innerHTML = top.length ? top.map((t, i) =>
        '<div class="bar-row"><div class="row between text-sm"><span>' +
        '<b>' + esc(t.name) + "</b></span><span class=\"mono\">" + t.units_sold + " units / " + rupee(t.revenue_paise) +
        "</span></div><div class=\"bar-track\"><div class=\"bar-fill\" style=\"width:" +
        Math.round((t.units_sold / max) * 100) + "%;animation-delay:" + i * 70 + "ms\"></div></div></div>").join("")
        : '<p class="text-dim text-sm">No sales in this window yet.</p>';

      renderCashTable(cash);
    } catch (e) {
      if (!silent) toast(e.message, "err");
    }
  }

  /* ------------------------------------------------------------- inventory */
  async function loadInventory() {
    try {
      state.inventory = await get("/api/staff/inventory");
      renderInventory();
    } catch (e) { toast(e.message, "err"); }
  }

  function renderInventory() {
    const inv = state.inventory;
    if (!inv) return;
    const q = $("#invQ").value.trim().toLowerCase();
    const lowOnly = $("#invLow").classList.contains("on");
    const rows = inv.items.filter((i) =>
      (!lowOnly || i.is_low) && (!q || i.name.toLowerCase().includes(q) || i.barcode.includes(q)));

    $("#invCount").textContent = inv.total_skus + " SKUs";
    $("#invUnits").textContent = inv.total_stock + " units";
    $("#invLowCount").textContent = inv.low_stock_count + " low";

    const table = $("#invTable");
    S.clear(table).innerHTML =
      "<thead><tr><th>Product</th><th>Barcode</th><th class='num'>Price</th><th class='num'>Stock</th>" +
      "<th class='num'>Weight</th><th>Mfg / Exp</th>" +
      "<th class='num'>Sold</th><th class='num'>Revenue</th><th></th></tr></thead>";
    const body = el("tbody");
    rows.forEach((i) => {
      const tr = el("tr");
      tr.innerHTML =
        "<td><div class='stack'><b>" + esc(i.name) + "</b><small class='text-dim'>" + esc(i.brand) +
        (i.batch_no ? " / batch " + esc(i.batch_no) : "") + "</small></div></td>" +
        "<td class='mono text-sm'>" + esc(i.barcode) + "</td>" +
        "<td class='num'>" + rupee(i.price_paise) + "</td>" +
        "<td class='num'><b class='" + (i.is_low ? "amber" : "") + "'>" + i.stock_qty + "</b></td>" +
        "<td class='num text-sm'>" + (i.weight_g ? i.weight_g + " g" : "-") + "</td>" +
        "<td class='text-sm text-dim'>" +
        (i.manufactured_date || i.expiry_date
          ? esc((i.manufactured_date || "-").slice(0, 10)) + " / " + esc((i.expiry_date || "-").slice(0, 10))
          : "-") + "</td>" +
        "<td class='num'>" + i.units_sold + "</td>" +
        "<td class='num'>" + rupee(i.revenue_paise) + "</td>" +
        "<td><div class='row-actions'><button class='btn btn-ghost btn-sm' data-barcode='" + esc(i.barcode) +
        "' data-name='" + esc(i.name) + "' type='button'>Restock</button></div></td>";
      tr.querySelector("button").addEventListener("click", () => {
        go("restock");
        $("#rsBarcode").value = i.barcode;
        $("#rsNote").value = "Restock " + i.name;
      });
      body.appendChild(tr);
    });
    table.appendChild(body);
    if (!rows.length) {
      const tb = el("tbody");
      tb.innerHTML = '<tr><td colspan="9" class="text-dim center-text" style="padding:24px">No products match.</td></tr>';
      table.appendChild(tb);
    }
  }

  async function doRestock() {
    const err = $("#rsErr");
    err.classList.add("hidden");
    const payload = {
      barcode: $("#rsBarcode").value.trim(),
      quantity: Number($("#rsQty").value || 0),
      price_paise: $("#rsPrice").value ? Number($("#rsPrice").value) : null,
      batch_no: $("#rsBatch").value.trim() || null,
      weight_g: $("#rsWeight").value ? Number($("#rsWeight").value) : null,
      manufactured_date: $("#rsMfg").value || null,
      expiry_date: $("#rsExpiry").value || null,
      note: $("#rsNote").value.trim() || null,
    };
    if (!payload.barcode || payload.quantity < 1) {
      err.textContent = "Enter a barcode and a quantity of at least 1.";
      err.classList.remove("hidden");
      return;
    }
    try {
      const res = await post("/api/staff/inventory/restock", payload);
      toast(res.message, "ok");
      $("#rsQty").value = 1;
      await loadInventory();
      loadMovements();
    } catch (e) {
      err.textContent = e.message;
      err.classList.remove("hidden");
    }
  }

  async function loadMovements() {
    const host = S.clear($("#moveList"));
    host.appendChild(el("div", { class: "skeleton", style: "height:60px" }));
    try {
      const rows = await get("/api/staff/movements?limit=12");
      S.clear(host);
      if (!rows.length) { host.appendChild(el("p", { class: "text-dim text-sm", text: "No movements yet." })); return; }
      rows.forEach((r) => {
        host.appendChild(el("div", {
          class: "row between card-glass card-pad",
          html: '<div class="stack"><b class="text-sm">' + esc(r.product) + "</b><small class='text-dim'>" +
            esc(r.note || r.reason) + " / " + esc(date(r.created_at, true)) + "</small></div>" +
            '<span class="badge ' + (r.delta > 0 ? "badge-ok" : "badge-info") + '">' +
            (r.delta > 0 ? "+" : "") + r.delta + "</span>",
        }));
      });
    } catch (e) {
      S.clear(host);
      host.appendChild(el("p", { class: "text-dim text-sm", text: e.message }));
    }
  }

  /* ------------------------------------------------------------------ exit */
  async function startCam() {
    if (state.camOn || !("Html5Qrcode" in window)) return;
    try {
      state.scanner = new Html5Qrcode("qrMount", { verbose: false });
      await state.scanner.start({ facingMode: "environment" },
        { fps: 10, qrbox: { width: 240, height: 240 }, aspectRatio: 1 }, onQr, () => {});
      state.camOn = true;
      $("#btnQrCam").innerHTML = icon("camera") + "<span>Stop camera</span>";
    } catch (e) {
      toast("Camera unavailable. Paste the pass code instead.", "info", 4200);
    }
  }

  function stopCam() {
    if (state.scanner && state.camOn) {
      state.scanner.stop().catch(() => {}).then(() => state.scanner.clear()).catch(() => {});
    }
    state.scanner = null;
    state.camOn = false;
  }

  function toggleCam() {
    if (state.camOn) { stopCam(); $("#btnQrCam").innerHTML = icon("camera") + "<span>Start camera</span>"; }
    else startCam();
  }

  /* ------------------------------------------------------- restock camera */
  /* Restock works by scanning only: the barcode comes off the product,
     never a typed field, so wrong-item restocks cannot happen. */
  async function startRsCam() {
    if (state.rsCamOn || !("Html5Qrcode" in window) || !$("#rsMount")) return;
    try {
      state.rsScanner = new Html5Qrcode("rsMount", { verbose: false });
      await state.rsScanner.start({ facingMode: "environment" },
        { fps: 10, qrbox: { width: 260, height: 120 } }, onRsScan, () => {});
      state.rsCamOn = true;
      $("#btnRsCam").innerHTML = icon("camera") + "<span>Stop camera</span>";
    } catch (e) {
      toast("Camera unavailable. Check the camera permission.", "err", 4200);
    }
  }

  function stopRsCam() {
    if (state.rsScanner && state.rsCamOn) {
      state.rsScanner.stop().catch(() => {}).then(() => state.rsScanner.clear()).catch(() => {});
    }
    state.rsScanner = null;
    state.rsCamOn = false;
  }

  function toggleRsCam() {
    if (state.rsCamOn) { stopRsCam(); $("#btnRsCam").innerHTML = icon("camera") + "<span>Scan barcode</span>"; }
    else startRsCam();
  }

  function onRsScan(text) {
    const code = String(text || "").trim();
    if (!code) return;
    S.haptics(20);
    $("#rsBarcode").value = code;
    toast("Scanned " + code, "ok", 1600);
    stopRsCam();
    $("#btnRsCam").innerHTML = icon("camera") + "<span>Scan barcode</span>";
  }

  function onQr(text) {
    const code = String(text || "").trim();
    if (!code) return;
    S.haptics(20);
    verify(code);
  }

  async function verify(code) {
    if (!code) { toast("Scan or paste a pass first", "info"); return; }
    const host = $("#verdictHost");
    host.innerHTML = '<div class="stack gap-10" style="justify-items:center"><div class="spinner spinner-lg"></div><p class="text-dim text-sm">Checking the pass</p></div>';
    try {
      const res = await post("/api/staff/exit/verify", { code: code });
      const items = (res.items || []).map((i) =>
        '<div class="row between text-sm" style="padding:4px 0"><span>' + esc(i.name) +
        ' <span class="text-dim">x' + i.qty + '</span></span><span class="mono">' +
        rupee(i.total_paise) + "</span></div>").join("")
        || "<p class='text-dim text-sm'>No items on this bill.</p>";
      host.innerHTML =
        '<div class="verdict ok"><div class="v-ic">' + icon("check") + "</div>" +
        "<h3>Exit approved</h3><p class='text-sm'>" + esc(res.message) + "</p>" +
        "<div class='grid' style='gap:8px;margin-top:16px;text-align:left'>" +
        kv("Order", res.order_no) + kv("Bill", res.bill_no) + kv("Customer", res.customer_name) +
        kv("Paid via", res.paid_via) + kv("Items", res.item_count) + kv("Total", rupee(res.total_paise)) +
        "</div><div class='divider'></div><div style='text-align:left'>" + items + "</div></div>";
      S.haptics(40);
      toast("Exit approved", "ok");
      loadOverview();
    } catch (e) {
      host.innerHTML =
        '<div class="verdict bad"><div class="v-ic">' + icon("x") + "</div>" +
        "<h3>Do not allow exit</h3><p class='text-sm'>" + esc(e.message) + "</p>" +
        "<small class='text-dim'>Code: " + esc(String(e.code || "")) + "</small></div>";
      S.haptics([30, 60, 30]);
      toast(e.message, "err", 5000);
    }
  }

  function kv(k, v) {
    return '<div class="row between text-sm"><span class="text-dim">' + esc(k) + "</span><b>" +
      esc(v == null ? "-" : v) + "</b></div>";
  }

  /* ------------------------------------------------------------------ cash */
  async function loadCash() {
    try {
      renderCashTable(await get("/api/staff/pending-cash"));
    } catch (e) { toast(e.message, "err"); }
  }

  function renderCashTable(list) {
    const table = S.clear($("#cashTable"));
    table.innerHTML = "<thead><tr><th>Order</th><th>When</th><th class='num'>Items</th><th class='num'>Amount</th><th></th></tr></thead>";
    const body = el("tbody");
    if (!list.length) {
      body.innerHTML = '<tr><td colspan="5" class="text-dim center-text" style="padding:26px">Cash counter is clear.</td></tr>';
    }
    list.forEach((o) => {
      const tr = el("tr");
      tr.innerHTML =
        "<td class='mono'>" + esc(o.order_no) + "</td>" +
        "<td class='text-sm text-dim'>" + esc(date(o.placed_at, true)) + "</td>" +
        "<td class='num'>" + o.item_count + "</td>" +
        "<td class='num'><b>" + rupee(o.total_paise) + "</b></td>" +
        "<td><div class='row-actions'><button class='btn btn-primary btn-sm' type='button'>Confirm cash</button></div></td>";
      tr.querySelector("button").addEventListener("click", () => confirmCash(o.order_no));
      body.appendChild(tr);
    });
    table.appendChild(body);
  }

  async function confirmCashByNo() {
    const v = $("#cashOrder").value.trim();
    if (!v) { toast("Enter an order number", "info"); return; }
    await confirmCash(v.toUpperCase());
  }

  async function confirmCash(orderNo) {
    const err = $("#cashErr");
    err.classList.add("hidden");
    try {
      const res = await post("/api/staff/cash/confirm", { order_no: orderNo });
      toast(res.message, "ok", 4200);
      $("#cashOrder").value = "";
      loadCash();
      loadOverview();
      return res;
    } catch (e) {
      err.textContent = e.message;
      err.classList.remove("hidden");
      toast(e.message, "err", 4600);
      throw e;
    }
  }

  /* ----------------------------------------------------------------- sales */
  async function loadSales() {
    try {
      const rep = await get("/api/staff/sales?days=30");
      const tiles = [
        ["chart", "Orders", String(rep.orders_count), "in the last 30 days"],
        ["tag", "Gross", rupee(rep.gross_paise), "before discounts"],
        ["bolt", "Discounts", rupee(rep.discount_paise), "given to customers", "lime"],
        ["cash", "Net billed", rupee(rep.net_paise), "including GST", "cyan"],
      ];
      S.clear($("#salesTiles")).innerHTML = tiles.map(([ic, k, v, s, tone]) =>
        '<div class="stat enter ' + (tone || "") + '"><div class="st-ic">' + icon(ic) + "</div>" +
        '<div class="st-val">' + esc(v) + "</div><div class='st-key'>" + esc(k) + "</div>" +
        '<div class="st-sub">' + esc(s) + "</div></div>").join("");

      const max = Math.max.apply(null, rep.top_sellers.map((t) => t.units_sold).concat([1]));
      S.clear($("#salesBars")).innerHTML = rep.top_sellers.length ? rep.top_sellers.map((t, i) =>
        '<div class="bar-row"><div class="row between text-sm"><span><b>' + esc(t.name) +
        "</b></span><span class='mono'>" + t.units_sold + " units</span></div>" +
        "<div class='bar-track'><div class='bar-fill' style='width:" +
        Math.round((t.units_sold / max) * 100) + "%;animation-delay:" + i * 60 + "ms'></div></div></div>").join("")
        : '<p class="text-dim text-sm">No sales yet.</p>';
    } catch (e) { toast(e.message, "err"); }
  }

  /* --------------------------------------------------------------- offers */
  /* Offers belong to the branch: the console only sells down stock it has.
     The API locks every offer created here to the signed-in staff's branch. */
  async function loadOffers() {
    try {
      if (!state.inventory) loadInventory();
      state.offers = await get("/api/staff/offers");
      renderOfferPicker();
      renderOffers();
    } catch (e) { toast(e.message, "err"); }
  }

  function offerValue(o) {
    return o.offer_type === "percent" ? o.discount_percent + "% off"
      : o.offer_type === "flat" ? rupee(o.discount_paise) + " off"
        : o.offer_type === "buy_x_get_y" ? "buy " + o.buy_qty + " get " + o.get_qty + " free"
          : "combo at " + rupee(o.combo_price_paise);
  }

  function renderOffers() {
    const offers = state.offers || [];
    const table = S.clear($("#oTable"));
    table.innerHTML = "<thead><tr><th>Offer</th><th class='num'>Value</th><th>Items</th><th>Scope</th><th>State</th><th></th></tr></thead>";
    const body = el("tbody");
    if (!offers.length) {
      body.innerHTML = '<tr><td colspan="6" class="text-dim center-text" style="padding:24px">No offers at this branch yet. Create the first one above.</td></tr>';
      table.appendChild(body);
      return;
    }
    const byId = {};
    ((state.inventory && state.inventory.items) || []).forEach((i) => { byId[i.product_id] = i; });
    offers.forEach((o) => {
      const items = o.product_ids.length > 1
        ? o.product_ids.length + " items: " + o.product_ids.map((pid) => byId[pid] ? byId[pid].name : "removed item").slice(0, 3).join(", ") +
          (o.product_ids.length > 3 ? " +" + (o.product_ids.length - 3) : "")
        : o.product_ids.length === 1
          ? (byId[o.product_ids[0]] ? byId[o.product_ids[0]].name : "removed item")
          : "-";
      const tr = el("tr");
      tr.innerHTML =
        "<td><div class='stack'><b>" + esc(o.name) + "</b><small class='text-dim'>" +
        esc(items) + "</small></div></td>" +
        "<td class='num'><b>" + esc(offerValue(o)) + "</b></td>" +
        "<td class='num'>" + o.product_ids.length + "</td>" +
        "<td><span class='badge badge-info'>this branch</span>" + (o.is_stackable ? " <span class='badge'>stacks</span>" : "") + "</td>" +
        "<td><span class='badge " + (o.is_active ? "badge-ok" : "badge-danger") + "'>" + (o.is_active ? "live" : "paused") + "</span></td>" +
        "<td><div class='row-actions'><button class='btn btn-sm " + (o.is_active ? "btn-ghost" : "btn-ok") +
        "' type='button'>" + (o.is_active ? "Pause" : "Activate") + "</button></div></td>";
      tr.querySelector("button").addEventListener("click", () => toggleOffer(o));
      body.appendChild(tr);
    });
    table.appendChild(body);
  }

  async function toggleOffer(o) {
    try {
      await patch("/api/staff/offers/" + o.id, {
        name: o.name,
        description: o.description,
        offer_type: o.offer_type,
        product_ids: o.product_ids,
        branch_id: o.branch_id,
        discount_percent: o.discount_percent,
        discount_paise: o.discount_paise,
        buy_qty: o.buy_qty,
        get_qty: o.get_qty,
        combo_price_paise: o.combo_price_paise,
        priority: o.priority,
        is_stackable: o.is_stackable,
        max_discount_paise: o.max_discount_paise,
        is_active: !o.is_active,
      });
      toast(o.name + (o.is_active ? " paused" : " back on"), "ok");
      loadOffers();
    } catch (e) { toast(e.message, "err"); }
  }

  function renderOfferTypeFields() {
    const t = $("#ofType").value;
    $$("[data-tfield]").forEach((f) => f.classList.toggle("hidden", f.dataset.tfield !== t));
  }

  function renderOfferPicker() {
    renderOfferChips();
    const host = S.clear($("#ofPicker"));
    const inv = (state.inventory && state.inventory.items) || [];
    if (!inv.length) {
      if (state.offerPicks.length) return;
      host.appendChild(el("p", { class: "text-dim text-sm", text: "Your shelf is empty — add a product below or restock first, then offers can use it." }));
      return;
    }
    const q = $("#ofSearch").value.trim().toLowerCase();
    const chosen = new Set(state.offerPicks.map((p) => p.product_id));
    const rows = inv
      .filter((i) => !chosen.has(i.product_id) && (!q || i.name.toLowerCase().includes(q) || i.barcode.includes(q)))
      .slice(0, q ? 8 : 5);
    if (!rows.length) {
      host.appendChild(el("p", { class: "text-dim text-xs", text: q ? "Nothing on the shelf matches." : "Search the shelf above to pick offer items." }));
      return;
    }
    rows.forEach((i) => {
      const row = el("div", { class: "row between card-glass card-pad" });
      row.innerHTML =
        '<div class="stack gap-0"><b class="text-sm">' + esc(i.name) + "</b>" +
        "<small class='text-dim mono'>" + esc(i.barcode) + (i.brand ? " / " + esc(i.brand) : "") + "</small></div>" +
        '<div class="row gap-10"><span class="mono text-sm">' + rupee(i.price_paise) + "</span>" +
        '<button class="icon-btn sm" type="button" aria-label="Add to offer">' + icon("plus") + "</button></div>";
      row.querySelector("button").addEventListener("click", () => {
        state.offerPicks.push(i);
        renderOfferPicker();
      });
      host.appendChild(row);
    });
  }

  function renderOfferChips() {
    const host = $("#ofChips");
    host.classList.toggle("hidden", !state.offerPicks.length);
    S.clear(host).innerHTML = state.offerPicks.map((i) =>
      '<span class="badge badge-brand" style="padding-right:6px">' + esc(i.name) +
      '<button type="button" aria-label="Remove" data-unpick="' + esc(i.product_id) +
      '" style="background:none;border:0;color:inherit;cursor:pointer;padding:0 2px 0 4px;line-height:1">' + icon("x") + "</button></span>").join("");
  }

  async function addOffer() {
    const err = $("#ofErr");
    err.classList.add("hidden");
    const fail = (m) => { err.textContent = m; err.classList.remove("hidden"); return true; };
    if (!state.offerPicks.length) return fail("Pick at least one shelf item for the offer.");
    const name = $("#ofName").value.trim();
    if (name.length < 2) return fail("Give the offer a name.");
    const type = $("#ofType").value;
    const payload = {
      name: name,
      offer_type: type,
      product_ids: state.offerPicks.map((p) => p.product_id),
      priority: 50,
      is_stackable: $("#ofStack").classList.contains("on"),
      max_discount_paise: $("#ofMax").value ? Number($("#ofMax").value) : null,
      is_active: true,
    };
    if (type === "percent") {
      payload.discount_percent = Number($("#ofPct").value || 0);
      if (payload.discount_percent < 1) return fail("Set the discount percent between 1 and 100.");
    } else if (type === "flat") {
      payload.discount_paise = Number($("#ofFlat").value || 0);
      if (payload.discount_paise < 1) return fail("Set the flat discount in paise (at least 1).");
    } else if (type === "buy_x_get_y") {
      payload.buy_qty = Number($("#ofBuy").value || 0);
      payload.get_qty = Number($("#ofGet").value || 0);
      if (payload.buy_qty < 1 || payload.get_qty < 1) return fail("Set both the buy and free quantities.");
    } else {
      payload.combo_price_paise = Number($("#ofCombo").value || 0);
      payload.min_qty = 2;
      if (payload.combo_price_paise < 1) return fail("Set the combo price in paise (at least 1).");
    }
    const btn = $("#ofGo");
    btn.innerHTML = '<span class="spinner"></span><span>Creating</span>';
    try {
      await post("/api/staff/offers", payload);
      toast(name + " is live at your branch", "ok", 4200);
      $("#ofName").value = "";
      $("#ofSearch").value = "";
      state.offerPicks = [];
      await loadOffers();
    } catch (e) { fail(e.message); }
    finally { btn.innerHTML = icon("tag") + "<span>Create offer</span>"; }
  }

  /* --------------------------------------------- add a product to the shelf */
  async function addShelfProduct() {
    const err = $("#npErr");
    err.classList.add("hidden");
    const fail = (m) => { err.textContent = m; err.classList.remove("hidden"); return true; };
    const barcode = $("#npBarcode").value.trim();
    const name = $("#npName").value.trim();
    if (!barcode || !name) return fail("Barcode and product name are required.");
    if (barcode.length < 8) return fail("Barcodes are 8 digits or more.");
    const payload = {
      barcode: barcode,
      name: name,
      brand: $("#npBrand").value.trim(),
      category: $("#npCategory").value.trim() || "General",
      gst_percent: Number($("#npGst").value || 5),
      unit: $("#npUnit").value || "pc",
      mrp_paise: Number($("#npMrp").value || 0),
      stock_qty: Number($("#npStock").value || 0),
      low_stock_threshold: Number($("#npLow").value || 5),
      weight_g: Number($("#npWeight").value || 0),
      manufactured_date: $("#npMfg").value || null,
      expiry_date: $("#npExp").value || null,
    };
    if ($("#npPrice").value) payload.price_paise = Number($("#npPrice").value);
    const btn = $("#npGo");
    btn.innerHTML = '<span class="spinner"></span><span>Listing</span>';
    try {
      const res = await post("/api/staff/products", payload);
      toast(res.message || (name + " is on the shelf"), "ok", 4200);
      $("#npBarcode").value = ""; $("#npName").value = ""; $("#npBrand").value = "";
      await loadInventory();
    } catch (e) { fail(e.message); }
    finally { btn.innerHTML = icon("box") + "<span>Put on the shelf</span>"; }
  }

  /* ----------------------------------------------------------------- utils */
  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }
  function debounce(fn, ms) {
    let t;
    return function () { clearTimeout(t); t = setTimeout(fn, ms); };
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();