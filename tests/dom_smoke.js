/* Headless DOM smoke test: boots each page, fails loudly on any runtime error. */
const fs = require("fs");
const path = require("path");
const { JSDOM, VirtualConsole } = require("jsdom");

const WEB = process.argv[2] || path.resolve(__dirname, "..", "web");
const errors = [];
const logs = [];

function vc() {
  const v = new VirtualConsole();
  v.on("jsdomError", (e) => errors.push("jsdomError: " + (e.stack || e.message)));
  v.on("error", (...a) =>
    errors.push("console.error: " + a.map((x) => (x && x.stack ? x.stack : String(x))).join(" "))
  );
  v.on("warn", (...a) => logs.push("console.warn: " + a.map(String).join(" ")));
  return v;
}

function stubFetch() {
  return async (url, opts) => {
    const u = String(url);
    const json = (status, body) => ({
      status,
      ok: status >= 200 && status < 300,
      headers: { get: (h) => (h === "content-type" ? "application/json" : null) },
      json: async () => body,
      text: async () => JSON.stringify(body),
      blob: async () => ({}),
    });

    if (u.includes("/api/auth/me")) return json(401, { error: { code: "unauthorized", message: "no" } });
    if (u.includes("/api/auth/login")) {
      let id = "";
      try { id = (JSON.parse(opts.body) || {}).identifier || ""; } catch (e) {}
      const role = id.indexOf("admin") >= 0 ? "admin" : id.indexOf("store") >= 0 ? "store"
        : id.indexOf("9000000005") >= 0 ? "gate" : id.indexOf("9000000006") >= 0 ? "cashier" : "customer";
      return json(200, { access_token: "t", refresh_token: "r", expires_in: 60, user: { id: "1", role, full_name: "Test User", is_active: true, branch_name: "Central", store_name: "Scan2Go Mart" } });
    }
    if (u.includes("/api/staff/summary")) return json(200, { branch_name: "Central", orders_today: 4, revenue_today_paise: 42100, pending_cash_count: 1, low_stock_count: 2, revenue_today_display: "Rs.421.00" });
    if (u.includes("/api/staff/inventory")) return json(200, { branch_id: "b1", branch_name: "Central", total_skus: 29, total_stock: 900, low_stock_count: 2, items: [{ product_id: "p1", barcode: "8901234567890", name: "Amul Taaza Toned Milk 500 ml", brand: "Amul", category: "Dairy", price_paise: 2660, mrp_paise: 2800, stock_qty: 4, low_stock_threshold: 6, units_sold: 12, revenue_paise: 9000, is_low: true, batch_no: "B1", expiry_date: null }] });
    if (u.includes("/api/staff/top-sellers")) return json(200, [{ product_id: "p1", name: "Amul Milk", barcode: "1", units_sold: 12, revenue_paise: 9000, discount_paise: 400 }]);
    if (u.includes("/api/staff/pending-cash")) return json(200, [{ order_id: "o1", order_no: "CEN-O000001", status: "cash_pending", payment_mode: "cash", branch_id: "b1", branch_name: "Central", store_name: "Scan2Go Mart", item_count: 2, total_qty: 2, subtotal_paise: 100, discount_total_paise: 0, taxable_paise: 100, gst_total_paise: 5, total_paise: 105, saved_paise: 0, placed_at: new Date().toISOString(), paid_at: null, completed_at: null, bill: null, exit_token: null, payment_status: null }]);
    if (u.includes("/api/staff/cash/lookup")) return json(200, { order_id: "o1", order_no: "CEN-O000001", status: "cash_pending", bill_no: null, customer_name: "Test User", customer_phone: "9000000003", items: [{ name: "Amul Milk", barcode: "1", qty: 2, unit_price_paise: 50, total_paise: 100 }], item_count: 1, total_qty: 2, subtotal_paise: 100, discount_total_paise: 0, gst_total_paise: 5, total_paise: 105, paid_at: null });
    if (u.includes("/api/staff/exit/history")) return json(200, [{ order_no: "CEN-O000001", bill_no: "CEN-000001", customer_name: "Test User", item_count: 2, total_paise: 105, paid_via: "online", used_at: new Date().toISOString() }]);
    if (u.includes("/api/staff/sales")) return json(200, { branch_id: "b1", branch_name: "Central", from_date: "2026-09-10", to_date: "2026-10-10", orders_count: 12, items_count: 30, gross_paise: 900000, discount_paise: 40000, gst_paise: 30000, net_paise: 890000, top_sellers: [{ product_id: "p1", name: "Amul Milk", barcode: "1", units_sold: 12, revenue_paise: 9000, discount_paise: 400 }] });
    if (u.includes("/api/staff/movements")) return json(200, [{ created_at: new Date().toISOString(), product: "Amul Milk", delta: -2, balance_after: 4, reason: "sale", note: "Order CEN-O1", order_id: "o1" }]);
    if (u.includes("/api/staff/exit/verify")) return json(200, { valid: true, message: "Exit approved", order_no: "CEN-O000001", bill_no: "CEN-000001", total_paise: 105, item_count: 2, total_qty: 2, paid_via: "online", customer_name: "Test User", used_at: new Date().toISOString(), items: [{ name: "Amul Milk", barcode: "1", qty: 2, unit_price_paise: 50, total_paise: 100 }] });
    if (u.includes("/api/admin/feedback")) return json(200, [{ id: "fb1", category: "scanner", rating: 4, message: "Scanner is aligned now", context: "DMart", status: "new", created_at: new Date().toISOString() }]);
    if (u.includes("/api/admin/overview")) return json(200, { customers_total: 12, customers_active: 11, stores_total: 1, branches_total: 2, staff_total: 1, products_total: 29, orders_total: 40, orders_today: 3, revenue_today_paise: 12000, revenue_month_paise: 450000, pending_cash_orders: 1, low_stock_items: 2 });
    if (u.includes("/api/admin/reports/sales")) return json(200, [{ branch_id: "b1", branch_name: "Central", from_date: "a", to_date: "b", orders_count: 20, items_count: 50, gross_paise: 900000, discount_paise: 40000, gst_paise: 30000, net_paise: 890000, top_sellers: [{ product_id: "p1", name: "Amul Milk", barcode: "1", units_sold: 12, revenue_paise: 9000, discount_paise: 400 }] }]);
    if (u.includes("/api/admin/users")) return json(200, { users: [{ id: "u1", role: "customer", email: "a@b.c", phone: "9000000003", full_name: "Test User", is_active: true, branch_id: null, branch_name: null, created_at: new Date().toISOString(), last_login_at: new Date().toISOString() }], total: 1 });
    if (u.includes("/api/admin/stores")) return json(200, [{ id: "s1", name: "Scan2Go Mart", code: "S2G", logo_text: "S2G", is_active: true, branches: [{ id: "b1", name: "Central", code: "CEN", address: "x", city: "Mumbai", pincode: "400053", phone: "1", gstin: "g", counter_count: 1, is_active: true, store_id: "s1" }] }]);
    if (u.includes("/api/admin/products")) return json(200, [{ barcode: "8901234567890", name: "Amul Milk", brand: "Amul", category: "Dairy", hsn_code: "", gst_percent: 5, unit: "pc", mrp_paise: 2800, is_active: true }]);
    if (u.includes("/api/admin/offers")) return json(200, [{ id: "o1", name: "Dairy Saver", description: "", offer_type: "percent", branch_id: null, discount_percent: 5, discount_paise: 0, buy_qty: 0, get_qty: 0, combo_price_paise: 0, priority: 10, is_stackable: false, max_discount_paise: null, is_active: true, product_ids: ["p1"] }]);
    if (u.includes("/api/auth/otp/request")) return json(200, { sent: true, expires_in: 360, phone_masked: "98******90", dev_code: "123456" });
    if (u.includes("/api/auth/feedback")) return json(200, { id: "f1", category: "general", rating: 0, message: "Test", context: null, status: "new", created_at: new Date().toISOString() });
    if (u.includes("/api/feedback/mine")) return json(200, [{ id: "f1", category: "general", rating: 4, message: "Scanned fine", context: null, status: "new", created_at: new Date().toISOString() }]);
    if (u.includes("/api/cities")) return json(200, [{ name: "Bengaluru", state: "Karnataka", store_count: 2, branch_count: 3, stores: [
      { id: "s1", name: "DMart", code: "DM", logo_text: "DM", tagline: "Everyday low price", accent: "#E23744", ink: "#8C1119", emblem: "basket", logo_url: null, is_active: true, branches: [
        { id: "b1", name: "DMart Gandhinagar", code: "DM-AHM-01", address: "Sachivalaya Complex", city: "Ahmedabad", pincode: "380009", phone: "1", gstin: "g", counter_count: 1, is_active: true, store_id: "s1" },
        { id: "b1b", name: "DMart Banashankari", code: "DM-BLR-01", address: "DC White Complex", city: "Bengaluru", pincode: "560070", phone: "2", gstin: "g", counter_count: 1, is_active: true, store_id: "s1" }] },
      { id: "s3", name: "Big Bazaar", code: "BB", logo_text: "BB", tagline: "Shop more, pay less", accent: "#E4002B", ink: "#7A0018", emblem: "sun", logo_url: null, is_active: true, branches: [
        { id: "b3", name: "Big Bazaar Lalbagh", code: "BB-BLR-01", address: "Garuda Mall", city: "Bengaluru", pincode: "560004", phone: "3", gstin: "g", counter_count: 1, is_active: true, store_id: "s3" }] }] }]);
    if (u.includes("/api/stores/search")) return json(200, { query: "blr", cities: ["Bengaluru"], stores: [] });
    if (u.includes("/api/stores")) return json(200, [
      { id: "s1", name: "DMart", code: "DM", logo_text: "DM", tagline: "Everyday low price", accent: "#E23744", ink: "#8C1119", is_active: true, branches: [
        { id: "b1", name: "DMart Andheri West", code: "DM-MUM-01", address: "Cross Road A, Lokhandwala", city: "Mumbai", pincode: "400053", phone: "1", gstin: "g", counter_count: 1, is_active: true, store_id: "s1" },
        { id: "b2", name: "DMart Banashankari", code: "DM-BLR-01", address: "DC White Complex", city: "Bengaluru", pincode: "560070", phone: "2", gstin: "g", counter_count: 1, is_active: true, store_id: "s1" }] },
      { id: "s2", name: "Big Bazaar", code: "BB", logo_text: "BB", tagline: "Shop more, pay less", accent: "#E4002B", ink: "#7A0018", is_active: true, branches: [
        { id: "b3", name: "Big Bazaar Lalbagh", code: "BB-BLR-01", address: "Garuda Mall", city: "Bengaluru", pincode: "560004", phone: "3", gstin: "g", counter_count: 1, is_active: true, store_id: "s2" }] }]);
    if (u.includes("/api/cart/select-branch")) return json(200, cartFixture());
    if (u.includes("/api/cart/items/remove")) return json(200, cartFixture([]));
    if (u.includes("/api/cart/items/")) return json(200, cartFixture());
    if (u.endsWith("/api/cart")) return json(200, cartFixture());
    if (u.includes("/api/cart/scan")) return json(200, { found: true, barcode: "1", name: "Test" });
    if (u.includes("/api/orders?")) return json(200, { orders: [], total_orders: 0 });
    return json(200, {});
  };
}

