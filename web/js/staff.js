/* Scan2Go store console */
(function () {
  "use strict";

  const { $, $$, el, get, post, money, rupee, date, toast, icon, session } = S;

  const state = {
    panel: "overview",
    inventory: null,
    scanner: null,
    camOn: false,
  };

  const NAV = [
    ["overview", "chart", "Overview"],
    ["exit", "qr", "Exit verification"],
    ["cash", "cash", "Cash counter"],
    ["inventory", "box", "Inventory"],
    ["restock", "plus", "Restock"],
    ["sales", "tag", "Sales report"],
  ];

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
    $("#btnOut").addEventListener("click", logout);
    $("#btnRefresh").addEventListener("click", () => renderPanel(state.panel));
    $("#btnQrCam").addEventListener("click", toggleCam);
    $("#btnQrTorch").addEventListener("click", () => toast("Switching torch is handled by your browser", "info"));
    $("#qrGo").addEventListener("click", () => verify($("#qrManual").value.trim()));
    $("#qrManual").addEventListener("keydown", (e) => { if (e.key === "Enter") verify($("#qrManual").value.trim()); });
    $("#cashGo").addEventListener("click", confirmCashByNo);
    $("#rsGo").addEventListener("click", doRestock);
    $("#btnRestock").addEventListener("click", () => go("restock"));
    $("#invQ").addEventListener("input", debounce(renderInventory, 220));
    $("#invLow").addEventListener("click", () => {
      $("#invLow").classList.toggle("on");
      renderInventory();
    });

    buildNav();

    if (session.access) {
      try {
        const me = await get("/api/auth/me");
        enter(me);
      } catch (e) { session.clear(); }
    }
  }

  function icons() {
    $("#gGo").innerHTML = icon("shield") + "<span>Sign in</span>";
    $("#btnOut").innerHTML = icon("logout") + "<span>Sign out</span>";
    $("#btnRefresh").innerHTML = icon("refresh") + "<span>Refresh</span>";
    $("#btnQrCam").innerHTML = icon("camera") + "<span>Start camera</span>";
    $("#btnQrTorch").innerHTML = icon("bolt") + "<span>Torch</span>";
    $("#qrGo").innerHTML = icon("checkCircle") + "<span>Verify pass</span>";
    $("#cashGo").innerHTML = icon("check") + "<span>Confirm cash</span>";
    $("#rsGo").innerHTML = icon("plus") + "<span>Add to stock</span>";
    $("#btnRestock").innerHTML = icon("plus") + "<span>Restock item</span>";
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
        err.textContent = tokens.user.role === "admin"
          ? "That is an admin account. Open the Admin console."
          : "This console is for store staff only.";
        err.classList.remove("hidden");
        return;
      }
      enter(tokens.user);
    } catch (e) {
      err.textContent = e.message;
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
    go("overview");
    startCam();
  }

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
    renderPanel(key);
    window.scrollTo({ top: 0 });
  }

  function renderPanel(key) {
    if (key === "overview") return loadOverview();
    if (key === "inventory") return loadInventory();
    if (key === "exit") return startCam();
    if (key === "cash") return loadCash();
    if (key === "sales") return loadSales();
    if (key === "restock") return loadMovements();
  }

  /* -------------------------------------------------------------- overview */
  async function loadOverview() {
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
      toast(e.message, "err");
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
      tb.innerHTML = '<tr><td colspan="7" class="text-dim center-text" style="padding:24px">No products match.</td></tr>';
      table.appendChild(tb);
    }
  }

  async function doRestock() {
    const err = $("#rsErr");
    err.classList.add("hidden");
    const barcode = $("#rsBarcode").value.trim();
    const quantity = Number($("#rsQty").value || 0);
    const pricePaise = $("#rsPrice").value ? Number($("#rsPrice").value) : null;
    const payload = {
      barcode: barcode,
      quantity: quantity,
      price_paise: pricePaise,
      batch_no: $("#rsBatch").value.trim() || null,
      expiry_date: $("#rsExpiry").value || null,
      note: $("#rsNote").value.trim() || null,
    };
    if (!barcode || payload.quantity < 1) {
      err.textContent = "Enter a barcode and a quantity of at least 1.";
      err.classList.remove("hidden");
      return;
    }
    try {
      let res;
      try {
        res = await post("/api/staff/inventory/restock", payload);
      } catch (e2) {
        // A pallet arrives with a barcode the catalogue has never seen. Rather
        // than dead-ending, ask for the item details and create it here, so
        // stock staff can list what they are holding.
        if (e2 && e2.code === "barcode_unknown") {
          const ok = await askNewProduct(barcode, quantity, pricePaise);
          if (!ok) { await loadInventory(); return; }
          res = await post("/api/staff/products", ok);
        } else {
          throw e2;
        }
      }
      toast(res.message, "ok");
      $("#rsQty").value = 1;
      await loadInventory();
      loadMovements();
    } catch (e) {
      err.textContent = e.message;
      err.classList.remove("hidden");
    }
  }

  /* Barcode is not in the catalogue: collect just enough to list the item. */
  function askNewProduct(barcode, quantity, pricePaise) {
    return new Promise((resolve) => {
      const name = prompt(
        "Barcode " + barcode + " is not in the catalogue.\n\n" +
        "Product name:", ""
      );
      if (!name || !name.trim()) { resolve(null); return; }
      const brand = prompt("Brand (optional):", "") || "";
      const category = prompt("Category (optional):", "General") || "General";
      const gstRaw = prompt("GST percent (0 / 5 / 12 / 18 / 28):", "5");
      const mrpRaw = prompt(
        "MRP in rupees" + (pricePaise ? " (sell price Rs." + (pricePaise / 100).toFixed(2) + ")" : "") + ":",
        pricePaise ? (pricePaise / 100).toFixed(2) : "0"
      );
      const gst = Number(gstRaw);
      const mrp = Number((mrpRaw || "0").replace(/[^\d.]/g, ""));
      resolve({
        barcode: barcode,
        name: name.trim(),
        brand: brand.trim(),
        category: category.trim() || "General",
        gst_percent: Number.isFinite(gst) ? gst : 5,
        mrp_paise: Number.isFinite(mrp) ? Math.round(mrp * 100) : 0,
        stock_qty: quantity,
        price_paise: pricePaise,
      });
    });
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
      // Try the rear camera, then loosen the constraint. `exact: "environment"`
      // throws OverconstrainedError on desktops, leaving the camera dead.
      const attempts = [
        { facingMode: { exact: "environment" } },
        { facingMode: { ideal: "environment" } },
        { facingMode: "environment" },
        true,
      ];
      let started = false, lastErr = null;
      for (const constraints of attempts) {
        try {
          await state.scanner.start(constraints,
            { fps: 10, qrbox: { width: 240, height: 240 }, aspectRatio: 1 }, onQr, () => {});
          started = true;
          break;
        } catch (err) {
          lastErr = err;
          const nm = String((err && (err.name || err.message)) || "");
          if (/NotAllowed|Permission|Security/i.test(nm)) break;
          try { state.scanner.clear(); } catch (e) { /* ignore */ }
        }
      }
      if (!started) throw lastErr || new Error("No camera available");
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
      host.innerHTML =
        '<div class="verdict ok"><div class="v-ic">' + icon("check") + "</div>" +
        "<h3>Exit approved</h3><p class='text-sm'>" + esc(res.message) + "</p>" +
        "<div class='grid' style='gap:8px;margin-top:16px;text-align:left'>" +
        kv("Order", res.order_no) + kv("Bill", res.bill_no) + kv("Customer", res.customer_name) +
        kv("Paid via", res.paid_via) + kv("Items", res.item_count) + kv("Total", rupee(res.total_paise)) +
        "</div></div>";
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