/* QuickCart exit gate: standalone verification desk with scan history */
(function () {
  "use strict";

  const { $, $$, el, get, post, rupee, date, toast, icon, session } = S;
  const state = { camOn: false, scanner: null };

  async function boot() {
    S.ripple(document);
    ["#dashMark"].forEach((sel, i) => {
      const node = $(sel);
      if (node) node.innerHTML = S.logo({ id: "ex" + i, accent: "#FF8A4C", accent2: "#FF4D0F", spin: false });
    });
    icons();
    $("#gGo").addEventListener("click", login);
    $("#gPw").addEventListener("keydown", (e) => { if (e.key === "Enter") login(); });
    $$(".gate-user").forEach((g) => g.addEventListener("click", () => { $("#gId").value = g.dataset.fill; $("#gPw").focus(); }));
    S.wirePasswordToggles();
    $("#btnOut").addEventListener("click", logout);
    $("#btnQrCam").addEventListener("click", toggleCam);
    $("#qrGo").addEventListener("click", () => verify($("#qrManual").value.trim()));
    $("#qrManual").addEventListener("keydown", (e) => { if (e.key === "Enter") verify($("#qrManual").value.trim()); });
    $("#btnHist").addEventListener("click", () => loadHistory());

    setInterval(() => {
      if (!session.access || $("#app").hidden || document.visibilityState !== "visible") return;
      loadHistory(true);
    }, 15000);

    if (session.access) {
      try {
        const me = await get("/api/auth/me");
        if (me && (me.role === "gate" || me.role === "store")) enter(me);
        else session.clear();
      } catch (e) { session.clear(); }
    }
  }

  function icons() {
    $("#gGo").innerHTML = icon("shield") + "<span>Sign in</span>";
    $("#btnOut").innerHTML = icon("logout") + "<span>Sign out</span>";
    $("#btnQrCam").innerHTML = icon("camera") + "<span>Start camera</span>";
    $("#qrGo").innerHTML = icon("checkCircle") + "<span>Verify pass</span>";
    $("#btnHist").innerHTML = icon("refresh") + "<span>Refresh</span>";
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
      if (tokens.user.role !== "gate" && tokens.user.role !== "store") {
        session.clear();
        err.textContent = tokens.user.role === "cashier"
          ? "That is a cashier account. Open the Cash counter."
          : "This desk is for exit-gate staff.";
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
    $("#acctName").textContent = user.full_name || user.phone || "Gate";
    $("#acctAv").textContent = ((user.full_name || user.phone || "?").trim()[0] || "?").toUpperCase();
    loadHistory();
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

  function onQr(text) {
    const code = String(text || "").trim();
    if (!code) return;
    S.haptics(20);
    $("#qrManual").value = code;
    verify(code);
  }

  /* --------------------------------------------------------------- verify */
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
        '<div class="verdict ok" style="width:100%"><div class="v-ic">' + icon("check") + "</div>" +
        "<h3>Exit approved</h3><p class='text-sm'>" + esc(res.message) + "</p>" +
        "<div class='grid' style='gap:8px;margin-top:16px;text-align:left'>" +
        kv("Order", res.order_no) + kv("Bill", res.bill_no) + kv("Customer", res.customer_name) +
        kv("Paid via", res.paid_via) + kv("Items", res.item_count) + kv("Total", rupee(res.total_paise)) +
        "</div><div class='divider'></div><div style='text-align:left'>" + items + "</div></div>";
      S.haptics(40);
      toast("Exit approved", "ok");
      $("#qrManual").value = "";
      loadHistory();
    } catch (e) {
      host.innerHTML =
        '<div class="verdict bad" style="width:100%"><div class="v-ic">' + icon("x") + "</div>" +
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

  /* --------------------------------------------------------------- history */
  async function loadHistory(silent) {
    const table = $("#histTable");
    if (!silent) {
      S.clear(table).innerHTML = "<thead><tr><th>Order</th><th>Bill</th><th>Customer</th><th class='num'>Items</th><th class='num'>Total</th><th>When</th></tr></thead>";
      const body = el("tbody");
      body.innerHTML = '<tr><td colspan="6"><div class="skeleton" style="height:44px"></div></td></tr>';
      table.appendChild(body);
    }
    try {
      const rows = await get("/api/staff/exit/history?limit=30");
      S.clear(table).innerHTML = "<thead><tr><th>Order</th><th>Bill</th><th>Customer</th><th class='num'>Items</th><th class='num'>Total</th><th>When</th></tr></thead>";
      const body = el("tbody");
      if (!rows.length) {
        body.innerHTML = '<tr><td colspan="6" class="text-dim center-text" style="padding:24px">No exits approved yet.</td></tr>';
      }
      rows.forEach((r) => {
        const tr = el("tr");
        tr.innerHTML =
          "<td class='mono'>" + esc(r.order_no) + "</td>" +
          "<td class='mono text-sm'>" + esc(r.bill_no || "-") + "</td>" +
          "<td class='text-sm'>" + esc(r.customer_name || "-") + "</td>" +
          "<td class='num'>" + r.item_count + "</td>" +
          "<td class='num'><b>" + rupee(r.total_paise) + "</b></td>" +
          "<td class='text-sm text-dim'>" + (r.used_at ? esc(date(r.used_at, true)) : "-") + "</td>";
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