function cartFixture(items) {
  const lines = items || [
    { product_id: "p1", barcode: "8901234567890", name: "Amul Taaza Toned Milk 500 ml", brand: "Amul", unit: "pc", qty: 2, unit_price_paise: 2660, mrp_paise: 2800, gst_percent: 5, gross_paise: 5320, discount_paise: 266, taxable_paise: 5054, gst_paise: 253, total_paise: 5307, offer_tags: ["Dairy Morning Saver"], stock_qty: 40, price_changed: false, current_price_paise: 2660, available_qty: 38 },
  ];
  return {
    cart_id: "c1", branch_id: "b1", branch_name: "Central", store_name: "Scan2Go Mart", status: "active",
    lines,
    applied_offers: [{ offer_id: "o1", name: "Dairy Morning Saver", offer_type: "percent", discount_paise: 266 }],
    gst_breakup: [{ gst_percent: 5, taxable_paise: 5054, cgst_paise: 126, sgst_paise: 127, total_paise: 5307 }],
    item_count: lines.length, total_qty: lines.reduce((a, l) => a + l.qty, 0),
    subtotal_paise: 5320, discount_total_paise: 266, taxable_paise: 5054, gst_total_paise: 253,
    total_paise: 5307, saved_paise: 266, updated_at: new Date().toISOString(),
  };
}

