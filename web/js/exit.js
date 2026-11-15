/* QuickCart exit gate: standalone verification desk with scan history */
(function () {
  "use strict";

  const { $, $$, el, get, post, rupee, date, toast, icon, session } = S;
  const state = { camOn: false, scanner: null, lastCode: "", lastScanAt: 0, busy: false };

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
    $("#btnNext").addEventListener("click", resetDesk);

    setInterval(() => {
      if (!session.access || $("#app").hidden || document.visibilityState !== "visible") return;
      loadHistory(true);
    }, 15000);

    if (session.access) {
      try {
        const me = await get("/api/auth/me");
        if (me && me.role === "gate") enter(me);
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
    $("#btnNext").innerHTML = icon("scan") + "<span>Scan next customer</span>";
  }

  /* Clear the desk for the next shopper: the camera stops after a scan, so
     the same pass is never reported twice and the verdict is never lost. */
  function resetDesk() {
    stopCam();
    state.lastCode = "";
    state.lastScanAt = 0;
    $("#qrManual").value = "";
    $("#verdictHost").innerHTML =
      '<div class="stack gap-10" style="justify-items:center">' +
      '<div class="empty-orb" style="width:88px;height:88px"></div>' +
      '<p class="title-md">Ready to verify</p>' +
      '<p class="text-dim text-sm">Scan the customer\'s exit pass. Each pass works exactly once.</p>' +
      "</div>";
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
      if (tokens.user.role !== "gate") {
        session.clear();
        err.textContent = tokens.user.role === "cashier"
          ? "That is a cashier account. Open the Cash counter."
          : tokens.user.role === "store"
            ? "This desk is for exit-gate staff."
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

  /* The scanner keeps reporting whatever it can see. Once a pass has been
     handled the camera must stop, or the same single-use pass is reported
     again and the desk sees a bogus "already used" refusal. */
  function pauseCam() {
    if (!state.camOn) return;
    stopCam();
    $("#btnQrCam").innerHTML = icon("camera") + "<span>Start camera</span>";
  }

  function onQr(text) {
    const code = String(text || "").trim();
    if (!code) return;
    /* The scanner reports the same QR on every frame it stays in view. The
       pass is single-use, so a second report would answer "already used" and
       wipe the basket that was just approved. One scan per code. */
    const now = Date.now();
    if (code === state.lastCode && now - state.lastScanAt < 4000) return;
    if (state.busy) return;
    state.lastCode = code;
    state.lastScanAt = now;
    S.haptics(20);
    $("#qrManual").value = code;
    verify(code);
  }

  /* --------------------------------------------------------------- verify */
  async function verify(code) {
    if (!code) { toast("Scan or paste a pass first", "info"); return; }
    const host = $("#verdictHost");
    state.busy = true;
    host.innerHTML = '<div class="stack gap-10" style="justify-items:center"><div class="spinner spinner-lg"></div><p class="text-dim text-sm">Checking the pass</p></div>';
    try {
      const res = await post("/api/staff/exit/verify", { code: code });
      host.innerHTML = verdictHtml(res, true);
      S.haptics(40);
      toast("Exit approved", "ok");
      $("#qrManual").value = "";
      pauseCam();
      loadHistory();
    } catch (e) {
      /* A refusal is still a real basket: the server attaches the purchase to
         the error so the desk can see what the customer is carrying. */
      const details = (e.payload && e.payload.details) || null;
      host.innerHTML = verdictHtml(details, false, e);
      S.haptics([30, 60, 30]);
      toast(e.message, "err", 5000);
      pauseCam();
    } finally {
      state.busy = false;
    }
  }

  function verdictHtml(data, approved, err) {
    if (!data) {
      return '<div class="verdict bad" style="width:100%"><div class="v-ic">' + icon("x") + "</div>" +
        "<h3>Do not allow exit</h3><p class='text-sm'>" + esc(err ? err.message : "Invalid exit pass.") + "</p>" +
        "<small class='text-dim'>Code: " + esc(String((err && err.code) || "")) + "</small></div>";
    }
    const items = (data.items || []).map((i) =>
      '<div class="row between text-sm" style="padding:4px 0"><span>' + esc(i.name) +
      ' <span class="text-dim">x' + i.qty + '</span></span><span class="mono">' +
      rupee(i.total_paise) + "</span></div>").join("")
      || "<p class='text-dim text-sm'>No items on this bill.</p>";

    const head = approved
      ? '<div class="v-ic">' + icon("check") + "</div><h3>Exit approved</h3>" +
        "<p class='text-sm'>Payment confirmed. Let the customer out.</p>"
      : '<div class="v-ic">' + icon("x") + "</div><h3>Do not allow exit</h3>" +
        "<p class='text-sm'>" + esc(err ? err.message : "This pass cannot be used.") + "</p>";

    return '<div class="verdict ' + (approved ? "ok" : "bad") + '" style="width:100%">' + head +
      "<div class='grid' style='gap:8px;margin-top:16px;text-align:left'>" +
      kv("Order", data.order_no) + kv("Bill", data.bill_no) + kv("Customer", data.customer_name) +
      kv("Paid via", data.paid_via) + kv("Items", data.item_count) + kv("Total", rupee(data.total_paise)) +
      "</div><div class='divider'></div><div style='text-align:left'>" + items + "</div></div>";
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
