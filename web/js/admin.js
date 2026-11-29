/* QuickCart admin console: network overview + supermarket onboarding */
(function () {
  "use strict";

  const { $, $$, el, get, post, patch, rupee, date, toast, icon, session } = S;

  const state = { panel: "overview", stores: [], logoUrl: "", branchSeq: 0 };

  const PANEL_SUB = {
    overview: "Network health and revenue",
    users: "Everyone with an account",
    stores: "Market network, branches and store logins",
    creator: "Onboard a supermarket step by step",
    reports: "Money in and out, per branch",
    feedback: "What customers are telling you",
  };

  const NAV = [
    ["overview", "chart", "Overview"],
    ["users", "users", "Users"],
    ["stores", "store", "Market network"],
    ["creator", "plus", "New supermarket"],
    ["reports", "bolt", "Reports"],
    ["feedback", "send", "Feedback"],
  ];

  /* ----------------------------------------------------------------- boot */
  async function boot() {
    S.ripple(document);
    ["#dashMark", "#sideMark"].forEach((sel, i) => {
      const node = $(sel);
      if (node) node.innerHTML = S.logo({ id: "ad" + i, accent: "#FF8A4C", accent2: "#FF4D0F", spin: false });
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
    $("#uQ").addEventListener("input", debounce(() => renderUsers(), 250));
    $("#uRole").addEventListener("change", renderUsers);
    $("#bGo").addEventListener("click", addBranch);
    $("#stGo").addEventListener("click", addStaffLogin);

    $("#btnSweep").addEventListener("click", async () => {
      const r = await post("/api/admin/verify/sweep", {});
      toast("Checked " + r.checked + " payment(s), confirmed " + r.confirmed, "ok");
      go("overview");
    });
    $("#btnCleanup").addEventListener("click", async () => {
      const r = await post("/api/admin/cleanup/carts", {});
      toast(r.abandoned + " abandoned cart(s) closed", "ok");
    });
    $("#fbFilter").addEventListener("change", () => loadFeedback());
    $("#fbReload").addEventListener("click", () => loadFeedback());

    buildCreatorPanel();

    /* live data: re-pull the active panel every 20s while the console is open */
    setInterval(() => {
      if (!S.session.access || $("#app").hidden || document.visibilityState !== "visible") return;
      try {
        if (state.panel === "overview") loadOverview(true);
        else if (state.panel === "users") renderUsers(true);
        else if (state.panel === "feedback") loadFeedback(true);
        else if (state.panel === "stores") loadStores(true);
      } catch (e) { /* a hot detail screen must not nag */ }
    }, 20000);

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
    $("#stGo").innerHTML = icon("user") + "<span>Create login</span>";
    $("#brAdd").innerHTML = icon("plus") + "<span>Add another branch</span>";
    $("#crGo").innerHTML = icon("building") + "<span>Create supermarket</span>";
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
        err.textContent = tokens.user.role === "store"
          ? "That is a store account. Open the Store console."
          : "That account is not an administrator.";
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
    $("#pSub").textContent = PANEL_SUB[key] || "";
    renderPanel(key);
    window.scrollTo({ top: 0 });
  }

  function renderPanel(key) {
    if (key === "overview") loadOverview();
    if (key === "users") renderUsers();
    if (key === "stores") loadStores();
    if (key === "creator") renderCreatorPreview();
    if (key === "reports") loadReports();
    if (key === "feedback") loadFeedback();
  }

  /* -------------------------------------------------------------- overview */
  async function loadOverview(silent) {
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
      S.clear($("#branchBars")).innerHTML = reports.length ? reports.map((r, i) =>
        '<div class="bar-row"><div class="row between text-sm"><span><b>' + esc(r.branch_name) + "</b></span>" +
        '<span class="mono">' + rupee(r.net_paise) + " / " + r.orders_count + " orders</span></div>" +
        "<div class='bar-track'><div class='bar-fill' style='width:" +
        Math.round((r.net_paise / max) * 100) + "%;animation-delay:" + i * 70 + "ms'></div></div></div>").join("")
        : "<p class='text-dim text-sm center-text' style='padding:14px'>No branches yet — create a supermarket from the New supermarket panel. Revenue shows here once they start selling.</p>";
      updateFeedbackNotch();
    } catch (e) { if (!silent) toast(e.message, "err"); }
  }

  /* ----------------------------------------------------------------- users */
  async function renderUsers(silent) {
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
        body.innerHTML = '<tr><td colspan="7" class="text-dim center-text" style="padding:24px">No users yet. Customers appear here when they sign up in the app.</td></tr>';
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
    } catch (e) {
      if (silent) return;
      S.clear(body);
      body.innerHTML = '<tr><td colspan="7" class="text-dim">' + esc(e.message) + "</td></tr>";
    }
  }

  /* ---------------------------------------------------------------- stores */
  async function loadStores(silent) {
    try {
      state.stores = await get("/api/admin/stores");
      const host = S.clear($("#storeCards"));
      if (!state.stores.length) {
        host.innerHTML = "<div class='card card-pad'><p class='text-dim center-text'>No supermarkets yet. Use the <b>New supermarket</b> panel to onboard the first one.</p></div>";
      }
      state.stores.forEach((s, i) => {
        const card = el("div", { class: "card card-pad enter-" + Math.min(i + 1, 4) });
        card.innerHTML =
          '<div class="row between"><div class="row gap-12">' +
          S.emblem(s) +
          "<div class='stack'><b class='title-md'>" + esc(s.name) + "</b>" +
          "<small class='text-dim mono'>" + esc(s.code) + "</small></div></div>" +
          '<span class="badge ' + (s.is_active ? "badge-ok" : "badge-danger") + '">' +
          (s.is_active ? "live" : "paused") + "</span></div>" +
          '<div class="stack gap-8 mt-16">' + s.branches.map((b) =>
            '<div class="row between card-glass card-pad"><div class="stack"><b class="text-sm">' + esc(b.name) + "</b>" +
            "<small class='text-dim'>" + esc(b.city) + " / " + esc(b.code) + " / " + esc(b.gstin || "no gstin") + "</small></div>" +
            '<button class="btn btn-sm ' + (b.is_active ? "btn-ghost" : "btn-ok") + '" type="button" data-branch="' +
            esc(b.id) + '" data-live="' + (b.is_active ? "1" : "0") + '">' + (b.is_active ? "Close branch" : "Open branch") +
            "</button></div>").join("") + "</div>";
        host.appendChild(card);
      });
      $$("#storeCards [data-branch]").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const live = btn.dataset.live === "1";
          try {
            await patch("/api/admin/branches/" + btn.dataset.branch, { is_active: !live });
            toast(live ? "Branch closed" : "Branch open", "ok");
            loadStores();
          } catch (e) { toast(e.message, "err"); }
        });
      });
      fillStoreSelects();
    } catch (e) { if (!silent) toast(e.message, "err"); }
  }

  function allBranchOptions() {
    return state.stores.flatMap((s) =>
      s.branches.map((b) => ({ id: b.id, label: s.name + " / " + b.name, active: b.is_active })))
      .map((b) => '<option value="' + esc(b.id) + '">' + esc(b.label) + (b.active ? "" : " (closed)") + "</option>")
      .join("");
  }

  function fillStoreSelects() {
    const opts = state.stores.map((s) => '<option value="' + s.id + '">' + esc(s.name) + "</option>").join("");
    ["#bStore"].forEach((sel) => {
      const node = $(sel);
      if (!node) return;
      const keep = node.value;
      node.innerHTML = opts;
      node.value = keep || (opts ? node.options[0].value : "");
    });
    const stSel = $("#stBranch");
    if (stSel) {
      const keep = stSel.value;
      stSel.innerHTML = allBranchOptions();
      stSel.value = keep || (stSel.options.length ? stSel.options[0].value : "");
    }
  }

  function addBranch() {
    const err = $("#bErr");
    err.classList.add("hidden");
    const name = $("#bName").value.trim();
    const code = $("#bCode").value.trim().toUpperCase();
    const city = $("#bCity").value.trim();
    if (name.length < 2) return showBranchError("Branch name needs at least 2 characters.");
    if (!/^[A-Z0-9_\-]{2,24}$/.test(code)) return showBranchError("Code needs 2-24 letters, digits or dashes.");
    if (city.length < 2) return showBranchError("The branch needs a city.");
    post("/api/admin/branches", {
      store_id: $("#bStore").value || null,
      name: name,
      code: code,
      address: $("#bAddr").value.trim(),
      city: city,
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
      .catch((e) => showBranchError(e.message));

    function showBranchError(msg) {
      err.textContent = msg;
      err.classList.remove("hidden");
    }
  }

  /* ---------------------------------------------------- store login tool */
  /* Indian mobiles start with 6-9 and carry exactly 10 digits; passwords need
     letters AND numbers because the backend rejects the rest with a 422. */
  const PHONE_RE = /^[6-9]\d{9}$/;
  function passwordHint(p) {
    if (String(p).length < 8) return "needs at least 8 characters";
    if (!/[A-Za-z]/.test(p) || !/\d/.test(p)) return "needs both letters and numbers";
    return "";
  }

  async function addStaffLogin() {
    const err = $("#stErr");
    const ok = $("#stOk");
    err.classList.add("hidden");
    ok.textContent = "";
    const phone = $("#stPhone").value.trim();
    if (!$("#stName").value.trim()) return staffFail("Enter the staff member's name.");
    if (!PHONE_RE.test(phone)) return staffFail("Mobile needs 10 digits starting with 6, 7, 8 or 9.");
    if (!$("#stPass").value) return staffFail("Set a password for this login.");
    const pwErr = passwordHint($("#stPass").value);
    if (pwErr) return staffFail("Password " + pwErr + ".");
    if (!$("#stBranch").value) return staffFail("Pick the branch this login belongs to.");
    const btn = $("#stGo");
    btn.innerHTML = '<span class="spinner"></span><span>Creating</span>';
    try {
      const out = await post("/api/admin/staff", {
        branch_id: $("#stBranch").value,
        full_name: $("#stName").value.trim(),
        phone: phone,
        email: $("#stEmail").value.trim() || null,
        password: $("#stPass").value,
        role: $("#stRole").value || "store",
      });
      const desk = out.role === "gate" ? "exit gate" : out.role === "cashier" ? "cash counter" : "store console";
      ok.textContent = out.full_name + " can now sign in to the " + desk + " with " + out.phone + ".";
      $("#stName").value = ""; $("#stPhone").value = ""; $("#stEmail").value = ""; $("#stPass").value = "";
      toast("Store login created", "ok");
    } catch (e) {
      err.textContent = e.message;
      err.classList.remove("hidden");
    } finally { icons(); }

    function staffFail(msg) {
      err.textContent = msg;
      err.classList.remove("hidden");
      err.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }

  /* ---------------------------------------------------------------- creator */
  function buildCreatorPanel() {
    $("label[for='crLogo']").classList.add("grow");
    attachCityDatalists();
    $("#brAdd").addEventListener("click", () => addBranchRow(true));
    $("#crLogo").addEventListener("change", async () => {
      const input = $("#crLogo");
      const err = $("#logoErr");
      err.classList.add("hidden");
      if (!input.files || !input.files.length) return;
      const file = input.files[0];
      if (file.size > 10 * 1024 * 1024) {
        err.textContent = "That image is over 10 MB — too heavy even to convert. Pick a smaller picture.";
        err.classList.remove("hidden");
        input.value = "";
        return;
      }
      $("#logoState").textContent = "Uploading " + file.name + "…";
      try {
        const out = await uploadLogo(file);
        state.logoUrl = out.url;
        $("#logoState").textContent = "Logo uploaded — it will show on the customer app.";
        renderCreatorPreview();
      } catch (e) {
        state.logoUrl = "";
        err.textContent = e.message;
        err.classList.remove("hidden");
        $("#logoState").textContent = "Upload failed — pick another image.";
        renderCreatorPreview();
      } finally { input.value = ""; }
    });

    $("#crName").addEventListener("input", () => {
      const code = $("#crCode");
      if (code.dataset.touched !== "1") code.value = autoCode($("#crName").value);
      renderCreatorPreview();
    });
    $("#crCode").addEventListener("input", () => { $("#crCode").dataset.touched = "1"; renderCreatorPreview(); });
    $("#crCode").addEventListener("blur", () => { $("#crCode").value = $("#crCode").value.toUpperCase(); });
    $("#crAccent").addEventListener("input", renderCreatorPreview);
    $("#crInk").addEventListener("input", renderCreatorPreview);
    $("#crEmblem").addEventListener("change", renderCreatorPreview);
    $("#crGo").addEventListener("click", createSupermarket);

    addBranchRow(false); // the main branch row
  }

  /* The image upload rides outside S.api because that helper JSON-encodes the
     body; a multipart file must be sent as FormData with its own content type. */
  async function uploadLogo(file) {
    const fd = new FormData();
    fd.append("file", await toUploadable(file));
    const headers = { Accept: "application/json" };
    if (S.session.access) headers.Authorization = "Bearer " + S.session.access;
    let res;
    try {
      res = await fetch("/api/admin/uploads/logo", { method: "POST", headers, body: fd });
    } catch (netErr) {
      throw new S.ApiError({ code: "network", message: "No connection. Try again once the network is back." }, 0);
    }
    const data = await res.json().catch(() => null);
    if (!res.ok) {
      throw new S.ApiError((data && data.error) || { code: "http_" + res.status, message: res.statusText }, res.status);
    }
    return data;
  }

  /* Phone photos come out 5 MB+ and camera formats (HEIC) often beat the
     server's PNG/JPG/WebP whitelist. Shrink big pictures to a web-ready
     thumbnail in the browser; pass through when the browser cannot decode. */
  async function toUploadable(file) {
    if (!file || file.size < 300 * 1024) return file;
    const MAX = 800;
    const src = URL.createObjectURL(file);
    try {
      const img = await new Promise((res, rej) => {
        const probe = new Image();
        probe.onload = () => res(probe);
        probe.onerror = () => rej(new Error("decode"));
        probe.src = src;
      });
      const scale = Math.min(1, MAX / Math.max(img.width, img.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(img.width * scale));
      canvas.height = Math.max(1, Math.round(img.height * scale));
      canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
      let blob = await new Promise((r) => canvas.toBlob(r, "image/webp", 0.86));
      let ext = ".webp";
      if (!blob || !blob.size) {
        blob = await new Promise((r) => canvas.toBlob(r, "image/jpeg", 0.86));
        ext = ".jpg";
      }
      if (!blob || !blob.size || blob.size >= file.size) return file;
      const base = file.name.replace(/\.[^.]*$/, "") || "logo";
      return new File([blob], base + ext, { type: blob.type });
    } catch (e) {
      return file;
    } finally { URL.revokeObjectURL(src); }
  }

  function autoCode(name) {
    const words = String(name || "").trim().split(/\s+/).filter(Boolean);
    if (!words.length) return "";
    const letters = words.length === 1
      ? words[0].replace(/[^A-Za-z0-9]/g, "").slice(0, 3)
      : words.slice(0, 3).map((w) => w[0]).join("");
    return letters.toUpperCase();
  }

  /* City inputs suggest catalogued Indian cities so branches land on names
     the customer picker already knows. */
  async function attachCityDatalists() {
    let datalist = $("#qcCities");
    if (!datalist) {
      try {
        const places = await get("/api/places");
        datalist = document.createElement("datalist");
        datalist.id = "qcCities";
        places.forEach((p) => datalist.appendChild(new Option(p.city + " · " + p.state, p.city)));
      } catch (e) {
        return;
      }
      document.body.appendChild(datalist);
    }
    $("#bCity").setAttribute("list", "qcCities");
  }

  function branchRowHtml(index) {
    const first = index === 0;
    return (
      '<div class="card-glass card-pad branch-row" data-brow="' + index + '">' +
      '<div class="row between mb-8"><b class="text-sm">' + (first ? "Main branch" : "Branch " + (index + 1)) +
      (first ? " <small class='text-dim'>(gets the dashboard login)</small>" : "") + "</b>" +
      (first ? "" : '<button class="icon-btn sm" type="button" data-bremove aria-label="Remove branch">' + icon("trash") + "</button>") + "</div>" +
      '<div class="grid grid-3">' +
      '<div class="field"><label>Branch name</label><input class="input brName" placeholder="' + (first ? "DMart Gandhinagar" : "DMart Satellite") + '" /></div>' +
      '<div class="field"><label>Code</label><input class="input mono brCode" placeholder="' + (first ? "DM-AHM-01" : "DM-AHM-02") + '" maxlength="24" /></div>' +
      '<div class="field"><label>City</label><input class="input brCity" list="qcCities" placeholder="Ahmedabad" /></div>' +
      '<div class="field"><label>Address</label><input class="input brAddr" /></div>' +
      '<div class="field"><label>GSTIN</label><input class="input mono brGst" /></div>' +
      (first
        ? '<div class="field"><label>&nbsp;</label><span class="text-sm text-dim" style="line-height:36px">Login added below</span></div>'
        : '<div class="field"><label>Staff mobile (optional, gets a login)</label><input class="input mono brPhone" inputmode="numeric" maxlength="11" /></div>') +
      "</div></div>"
    );
  }

  function addBranchRow() {
    const host = $("#branchRows");
    const index = host.children.length;
    if (index >= 8) { toast("Eight branches is the form limit — add more later from the market panel", "info"); return; }
    host.insertAdjacentHTML("beforeend", branchRowHtml(index));
    const row = host.lastElementChild;
    row.querySelector(".brName").addEventListener("input", () => {
      const codeInput = row.querySelector(".brCode");
      if (codeInput.dataset.touched !== "1") codeInput.value = autoBranchCode(row.querySelector(".brName").value, index);
    });
    row.querySelector(".brCode").addEventListener("input", () => { row.querySelector(".brCode").dataset.touched = "1"; });
    row.querySelector(".brCode").addEventListener("blur", (e) => { e.target.value = e.target.value.toUpperCase(); });
    const rm = row.querySelector("[data-bremove]");
    if (rm) {
      rm.addEventListener("click", () => {
        row.remove();
        [...$("#branchRows").children].forEach((r, i) => {
          r.dataset.brow = i;
          const head = r.querySelector("b");
          head.childNodes[0].textContent = i === 0 ? "Main branch " : "Branch " + (i + 1);
        });
      });
    }
  }

  function autoBranchCode(name, index) {
    const base = autoCode(name);
    return base ? base + (index > 0 ? "-" + (index + 1) : "") : "";
  }

  function renderCreatorPreview() {
    const node = $("#logoPreview");
    if (!node) return;
    node.innerHTML = S.emblem({
      name: $("#crName").value.trim() || "New store",
      logo_text: $("#crCode").value.trim().toUpperCase() || "S2G",
      accent: $("#crAccent").value,
      ink: $("#crInk").value,
      emblem: $("#crEmblem").value,
      logo_url: state.logoUrl || "",
    });
  }

  async function createSupermarket() {
    const err = $("#crErr");
    err.classList.add("hidden");
    $("#crResult").classList.add("hidden");

    const name = $("#crName").value.trim();
    const code = $("#crCode").value.trim().toUpperCase();
    const phone = $("#crPhone").value.trim();
    const password = $("#crPass").value;
    const rows = [...$("#branchRows").children];

    if (name.length < 2) return fail("Enter the supermarket name.");
    if (!/^[A-Za-z0-9_\-]{2,24}$/.test(code)) return fail("Short code needs 2-24 letters, digits or dashes.");
    if (!$("#crOwner").value.trim()) return fail("The dashboard login needs a name.");
    if (!PHONE_RE.test(phone)) return fail("The store manager's mobile needs 10 digits starting with 6, 7, 8 or 9.");
    if (!password) return fail("Set a password for the dashboard login.");
    const pwBreak = passwordHint(password);
    if (pwBreak) return fail("Password " + pwBreak + ".");
    const branches = rows.map((row) => {
      /* the main branch row carries no staff-phone input */
      const val = (cls) => ((row.querySelector(cls) || {}).value || "").trim();
      const rc = val(".brCode").toUpperCase();
      if (val(".brName").length < 2) return fail("Every branch needs a name.");
      if (!/^[A-Z0-9_\-]{2,24}$/.test(rc)) return fail("Branch codes need 2-24 letters, digits or dashes.");
      if (val(".brCity").length < 2) return fail("Set the city for branch " + val(".brName") + ".");
      if (val(".brPhone") && !PHONE_RE.test(val(".brPhone"))) {
        return fail("Staff mobile for " + val(".brName") + " needs 10 digits starting with 6-9.");
      }
      return {
        name: val(".brName"),
        code: rc,
        city: val(".brCity"),
        address: val(".brAddr"),
        gstin: val(".brGst"),
        staff_phone: val(".brPhone") || null,
      };
    });
    /* fail() signals with a null branch so the map can abort cleanly */
    if (branches.some((b) => !b || typeof b === "boolean")) return;

    const btn = $("#crGo");
    btn.innerHTML = '<span class="spinner"></span><span>Creating</span>';
    btn.setAttribute("disabled", "");
    try {
      const out = await post("/api/admin/supermarkets", {
        name: name,
        code: code,
        logo_text: code.slice(0, 2),
        tagline: $("#crTag").value.trim(),
        accent: $("#crAccent").value,
        ink: $("#crInk").value,
        emblem: $("#crEmblem").value,
        logo_url: state.logoUrl || null,
        login: {
          full_name: $("#crOwner").value.trim(),
          phone: phone,
          email: $("#crEmail").value.trim() || null,
          password: password,
        },
        branches: branches,
      });
      const host = S.clear($("#crLogins"));
      host.innerHTML =
        "<thead><tr><th>Store login</th><th>Mobile</th><th>Email</th><th>Branch</th><th>Password</th></tr></thead><tbody>" +
        out.logins.map((l) =>
          "<tr><td><b>" + esc(l.full_name) + "</b></td><td class='mono'>" + esc(l.phone) + "</td>" +
          "<td class='text-sm'>" + esc(l.email || "-") + "</td><td class='text-sm'>" + esc(l.branch) + "</td>" +
          "<td class='mono text-sm'>" + esc(password) + "</td></tr>").join("") + "</tbody>";
      $("#crResult").classList.remove("hidden");
      $("#crResult").scrollIntoView({ behavior: "smooth", block: "center" });
      state.logoUrl = "";
      $("#logoState").textContent = "No logo chosen — the generated tile will be used.";
      renderCreatorPreview();
      toast(out.store.name + " created with " + out.branch_count + " branch(es)", "ok", 5000);
      loadStores(true);
    } catch (e) {
      fail(e.message);
    } finally {
      btn.removeAttribute("disabled");
      icons();
    }

    function fail(msg) {
      err.textContent = msg;
      err.classList.remove("hidden");
      err.scrollIntoView({ behavior: "smooth", block: "center" });
      return true;
    }
  }

  /* --------------------------------------------------------------- reports */
  async function loadReports() {
    const host = S.clear($("#repCards"));
    host.appendChild(el("div", { class: "skeleton", style: "height:200px" }));
    try {
      const reports = await get("/api/admin/reports/sales?days=30");
      S.clear(host);
      if (!reports.length) {
        host.appendChild(el("div", { class: "card card-pad text-dim", text: "Nothing to report yet — sales appear here once stores go live." }));
        return;
      }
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

  /* -------------------------------------------------------------- feedback */
  async function loadFeedback(silent) {
    const host = S.clear($("#fbAdminList"));
    if (!silent) host.appendChild(el("div", { class: "skeleton", style: "height:80px" }));
    try {
      const status = $("#fbFilter").value;
      const rows = await get("/api/admin/feedback" + (status ? "?status=" + status : ""));
      updateFeedbackNotch(rows.filter((r) => r.status === "new").length);
      S.clear(host);
      if (!rows.length) {
        host.appendChild(el("div", { class: "center-text text-dim", text: "No feedback" + (status ? " in this filter" : " yet") + "." }));
        return;
      }
      rows.forEach((r) => {
        const badge = r.status === "new" ? "badge-warn" : r.status === "closed" ? "badge-danger" : "badge-ok";
        const stars = r.rating
          ? '<div class="rating-row mt-8">' + Array.from({ length: r.rating }, () => icon("starO")).join("") + "</div>"
          : "";
        const row = el("div", { class: "card-glass card-pad" });
        row.innerHTML =
          '<div class="row between gap-10 wrapline"><div class="row gap-8"><span class="badge badge-brand">' +
          esc(r.category) + '</span><span class="badge ' + badge + '">' + esc(r.status) +
          '</span></div><small class="text-dim">' + esc(date(r.created_at, true)) + "</small></div>" +
          '<div class="row gap-8 mt-8"><span class="acct-av" style="width:26px;height:26px;font-size:12px">' +
          esc((r.user_name || "?").trim()[0] || "?") + "</span>" +
          "<div class='stack gap-0'><b class='text-sm'>" + esc(r.user_name || "Customer") + "</b>" +
          "<small class='text-dim mono'>" + esc(r.user_phone || "") + "</small></div></div>" +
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
      if (silent) return;
      S.clear(host);
      host.appendChild(el("div", { class: "text-dim", text: e.message }));
    }
  }

  /* the side badge on the overview headline also tells you feedback is waiting */
  function updateFeedbackNotch(newCount) {
    const h3 = document.querySelector('[data-panel="feedback"] h3');
    if (!h3) return;
    let badge = $("#fbCount");
    if (!badge) {
      badge = el("span", { class: "badge badge-warn", id: "fbCount", style: "margin-left:8px" });
      h3.appendChild(badge);
    }
    if (typeof newCount === "undefined") {
      get("/api/admin/feedback?status=new")
        .then((rows) => { badge.hidden = false; badge.textContent = rows.length + " new"; badge.classList.toggle("hidden", !rows.length); })
        .catch(() => {});
    } else {
      badge.hidden = false;
      badge.textContent = newCount + " new";
      badge.classList.toggle("hidden", !newCount);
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