async function run(file) {
  const html = fs.readFileSync(path.join(WEB, file), "utf8");
  const dom = new JSDOM(html, {
    url: "http://localhost:8000/" + file,
    runScripts: "dangerously",
    resources: undefined,
    pretendToBeVisual: true,
    virtualConsole: vc(),
    beforeParse(window) {
      window.fetch = stubFetch();
      window.matchMedia = () => ({ matches: false, addListener() {}, removeListener() {} });
      window.Html5Qrcode = undefined;
      window.requestAnimationFrame = (cb) => setTimeout(() => cb(Date.now()), 0);
      window.cancelAnimationFrame = (id) => clearTimeout(id);
      window.scrollTo = () => {};
      window.navigator.vibrate = () => {};
      window.localStorage.clear();
      window.addEventListener("error", (e) => errors.push(file + " window.error: " + e.message));
      window.addEventListener("unhandledrejection", (e) => errors.push(file + " rejection: " + (e.reason && e.reason.message)));
    },
  });

  // manual script injection (jsdom will not fetch local files)
  ["js/core.js", "js/app.js", "js/staff.js", "js/admin.js", "js/login.js", "js/exit.js", "js/cash.js"].forEach((s) => {
    const p = path.join(WEB, s);
    if (!fs.existsSync(p)) return;
    if (file === "index.html" && !["js/core.js", "js/app.js"].includes(s)) return;
    if (file === "staff.html" && !["js/core.js", "js/staff.js"].includes(s)) return;
    if (file === "admin.html" && !["js/core.js", "js/admin.js"].includes(s)) return;
    if (file === "exit.html" && !["js/core.js", "js/exit.js"].includes(s)) return;
    if (file === "cash.html" && !["js/core.js", "js/cash.js"].includes(s)) return;
    if (["login.html", "login-password.html", "signup.html"].includes(file) && s !== "js/core.js" && s !== "js/login.js") return;
    const code = fs.readFileSync(p, "utf8");
    const script = dom.window.document.createElement("script");
    script.textContent = code;
    try { dom.window.document.body.appendChild(script); }
    catch (e) { errors.push(file + " injecting " + s + ": " + e.message); }
  });

  await new Promise((r) => setTimeout(r, 2800));
  const doc = dom.window.document;

  // exercise a few interactions on the customer app
  if (file === "index.html") {
    logs.push("index: splash present = " + !!doc.querySelector("#splash"));
    logs.push("index: google option = " + !!doc.querySelector("#btnGoogle"));
    logs.push("index: apple option = " + !!doc.querySelector("#btnApple"));
    logs.push("index: otp option = " + !!doc.querySelector("#btnOtpSend"));
    logs.push("index: profile button = " + !!doc.querySelector("#btnProfile"));
    logs.push("index: no demo password in page = " + (doc.body.innerHTML.indexOf("scan2go123") === -1));

    const details = doc.querySelector(".pw-details");
    if (details) details.open = true;
    const pwId = doc.querySelector("#pwId");
    const pwPw = doc.querySelector("#pwPw");
    if (pwId && pwPw) {
      pwId.value = "customer@scan2go.test";
      pwPw.value = "scan2go123";
      doc.querySelector("#btnPwLogin").dispatchEvent(new dom.window.Event("click", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 1200));
    }
    logs.push("index: after login view = " + (doc.querySelector(".view.active") || {}).id);
    logs.push("index: topbar visible = " + !doc.querySelector("#topbar").hidden);

    const ph = doc.querySelector("#phInput");
    if (ph) { ph.value = "9876543210"; ph.dispatchEvent(new dom.window.Event("input", { bubbles: true })); }
    doc.querySelector("#btnOtpSend").dispatchEvent(new dom.window.Event("click", { bubbles: true }));
    await new Promise((r) => setTimeout(r, 600));
    logs.push("index: otp step shown = " + !doc.querySelector("#otpStep").classList.contains("hidden"));
    doc.querySelector("#btnOtpBack").dispatchEvent(new dom.window.Event("click", { bubbles: true }));

    await new Promise((r) => setTimeout(r, 700));
    logs.push("index: cities rendered = " + doc.querySelectorAll("#cityGrid .city-card").length);
    const search = doc.querySelector("#citySearch");
    search.value = "blr";
    search.dispatchEvent(new dom.window.Event("input", { bubbles: true }));
    await new Promise((r) => setTimeout(r, 700));
    logs.push("index: search chips = " + doc.querySelectorAll("#searchResults .city-chip").length);
    const chip = doc.querySelector("#searchResults .city-chip");
    if (chip) {
      chip.dispatchEvent(new dom.window.Event("click", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 800));
      logs.push("index: store view = " + (doc.querySelector(".view.active") || {}).id +
        " stores=" + doc.querySelectorAll("#storeList .store-row").length +
        " emblems=" + doc.querySelectorAll("#storeList .store-logo svg, #storeList .store-logo img").length);
      const store = doc.querySelector("#storeList .store-row");
      if (store) {
        store.dispatchEvent(new dom.window.Event("click", { bubbles: true }));
        await new Promise((r) => setTimeout(r, 700));
        logs.push("index: branch view = " + (doc.querySelector(".view.active") || {}).id +
          " locations=" + doc.querySelectorAll("#branchList .branch-row").length);
        const br = doc.querySelector("#branchList .branch-row");
        if (br) {
          br.dispatchEvent(new dom.window.Event("click", { bubbles: true }));
          await new Promise((r) => setTimeout(r, 1000));
          logs.push("index: scan view active = " +
            doc.querySelector("#view-scan").classList.contains("active") +
            " cartLines=" + doc.querySelectorAll("#cartLines .line").length);
          logs.push("index: scanner halves = " +
            (doc.querySelector(".scanner-half") ? 1 : 0) + (doc.querySelector(".cart-half") ? 1 : 0));
          logs.push("index: reticle wired = " + (typeof dom.window.ResizeObserver !== "undefined") +
            " cssDriven=" + (doc.querySelector(".reticle").getAttribute("class").indexOf("reticle") >= 0));
          const mb = doc.querySelector("#btnManual");
          if (mb) mb.dispatchEvent(new dom.window.Event("click", { bubbles: true }));
          await new Promise((r) => setTimeout(r, 250));
          logs.push("index: modal open = " + !doc.querySelector("#modalRoot").hidden);
          doc.querySelector("#modalX").dispatchEvent(new dom.window.Event("click", { bubbles: true }));
          await new Promise((r) => setTimeout(r, 250));
          logs.push("index: modal closed by X = " + doc.querySelector("#modalRoot").hidden);
        }
      }
    }

    const pf = doc.querySelector("#btnProfile");
    if (pf) pf.dispatchEvent(new dom.window.Event("click", { bubbles: true }));
    await new Promise((r) => setTimeout(r, 800));
    logs.push("index: profile view = " + (doc.querySelector(".view.active") || {}).id);
    logs.push("index: feedback form = " + !!doc.querySelector("#btnFeedback"));
    logs.push("index: profile options = " + doc.querySelectorAll("#view-profile .list-btn").length);
    const msg = doc.querySelector("#fbMessage");
    if (msg) {
      msg.value = "Testing the feedback form end to end";
      doc.querySelector("#btnFeedback").dispatchEvent(new dom.window.Event("click", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 700));
      logs.push("index: feedback rows = " + doc.querySelectorAll("#fbHistory .fb-row").length);
    }
  }

  if (["login.html", "login-password.html", "signup.html"].includes(file)) {
    logs.push(file + ": gate card = " + !!doc.querySelector(".gate-card"));
    logs.push(file + ": logo drawn = " + (doc.querySelector("#mark svg") !== null));
    logs.push(file + ": back link = " + (doc.querySelector("#btnBack") !== null));
    logs.push(file + ": no demo password = " + (doc.body.innerHTML.indexOf("scan2go123") === -1));
  }

  if (file === "staff.html") {
    const gId = doc.querySelector("#gId");
    const gPw = doc.querySelector("#gPw");
    if (gId && gPw) {
      gId.value = "store@scan2go.test";
      gPw.value = "scan2go123";
      doc.querySelector("#gGo").dispatchEvent(new dom.window.Event("click", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 800));
    }
    logs.push("staff: console visible = " + !doc.querySelector("#app").hidden);
    for (const p of ["inventory", "offers", "restock", "sales", "overview"]) {
      const b = doc.querySelector('.side-nav button[data-nav="' + p + '"]');
      if (b) b.dispatchEvent(new dom.window.Event("click", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 300));
      logs.push("staff: panel " + p + " active = " + !!doc.querySelector('.panel[data-panel="' + p + '"].active'));
    }
    // the exit gate and the cash counter are separate desks with their own
    // logins, so the store console must not offer them
    logs.push("staff: exit panel gone = " + !doc.querySelector('.panel[data-panel="exit"]'));
    logs.push("staff: cash panel gone = " + !doc.querySelector('.panel[data-panel="cash"]'));
    logs.push("staff: exit nav gone = " + !doc.querySelector('.side-nav button[data-nav="exit"]'));
    logs.push("staff: cash nav gone = " + !doc.querySelector('.side-nav button[data-nav="cash"]'));
    await new Promise((r) => setTimeout(r, 300));
    logs.push("staff: inventory rows = " + doc.querySelectorAll("#invTable tbody tr").length);
    logs.push("staff: low stock list = " + doc.querySelectorAll("#lowStockList > *").length);
  }

  if (file === "exit.html") {
    const gId = doc.querySelector("#gId");
    const gPw = doc.querySelector("#gPw");
    if (gId && gPw) {
      gId.value = "9000000005";
      gPw.value = "scan2go123";
      doc.querySelector("#gGo").dispatchEvent(new dom.window.Event("click", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 900));
    }
    logs.push("exit: desk visible = " + !doc.querySelector("#app").hidden);
    const vInput = doc.querySelector("#qrManual");
    if (vInput) {
      vInput.value = "S2GO1:0123456789abcdef0123456789abcdef";
      doc.querySelector("#qrGo").dispatchEvent(new dom.window.Event("click", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 500));
      logs.push("exit: verdict rendered = " + (doc.querySelector(".verdict.ok") ? "yes" : "no"));
      logs.push("exit: basket rows shown = " + doc.querySelectorAll("#verdictHost .row.between").length);
    }
    logs.push("exit: scan next button = " + !!doc.querySelector("#btnNext"));
    logs.push("exit: history rows = " + doc.querySelectorAll("#histTable tbody tr").length);
  }

  if (file === "cash.html") {
    const gId = doc.querySelector("#gId");
    const gPw = doc.querySelector("#gPw");
    if (gId && gPw) {
      gId.value = "9000000006";
      gPw.value = "scan2go123";
      doc.querySelector("#gGo").dispatchEvent(new dom.window.Event("click", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 900));
    }
    logs.push("cash: desk visible = " + !doc.querySelector("#app").hidden);
    const bInput = doc.querySelector("#billNo");
    if (bInput) {
      bInput.value = "CEN-O000001";
      doc.querySelector("#btnLookup").dispatchEvent(new dom.window.Event("click", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 500));
      logs.push("cash: purchase detail shown = " + !!doc.querySelector("#detailHost .row.between"));
    }
    logs.push("cash: queue rows = " + doc.querySelectorAll("#queueTable tbody tr").length);
  }

  if (file === "admin.html") {
    const gId = doc.querySelector("#gId");
    const gPw = doc.querySelector("#gPw");
    if (gId && gPw) {
      gId.value = "admin@scan2go.test";
      gPw.value = "scan2go123";
      doc.querySelector("#gGo").dispatchEvent(new dom.window.Event("click", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 800));
    }
    logs.push("admin: console visible = " + !doc.querySelector("#app").hidden);
    for (const p of ["overview", "users", "stores", "creator", "reports", "feedback"]) {
      const b = doc.querySelector('.side-nav button[data-nav="' + p + '"]');
      if (b) b.dispatchEvent(new dom.window.Event("click", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 300));
      logs.push("admin: panel " + p + " active = " + !!doc.querySelector('.panel[data-panel="' + p + '"].active'));
    }
    // the catalogue and offers panels retired to the store console
    logs.push("admin: catalogue panel gone = " + !doc.querySelector('.panel[data-panel="catalogue"]'));
    logs.push("admin: offers panel gone = " + !doc.querySelector('.panel[data-panel="offers"]'));
    logs.push("admin: creator submit wired = " + !!doc.querySelector("#crGo"));
    logs.push("admin: branch rows = " + doc.querySelectorAll("#branchRows .branch-row").length);
  }

  dom.window.close();
}

(async () => {
  for (const f of ["index.html", "login.html", "login-password.html", "signup.html", "staff.html", "exit.html", "cash.html", "admin.html"]) {
    logs.push("--- " + f);
    await run(f);
  }
  logs.forEach((l) => console.log(l));
  if (errors.length) {
    console.log("\nRUNTIME ERRORS:");
    errors.forEach((e) => console.log("  " + e));
    process.exit(1);
  }
  console.log("\nNO RUNTIME ERRORS");
})();