/* QuickCart cash counter: standalone desk — scan/type the bill, show the
   purchase, confirm the cash once the customer has paid. */
(function () {
  "use strict";

  const { $, $$, el, get, post, rupee, date, toast, icon, session } = S;
  const state = { camOn: false, scanner: null, current: null };

  async function boot() {
    S.ripple(document);
    ["#dashMark"].forEach((sel, i) => {
      const node = $(sel);
      if (node) node.innerHTML = S.logo({ id: "cs" + i, accent: "#FF8A4C", accent2: "#FF4D0F", spin: false });
    });
    icons();
    $("#gGo").addEventListener("click", login);
    $("#gPw").addEventListener("keydown", (e) => { if (e.key === "Enter") login(); });
    $$(".gate-user").forEach((g) => g.addEventListener("click", () => { $("#gId").value = g.dataset.fill; $("#gPw").focus(); }));
    S.wirePasswordToggles();
    $("#btnOut").addEventListener("click", logout);
    $("#btnQrCam").addEventListener("click", toggleCam);
    $("#btnLookup").addEventListener("click", () => lookup($("#billNo").value.trim()));
    $("#billNo").addEventListener("keydown", (e) => { if (e.key === "Enter") lookup($("#billNo").value.trim()); });
    $("#btnQueue").addEventListener("click", () => loadQueue());

    setInterval(() => {
      if (!session.access || $("#app").hidden || document.visibilityState !== "visible") return;
      loadQueue(true);
    }, 15000);

    if (session.access) {
      try {
        const me = await get("/api/auth/me");
        if (me && (me.role === "cashier" || me.role === "store")) enter(me);
        else session.clear();
      } catch (e) { session.clear(); }
    }
  }

  function icons() {
    $("#gGo").innerHTML = icon("shield") + "<span>Sign in</span>";
    $("#btnOut").innerHTML = icon("logout") + "<span>Sign out</span>";
    $("#btnQrCam").innerHTML = icon("camera") + "<span>Start camera</span>";
    $("#btnLookup").innerHTML = icon("search") + "<span>Show purchase</span>";
    $("#btnQueue").innerHTML = icon("refresh") + "<span>Refresh</span>";
  }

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
      if (tokens.user.role !== "cashier" && tokens.user.role !== "store") {
        session.clear();
        err.textContent = tokens.user.role === "gate"
          ? "That is an exit-gate account. Open the Exit gate."
          : "This desk is for cash-counter staff.";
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
    $("#whoBranch").textContent = (user.branch_name || "No branch") + (user.store_name ? " / " + user.store_name : "");
    $("#acctName").textContent = user.full_name || user.phone || "Cashier";
    $("#acctAv").textContent = ((user.full_name || user.phone || "?").trim()[0] || "?").toUpperCase();
    loadQueue();
  }

  async function logout() {
    try { await post("/api/auth/logout", { refresh_token: session.refresh }); } catch (e) {}
    session.clear();
    location.reload();
  }

  /* --------------------------------------------------------------- camera */
  async function startCam() {
    if (state.camOn || !("Html5Qrcode" in window)) return;
    try {
      state.scanner = new Html5Qrcode("qrMount", { verbose: false });
      await state.scanner.start({ facingMode: "environment" },
        { fps: 10, qrbox: { width: 240, height: 240 } }, onQr, () => {});
      state.camOn = true;
      $("#btnQrCam").innerHTML = icon("camera") + "<span>Stop camera</span>";
    } catch (e) {
      toast("Camera unavailable. Type the bill number instead.", "info", 4200);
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
    $("#billNo").value = code;
    lookup(code);
  }

  /* --------------------------------------------------------------- lookup */
  function billParam(value) {
    const v = String(value || "").trim();
    if (!v) return {};
    // order numbers end in O + digits; everything else is a bill number
    if (/O\d+$/i.test(v)) return { order_no: v.toUpperCase() };
    return { bill_no: v.toUpperCase() };
  }

  async function lookup(value) {
    const err = $("#lkErr");
    err.classList.add("hidden");
    const params = billParam(value);
    if (!params.order_no && !params.bill_no) {
      err.textContent = "Scan the bill barcode or type its number first.";
      err.classList.remove("hidden");
      return;
    }
    const qs = Object.entries(params).map(([k, v]) => k + "=" + encodeURIComponent(v)).join("&");
    try {
      const res = await get("/api/staff/cash/lookup?" + qs);
      state.current = res;
      renderDetail(res);
      S.haptics(20);
    } catch (e) {
      state.current = null;
      err.textContent = e.message;
      err.classList.remove("hidden");
    }
  }

  function renderDetail(o) {
    const host = $("#detailHost");
    const items = (o.items || []).map((i) =>
      '<div class="row between text-sm" style="padding:4px 0"><span>' + esc(i.name) +
      ' <span class="text-dim">x' + i.qty + '</span></span><span class="mono">' +
      rupee(i.total_paise) + "</span></div>").join("")
      || "<p class='text-dim text-sm'>No items on this bill.</p>";
    const awaiting = o.status === "cash_pending";
    host.innerHTML =
      '<div class="stack gap-10">' +
      '<div class="row between"><span class="badge ' + (awaiting ? "badge-warn" : "badge-ok") + '">' +
      esc(String(o.status).replace("_", " ")) + '</span>' +
      (o.bill_no ? '<span class="mono text-sm">' + esc(o.bill_no) + "</span>" : "") + "</div>" +
      "<div class='grid' style='gap:8px'>" +
      kv("Customer", o.customer_name) + kv("Order", o.order_no) +
      kv("Items", o.item_count + " (" + o.total_qty + " pcs)") +
      kv("MRP", rupee(o.subtotal_paise)) +
      (o.discount_total_paise ? kv("Discount", "- " + rupee(o.discount_total_paise)) : "") +
      kv("GST", rupee(o.gst_total_paise)) +
      "<div class='row between'><span class='text-dim'>Collect</span><b class='mono title-md'>" +
      rupee(o.total_paise) + "</b></div>" +
      "</div><div class='divider'></div><div>" + items + "</div>" +
      (awaiting
        ? '<p class="hint center-text">Customer pays the cash — then tap PAID. ' +
          "Stock is deducted and the exit pass is issued instantly.</p>" +
          '<button class="btn btn-primary btn-block btn-lg" id="btnConfirmCash" type="button">' +
          icon("cash") + "<span>&#8377; PAID — confirm cash received</span></button>"
        : '<p class="hint center-text">' + (o.status === "paid" || o.status === "completed"
            ? "&#8377; PAID — the exit pass is on the customer's screen."
            : "This order is not waiting for cash.") + "</p>") +
      "</div>";
    const btn = $("#btnConfirmCash");
    if (btn) btn.addEventListener("click", confirmCash);
  }

  async function confirmCash() {
    const o = state.current;
    if (!o) return;
    const btn = $("#btnConfirmCash");
    btn.innerHTML = '<span class="spinner"></span><span>Confirming</span>';
    btn.setAttribute("disabled", "");
    try {
      const res = await post("/api/staff/cash/confirm", { bill_no: o.bill_no || null, order_no: o.order_no });
      toast("Cash confirmed — exit pass issued to " + o.customer_name, "ok", 4200);
      S.haptics(40);
      state.current = null;
      $("#billNo").value = "";
      $("#detailHost").innerHTML =
        '<div class="stack gap-10" style="justify-items:center">' +
        '<div class="verdict ok" style="width:100%"><div class="v-ic">' + icon("check") + "</div>" +
        "<h3>&#8377; PAID</h3><p class='text-sm'>" + esc(res.message) + "</p>" +
        "<div class='grid' style='gap:8px;margin-top:12px;text-align:left'>" +
        kv("Order", res.order_no) + kv("Bill", res.bill_no) + kv("Status", res.status) +
        "</div></div></div>";
      loadQueue();
    } catch (e) {
      toast(e.message, "err", 4600);
      btn.removeAttribute("disabled");
    }
  }

  function kv(k, v) {
    return '<div class="row between text-sm"><span class="text-dim">' + esc(k) + "</span><b>" +
      esc(v == null ? "-" : v) + "</b></div>";
  }

  /* --------------------------------------------------------------- queue */
  async function loadQueue(silent) {
    const table = $("#queueTable");
    if (!silent) {
      S.clear(table).innerHTML = "<thead><tr><th>Order</th><th>Bill</th><th>When</th><th class='num'>Items</th><th class='num'>Amount</th><th></th></tr></thead>";
    }
    try {
      const rows = await get("/api/staff/pending-cash");
      S.clear(table).innerHTML = "<thead><tr><th>Order</th><th>Bill</th><th>When</th><th class='num'>Items</th><th class='num'>Amount</th><th></th></tr></thead>";
      const body = el("tbody");
      if (!rows.length) {
        body.innerHTML = '<tr><td colspan="6" class="text-dim center-text" style="padding:26px">No orders waiting for cash.</td></tr>';
      }
      rows.forEach((o) => {
        const tr = el("tr");
        tr.innerHTML =
          "<td class='mono'>" + esc(o.order_no) + "</td>" +
          "<td class='mono text-sm'>" + esc((o.bill && o.bill.bill_no) || "-") + "</td>" +
          "<td class='text-sm text-dim'>" + esc(date(o.placed_at, true)) + "</td>" +
          "<td class='num'>" + o.item_count + "</td>" +
          "<td class='num'><b>" + rupee(o.total_paise) + "</b></td>" +
          '<td><div class="row-actions">' +
          '<button class="btn btn-ghost btn-sm" type="button" data-show>Show</button>' +
          '<button class="btn btn-primary btn-sm" type="button" data-paid>&#8377; PAID</button>' +
          "</div></td>";
        tr.querySelector("[data-show]").addEventListener("click", () => {
          $("#billNo").value = (o.bill && o.bill.bill_no) || o.order_no;
          lookup($("#billNo").value);
        });
        tr.querySelector("[data-paid]").addEventListener("click", async (e) => {
          const btn = e.currentTarget;
          btn.setAttribute("disabled", "");
          btn.innerHTML = '<span class="spinner"></span><span>...</span>';
          try {
            const res = await post("/api/staff/cash/confirm", { order_no: o.order_no });
            toast(o.order_no + " marked PAID — exit pass issued. Bill " + (res.bill_no || ""), "ok", 4200);
            S.haptics(40);
            if (state.current && state.current.order_no === o.order_no) {
              state.current = null;
              $("#billNo").value = "";
              $("#detailHost").innerHTML =
                '<div class="stack gap-10" style="justify-items:center">' +
                '<div class="verdict ok" style="width:100%"><div class="v-ic">' + icon("check") + "</div>" +
                "<h3>&#8377; PAID</h3><p class='text-sm'>" + esc(res.message) + "</p>" +
                "<div class='grid' style='gap:8px;margin-top:12px;text-align:left'>" +
                kv("Order", res.order_no) + kv("Bill", res.bill_no) + kv("Status", res.status) +
                "</div></div></div>";
            }
            loadQueue();
          } catch (err) {
            toast(err.message, "err", 4600);
            btn.removeAttribute("disabled");
          }
        });
        body.appendChild(tr);
      });
      table.appendChild(body);
    } catch (e) { if (!silent) toast(e.message, "err"); }
  }

  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
