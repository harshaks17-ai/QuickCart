/* Scan2Go admin console */
(function () {
  "use strict";

  const { $, $$, el, get, post, patch, rupee, date, toast, icon, session } = S;

  const state = { panel: "overview", stores: [], products: [] };

  const NAV = [
    ["overview", "chart", "Overview"],
    ["users", "users", "Users"],
    ["stores", "store", "Stores and branches"],
    ["catalogue", "box", "Catalogue"],
    ["offers", "tag", "Offers"],
    ["reports", "bolt", "Reports"],
    ["feedback", "send", "Feedback"],
  ];

  async function boot() {
    S.ripple(document);
    ["#dashMark", "#sideMark"].forEach((sel, i) => {
      const node = $(sel);
      if (node) node.innerHTML = S.logo({ id: "ad" + i, accent: "#5A4AE3", accent2: "#0E8F8F", spin: false });
    });
    icons();
    buildNav();

    $("#gGo").addEventListener("click", login);
    $("#gPw").addEventListener("keydown", (e) => { if (e.key === "Enter") login(); });
    $$(".gate-user").forEach((g) => g.addEventListener("click", () => { $("#gId").value = g.dataset.fill; $("#gPw").focus(); }));
    S.wirePasswordToggles();
    $("#btnOutM").innerHTML = icon("logout");
    $("#btnOutM").addEventListener("click", logout);
    $("#btnOut").addEventListener("click", logout);
    $("#btnRefresh").addEventListener("click", () => renderPanel(state.panel));
    $("#uQ").addEventListener("input", debounce(renderUsers, 250));
    $("#uRole").addEventListener("change", renderUsers);
    $("#pQ").addEventListener("input", debounce(renderProducts, 250));
    $("#bGo").addEventListener("click", addBranch);
    $("#npGo").addEventListener("click", addProduct);
    $("#ofGo").addEventListener("click", addOffer);
    $("#ofStack").addEventListener("click", () => $("#ofStack").classList.toggle("on"));
    $("#btnSweep").addEventListener("click", async () => {
      const r = await post("/api/admin/verify/sweep", {});
      toast("Checked " + r.checked + " payment(s), confirmed " + r.confirmed, "ok");
      go("overview");
    });
    $("#fbFilter").addEventListener("change", loadFeedback);
    $("#fbReload").addEventListener("click", loadFeedback);
    $("#btnCleanup").addEventListener("click", async () => {
      const r = await post("/api/admin/cleanup/carts", {});
      toast(r.abandoned + " abandoned cart(s) closed", "ok");
    });

    if (session.access) {
      try {
        const me = await get("/api/auth/me");
        // only an admin token may open this console; a store or customer token
        // would render a screen whose every call is rejected
        if (me && me.role === "admin") enter(me);
        else session.clear();
      } catch (e) { session.clear(); }
    }
  }

  function icons() {
    $("#gGo").innerHTML = icon("shield") + "<span>Sign in</span>";
    $("#btnOut").innerHTML = icon("logout") + "<span>Sign out</span>";
    $("#btnRefresh").innerHTML = icon("refresh") + "<span>Refresh</span>";
    $("#btnSweep").innerHTML = icon("shield") + "<span>Run payment verification sweep</span>";
    $("#btnCleanup").innerHTML = icon("trash") + "<span>Close abandoned carts</span>";
    $("#bGo").innerHTML = icon("plus") + "<span>Add branch</span>";
    $("#npGo").innerHTML = icon("plus") + "<span>Add product</span>";
    $("#ofGo").innerHTML = icon("tag") + "<span>Create offer</span>";
  }

  function buildNav() {
    const side = S.clear($("#sideNav"));
    const tabs = S.clear($("#mTabs"));
    NAV.forEach(([key, ic, label]) => {
      [[side], [tabs]].forEach(([host]) => {
        const b = el("button", { type: "button", dataset: { nav: key }, html: icon(ic) + "<span>" + label + "</span>" });
        b.addEventListener("click", () => go(key));
        host.appendChild(b);
      });
    });
  }

  /* ------------------------------------------------------------------ auth */
  async function login() {
    const btn = $("#gGo");
    const err = $("#gErr");
    err.classList.add("hidden");
    btn.innerHTML = '<span class="spinner"></span><span>Signing in</span>';
    try {
      const tokens = await post("/api/auth/login", {
        identifier: $("#gId").value.trim(),
        password: $("#gPw").value,
      });
      if (tokens.user.role !== "admin") {
        session.clear();
        err.textContent = "That account is not an administrator.";
        err.classList.remove("hidden");
        return;
      }
      session.save(tokens);
      enter(tokens.user);
    } catch (e) {
      err.textContent = (e.status === 401 || e.code === "bad_credentials")
        ? "Wrong mobile or password. Check both — the password is case-sensitive."
        : e.message;
      err.classList.remove("hidden");
    } finally { icons(); }
  }

  function enter(user) {
    $("#gate").hidden = true;
    $("#app").hidden = false;
    $("#whoName").textContent = user.full_name || user.phone;
    $("#acctName").textContent = user.full_name || user.phone || "Admin";
    $("#acctRole").textContent = "Administrator";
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
    location.reload();
  }

  /* ----------------------------------------------------------------- panel */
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
    if (key === "overview") loadOverview();
    if (key === "users") renderUsers();
    if (key === "stores") loadStores();
    if (key === "catalogue") loadProducts();
    if (key === "offers") loadOffers();
    if (key === "reports") loadReports();
    if (key === "feedback") loadFeedback();
  }

  /* -------------------------------------------------------------- overview */
  async function loadOverview() {
    try {
      const [ov, reports] = await Promise.all([
        get("/api/admin/overview"),
        get("/api/admin/reports/sales?days=30"),
      ]);
      const tiles = [
        ["users", "Customers", ov.customers_total, ov.customers_active + " active", "cyan"],
        ["store", "Branches", ov.branches_total, ov.stores_total + " store(s)"],
        ["cash", "Revenue today", rupee(ov.revenue_today_paise), ov.orders_today + " orders", "cyan"],
        ["bolt", "Revenue this month", rupee(ov.revenue_month_paise), ov.orders_total + " orders lifetime", "lime"],
      ];
      S.clear($("#statTiles")).innerHTML = tiles.map(([ic, k, v, s, tone]) =>
        '<div class="stat enter ' + (tone || "") + '"><div class="st-ic">' + icon(ic) + "</div>" +
        '<div class="st-val">' + esc(v) + "</div><div class='st-key'>" + esc(k) + "</div>" +
        '<div class="st-sub">' + esc(s) + "</div></div>").join("");

      const max = Math.max.apply(null, reports.map((r) => r.net_paise).concat([1]));
      S.clear($("#branchBars")).innerHTML = reports.map((r, i) =>
        '<div class="bar-row"><div class="row between text-sm"><span><b>' + esc(r.branch_name) + "</b></span>" +
        '<span class="mono">' + rupee(r.net_paise) + " / " + r.orders_count + " orders</span></div>" +
        "<div class='bar-track'><div class='bar-fill' style='width:" +
        Math.round((r.net_paise / max) * 100) + "%;animation-delay:" + i * 70 + "ms'></div></div></div>").join("");
    } catch (e) { toast(e.message, "err"); }
  }

  /* ----------------------------------------------------------------- users */
  async function renderUsers() {
    const table = S.clear($("#uTable"));
    table.innerHTML = "<thead><tr><th>User</th><th>Contact</th><th>Role</th><th>Branch</th><th>Last seen</th><th>State</th><th></th></tr></thead>";
    const body = el("tbody");
    body.innerHTML = '<tr><td colspan="7"><div class="skeleton" style="height:44px"></div></td></tr>';
    table.appendChild(body);
    try {
      const q = $("#uQ").value.trim();
      const role = $("#uRole").value;
      const res = await get("/api/admin/users?limit=200&q=" + encodeURIComponent(q) + (role ? "&role=" + role : ""));
      S.clear(body);
      if (!res.users.length) {
        body.innerHTML = '<tr><td colspan="7" class="text-dim center-text" style="padding:24px">No users match.</td></tr>';
        return;
      }
      res.users.forEach((u) => {
        const tr = el("tr");
        tr.innerHTML =
          "<td><div class='stack'><b>" + esc(u.full_name) + "</b><small class='text-dim mono'>" +
          esc(String(u.id).slice(0, 8)) + "</small></div></td>" +
          "<td class='text-sm'>" + esc(u.phone || "-") + "<br><small class='text-dim'>" + esc(u.email || "") + "</small></td>" +
          "<td><span class='badge'>" + esc(u.role) + "</span></td>" +
          "<td class='text-sm'>" + esc(u.branch_name || "-") + "</td>" +
          "<td class='text-sm text-dim'>" + (u.last_login_at ? esc(date(u.last_login_at, true)) : "never") + "</td>" +
          "<td><span class='badge " + (u.is_active ? "badge-ok" : "badge-danger") + "'>" +
          (u.is_active ? "active" : "disabled") + "</span></td>" +
          "<td><div class='row-actions'><button class='btn btn-sm " + (u.is_active ? "btn-ghost" : "btn-ok") +
          "' type='button'>" + (u.is_active ? "Deactivate" : "Activate") + "</button></div></td>";
        tr.querySelector("button").addEventListener("click", async () => {
          try {
            await patch("/api/admin/users/" + u.id, { is_active: !u.is_active });
            toast(u.full_name + (u.is_active ? " deactivated" : " activated"), "ok");
            renderUsers();
          } catch (e) { toast(e.message, "err"); }
        });
        body.appendChild(tr);
      });
    } catch (e) { S.clear(body); body.innerHTML = '<tr><td colspan="7" class="text-dim">' + esc(e.message) + "</td></tr>"; }
  }

  /* ---------------------------------------------------------------- stores */
  async function loadStores() {
    try {
      state.stores = await get("/api/admin/stores");
      const host = S.clear($("#storeCards"));
state.stores.forEach((s, i) => {
        const card = el("div", { class: "card card-pad enter-" + Math.min(i + 1, 4) });
        card.innerHTML =
          '<div class="row between"><div class="row gap-12">' +
          '<span class="brand-mark" style="width:44px;height:44px">' +
          S.logo({ id: "s" + i, accent: s.accent, accent2: s.ink || "#14181F", spin: false }) + "</span>" +
          "<div class='stack'><b class='title-md'>" + esc(s.name) + "</b>" +
          "<small class='text-dim mono'>" + esc(s.code) + "</small></div></div>" +
          '<span class="badge ' + (s.is_active ? "badge-ok" : "badge-danger") + '">' +
          (s.is_active ? "live" : "paused") + "</span></div>" +
          '<div class="stack gap-8 mt-16">' + s.branches.map((b) =>
            '<div class="row between card-glass card-pad"><div class="stack"><b class="text-sm">' + esc(b.name) + "</b>" +
            "<small class='text-dim'>" + esc(b.city) + " / " + esc(b.code) + " / " + esc(b.gstin || "no gstin") + "</small></div>" +
            '<span class="badge ' + (b.is_active ? "badge-info" : "badge-danger") + '">' +
            (b.is_active ? "open" : "closed") + "</span></div>").join("") + "</div>";
        host.appendChild(card);
      });
      const sel = $("#bStore");
      sel.innerHTML = state.stores.map((s) => '<option value="' + s.id + '">' + esc(s.name) + "</option>").join("");
      fillStoreSelects();
    } catch (e) { toast(e.message, "err"); }
  }

  function fillStoreSelects() {
    const opts = state.stores.map((s) => '<option value="' + s.id + '">' + esc(s.name) + "</option>").join("");
    ["#bStore", "#npStore", "#lgStore"].forEach((sel) => {
      const node = $(sel);
      if (!node) return;
      const keep = node.value;
      node.innerHTML = opts;
      node.value = keep || "";
      if (sel === "#lgStore" && node.value) {
        const store = state.stores.find((x) => x.id === node.value);
        $("#lgUrl").value = (store && store.logo_url) || "";
      }
    });
    $("#lgStore").addEventListener("change", () => {
      const store = state.stores.find((x) => x.id === $("#lgStore").value);
      $("#lgUrl").value = (store && store.logo_url) || "";
    });
    $("#lgSave").addEventListener("click", async () => {
      const id = $("#lgStore").value;
      const url = $("#lgUrl").value.trim();
      if (!id) return;
      try {
        await patch("/api/admin/stores/" + id, { logo_url: url || null });
        toast(url ? "Logo saved" : "Logo cleared", "ok");
        loadStores();
      } catch (e) { toast(e.message, "err"); }
    });
  }

  function addBranch() {
    const err = $("#bErr");
    err.classList.add("hidden");
    post("/api/admin/branches", {
      store_id: $("#bStore").value,
      name: $("#bName").value.trim(),
      code: $("#bCode").value.trim().toUpperCase(),
      address: $("#bAddr").value.trim(),
      city: $("#bCity").value.trim(),
      pincode: "",
      phone: "",
      gstin: $("#bGst").value.trim(),
      counter_count: 1,
    })
      .then(() => {
        toast("Branch added", "ok");
        $("#bName").value = ""; $("#bCode").value = ""; $("#bAddr").value = "";
        loadStores();
      })
      .catch((e) => { err.textContent = e.message; err.classList.remove("hidden"); });
  }

  /* ------------------------------------------------------------- catalogue */
  async function loadProducts() {
    try {
      state.products = await get("/api/admin/products?limit=500");
      renderProducts();
    } catch (e) { toast(e.message, "err"); }
  }

  function renderProducts() {
    const q = $("#pQ").value.trim().toLowerCase();
    const sup = $("#npStore") ? "" : "";
    void sup;
    const rows = state.products.filter((p) => !q || p.name.toLowerCase().includes(q) || p.barcode.includes(q));
    const table = S.clear($("#pTable"));
    table.innerHTML = "<thead><tr><th>Product</th><th>Store</th><th>Barcode</th><th>Category</th><th>GST</th><th class='num'>MRP</th><th>State</th></tr></thead>";
    const body = el("tbody");
    rows.slice(0, 200).forEach((p) => {
      const tr = el("tr");
      tr.innerHTML =
        "<td><div class='stack'><b>" + esc(p.name) + "</b><small class='text-dim'>" + esc(p.brand) + "</small></div></td>" +
        "<td class='text-sm'>" + esc(p.supermarket_name || "-") + "</td>" +
        "<td class='mono text-sm'>" + esc(p.barcode) + "</td>" +
        "<td class='text-sm'>" + esc(p.category) + "</td>" +
        "<td class='text-sm'>" + p.gst_percent + "%</td>" +
        "<td class='num'>" + rupee(p.mrp_paise) + "</td>" +
        "<td><span class='badge " + (p.is_active ? "badge-ok" : "badge-danger") + "'>" +
        (p.is_active ? "live" : "off") + "</span></td>";
      body.appendChild(tr);
    });
    table.appendChild(body);
  }

  async function addProduct() {
    const err = $("#npErr");
    err.classList.add("hidden");
    try {
      await post("/api/admin/products", {
        supermarket_id: $("#npStore").value,
        barcode: $("#npBarcode").value.trim(),
        name: $("#npName").value.trim(),
        brand: $("#npBrand").value.trim(),
        category: $("#npCat").value.trim(),
        hsn_code: "",
        gst_percent: Number($("#npGst").value || 0),
        unit: "pc",
        mrp_paise: Number($("#npMrp").value || 0),
        image_hue: Number($("#npHue").value || 20),
        is_active: true,
      });
      toast("Product added to the store catalogue", "ok");
      $("#npBarcode").value = ""; $("#npName").value = "";
      loadProducts();
    } catch (e) { err.textContent = e.message; err.classList.remove("hidden"); }
  }

  /* ---------------------------------------------------------------- offers */
  async function loadOffers() {
    try {
      const offers = await get("/api/admin/offers");
      const stores = await get("/api/admin/stores");
      const branches = stores.flatMap((s) => s.branches.map((b) => ({ id: b.id, name: s.name + " / " + b.name })));
      const sel = $("#ofBranch");
      const keep = sel.value;
      sel.innerHTML = '<option value="">All branches</option>' +
        branches.map((b) => '<option value="' + b.id + '">' + esc(b.name) + "</option>").join("");
      sel.value = keep;

      const table = S.clear($("#oTable"));
      table.innerHTML = "<thead><tr><th>Offer</th><th>Type</th><th class='num'>Value</th><th>Scope</th><th>State</th><th></th></tr></thead>";
      const body = el("tbody");
      offers.forEach((o) => {
        const value = o.offer_type === "percent" ? o.discount_percent + "%"
          : o.offer_type === "flat" ? rupee(o.discount_paise)
            : o.offer_type === "buy_x_get_y" ? "buy " + o.buy_qty + " get " + o.get_qty
              : rupee(o.combo_price_paise);
        const tr = el("tr");
        tr.innerHTML =
          "<td><div class='stack'><b>" + esc(o.name) + "</b><small class='text-dim'>" + esc(o.description || "") +
          "</small></div></td>" +
          "<td><span class='badge'>" + esc(o.offer_type) + "</span></td>" +
          "<td class='num'>" + esc(value) + "</td>" +
          "<td class='text-sm'>" + (o.branch_id ? "one branch" : "all branches") + " / " + o.product_ids.length + " item(s)</td>" +
          "<td><span class='badge " + (o.is_active ? "badge-ok" : "badge-danger") + "'>" + (o.is_active ? "live" : "off") + "</span></td>" +
          "<td><div class='row-actions'><button class='btn btn-sm btn-ghost' type='button'>" +
          (o.is_active ? "Pause" : "Activate") + "</button></div></td>";
        tr.querySelector("button").addEventListener("click", async () => {
          try {
            await patch("/api/admin/offers/" + o.id, Object.assign({}, stripOffer(o), { is_active: !o.is_active }));
            toast("Offer updated", "ok");
            loadOffers();
          } catch (e) { toast(e.message, "err"); }
        });
        body.appendChild(tr);
      });
      table.appendChild(body);
    } catch (e) { toast(e.message, "err"); }
  }

  function stripOffer(o) {
    return {
      name: o.name, description: o.description, offer_type: o.offer_type,
      product_ids: o.product_ids, branch_id: o.branch_id, discount_percent: o.discount_percent,
      discount_paise: o.discount_paise, buy_qty: o.buy_qty, get_qty: o.get_qty,
      combo_price_paise: o.combo_price_paise, priority: o.priority, is_stackable: o.is_stackable,
      max_discount_paise: o.max_discount_paise, is_active: o.is_active,
    };
  }

  async function addOffer() {
    const err = $("#ofErr");
    err.classList.add("hidden");
    const codes = $("#ofProducts").value.split(",").map((c) => c.trim()).filter(Boolean);
    const byBarcode = {};
    state.products.forEach((p) => { byBarcode[p.barcode] = p; });
    const ids = codes.map((c) => byBarcode[c] && byBarcode[c].id ? byBarcode[c].id : null).filter(Boolean);
    const known = state.products;
    const idsFromServer = ids.length ? ids : [];
    void known;

    if (!idsFromServer.length) {
      err.textContent = "Enter at least one valid product barcode from the catalogue.";
      err.classList.remove("hidden");
      return;
    }
    try {
      await post("/api/admin/offers", {
        name: $("#ofName").value.trim(),
        description: "",
        offer_type: $("#ofType").value,
        product_ids: idsFromServer,
        branch_id: $("#ofBranch").value || null,
        discount_percent: Number($("#ofPct").value || 0),
        discount_paise: Number($("#ofFlat").value || 0),
        buy_qty: Number($("#ofBuy").value || 0),
        get_qty: Number($("#ofGet").value || 0),
        combo_price_paise: Number($("#ofCombo").value || 0),
        priority: 50,
        is_stackable: $("#ofStack").classList.contains("on"),
        max_discount_paise: null,
        is_active: true,
      });
      toast("Offer created and live", "ok");
      $("#ofName").value = ""; $("#ofProducts").value = "";
      loadOffers();
    } catch (e) { err.textContent = e.message; err.classList.remove("hidden"); }
  }

  /* --------------------------------------------------------------- reports */
  async function loadReports() {
    const host = S.clear($("#repCards"));
    host.appendChild(el("div", { class: "skeleton", style: "height:200px" }));
    try {
      const reports = await get("/api/admin/reports/sales?days=30");
      S.clear(host);
      reports.forEach((r, i) => {
        const card = el("div", { class: "card card-pad enter-" + Math.min(i + 1, 4) });
        card.innerHTML =
          "<h3 class='title-md'>" + esc(r.branch_name) + "</h3>" +
          "<p class='text-dim text-xs'>" + esc(r.from_date) + " to " + esc(r.to_date) + "</p>" +
          '<div class="grid grid-2 mt-16" style="gap:10px">' +
          tile("Orders", r.orders_count) + tile("Units", r.items_count) +
          tile("Gross", rupee(r.gross_paise)) + tile("Discounts", rupee(r.discount_paise)) +
          tile("GST", rupee(r.gst_paise)) + tile("Net", rupee(r.net_paise)) +
          "</div><div class='divider'></div>" +
          (r.top_sellers.length ? r.top_sellers.map((t, k) =>
            '<div class="row between text-sm" style="padding:4px 0"><span>' + esc(t.name) +
            "</span><span class='mono'>" + t.units_sold + " units / " + rupee(t.revenue_paise) + "</span></div>").join("")
            : "<p class='text-dim text-sm'>No sales in this window.</p>");
        host.appendChild(card);
      });
    } catch (e) { S.clear(host); host.appendChild(el("p", { class: "text-dim", text: e.message })); }
  }

  function tile(k, v) {
    return '<div class="card-glass card-pad"><div class="label">' + esc(k) + "</div>" +
      '<div class="mono tnum" style="font-size:16px;margin-top:4px">' + esc(v) + "</div></div>";
  }

  async function loadFeedback() {
    const host = S.clear($("#fbAdminList"));
    host.appendChild(el("div", { class: "skeleton", style: "height:80px" }));
    try {
      const status = $("#fbFilter").value;
      const rows = await get("/api/admin/feedback" + (status ? "?status=" + status : ""));
      S.clear(host);
      if (!rows.length) {
        host.appendChild(el("div", { class: "center-text text-dim", text: "No feedback yet." }));
        return;
      }
      rows.forEach((r) => {
        const badge = r.status === "new" ? "badge-warn" : r.status === "closed" ? "badge-danger" : "badge-ok";
        const stars = r.rating
          ? '<div class="rating-row mt-8">' + Array.from({ length: r.rating }, () => icon("star")).join("") + "</div>"
          : "";
        const row = el("div", { class: "card-glass card-pad" });
        row.innerHTML =
          '<div class="row between gap-10"><div class="row gap-8"><span class="badge badge-brand">' +
          esc(r.category) + '</span><span class="badge ' + badge + '">' + esc(r.status) +
          '</span></div><small class="text-dim">' + esc(date(r.created_at, true)) + "</small></div>" +
          '<p class="text-sm" style="margin-top:8px">' + esc(r.message) + "</p>" +
          (r.context ? '<small class="text-dim">' + esc(r.context) + "</small>" : "") +
          stars;
        const act = el("div", { class: "row gap-8 mt-8" });
        if (r.status === "new") {
          const seen = el("button", { class: "btn btn-ghost btn-sm", type: "button", text: "Mark seen" });
          seen.addEventListener("click", () => setFeedbackStatus(r.id, "seen", loadFeedback));
          act.appendChild(seen);
        }
        if (r.status !== "closed") {
          const close = el("button", { class: "btn btn-ok btn-sm", type: "button", text: "Close" });
          close.addEventListener("click", () => setFeedbackStatus(r.id, "closed", loadFeedback));
          act.appendChild(close);
        }
        row.appendChild(act);
        host.appendChild(row);
      });
    } catch (e) {
      S.clear(host);
      host.appendChild(el("div", { class: "text-dim", text: e.message }));
    }
  }

  async function setFeedbackStatus(id, status, after) {
    try {
      await patch("/api/admin/feedback/" + id, { status: status });
      toast("Feedback updated", "ok");
      if (after) after();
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