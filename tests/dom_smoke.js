/* Headless DOM smoke test: boots each page, fails loudly on any runtime error. */
const fs = require("fs");
const path = require("path");
const { JSDOM, VirtualConsole } = require("jsdom");

const WEB = process.argv[2] || "H:/scan2go/web";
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
      const role = id.indexOf("admin") >= 0 ? "admin" : id.indexOf("store") >= 0 ? "store" : "customer";
      return json(200, { access_token: "t", refresh_token: "r", expires_in: 60, user: { id: "1", role, full_name: "Test User", is_active: true, branch_name: "Central", store_name: "Scan2Go Mart" } });
    }
    if (u.includes("/api/staff/summary")) return json(200, { branch_name: "Central", orders_today: 4, revenue_today_paise: 42100, pending_cash_count: 1, low_stock_count: 2, revenue_today_display: "Rs.421.00" });
    if (u.includes("/api/staff/inventory")) return json(200, { branch_id: "b1", branch_name: "Central", total_skus: 29, total_stock: 900, low_stock_count: 2, items: [{ product_id: "p1", barcode: "8901234567890", name: "Amul Taaza Toned Milk 500 ml", brand: "Amul", category: "Dairy", price_paise: 2660, mrp_paise: 2800, stock_qty: 4, low_stock_threshold: 6, units_sold: 12, revenue_paise: 9000, is_low: true, batch_no: "B1", expiry_date: null }] });
    if (u.includes("/api/staff/top-sellers")) return json(200, [{ product_id: "p1", name: "Amul Milk", barcode: "1", units_sold: 12, revenue_paise: 9000, discount_paise: 400 }]);
    if (u.includes("/api/staff/pending-cash")) return json(200, [{ order_id: "o1", order_no: "CEN-O000001", status: "cash_pending", payment_mode: "cash", branch_id: "b1", branch_name: "Central", store_name: "Scan2Go Mart", item_count: 2, total_qty: 2, subtotal_paise: 100, discount_total_paise: 0, taxable_paise: 100, gst_total_paise: 5, total_paise: 105, saved_paise: 0, placed_at: new Date().toISOString(), paid_at: null, completed_at: null, bill: null, exit_token: null, payment_status: null }]);
    if (u.includes("/api/staff/sales")) return json(200, { branch_id: "b1", branch_name: "Central", from_date: "2026-09-10", to_date: "2026-10-10", orders_count: 12, items_count: 30, gross_paise: 900000, discount_paise: 40000, gst_paise: 30000, net_paise: 890000, top_sellers: [{ product_id: "p1", name: "Amul Milk", barcode: "1", units_sold: 12, revenue_paise: 9000, discount_paise: 400 }] });
    if (u.includes("/api/staff/movements")) return json(200, [{ created_at: new Date().toISOString(), product: "Amul Milk", delta: -2, balance_after: 4, reason: "sale", note: "Order CEN-O1", order_id: "o1" }]);
    if (u.includes("/api/staff/exit/verify")) return json(200, { valid: true, message: "Exit approved", order_no: "CEN-O000001", bill_no: "CEN-000001", total_paise: 105, item_count: 2, paid_via: "online", customer_name: "Test User", used_at: new Date().toISOString() });
    if (u.includes("/api/admin/overview")) return json(200, { customers_total: 12, customers_active: 11, stores_total: 1, branches_total: 2, staff_total: 1, products_total: 29, orders_total: 40, orders_today: 3, revenue_today_paise: 12000, revenue_month_paise: 450000, pending_cash_orders: 1, low_stock_items: 2 });
    if (u.includes("/api/admin/reports/sales")) return json(200, [{ branch_id: "b1", branch_name: "Central", from_date: "a", to_date: "b", orders_count: 20, items_count: 50, gross_paise: 900000, discount_paise: 40000, gst_paise: 30000, net_paise: 890000, top_sellers: [{ product_id: "p1", name: "Amul Milk", barcode: "1", units_sold: 12, revenue_paise: 9000, discount_paise: 400 }] }]);
    if (u.includes("/api/admin/users")) return json(200, { users: [{ id: "u1", role: "customer", email: "a@b.c", phone: "9000000003", full_name: "Test User", is_active: true, branch_id: null, branch_name: null, created_at: new Date().toISOString(), last_login_at: new Date().toISOString() }], total: 1 });
    if (u.includes("/api/admin/stores")) return json(200, [{ id: "s1", name: "Scan2Go Mart", code: "S2G", logo_text: "S2G", is_active: true, branches: [{ id: "b1", name: "Central", code: "CEN", address: "x", city: "Mumbai", pincode: "400053", phone: "1", gstin: "g", counter_count: 1, is_active: true, store_id: "s1" }] }]);
    if (u.includes("/api/admin/products")) return json(200, [{ barcode: "8901234567890", name: "Amul Milk", brand: "Amul", category: "Dairy", hsn_code: "", gst_percent: 5, unit: "pc", mrp_paise: 2800, is_active: true }]);
    if (u.includes("/api/admin/offers")) return json(200, [{ id: "o1", name: "Dairy Saver", description: "", offer_type: "percent", branch_id: null, discount_percent: 5, discount_paise: 0, buy_qty: 0, get_qty: 0, combo_price_paise: 0, priority: 10, is_stackable: false, max_discount_paise: null, is_active: true, product_ids: ["p1"] }]);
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
  ["js/core.js", "js/app.js", "js/staff.js", "js/admin.js"].forEach((s) => {
    const p = path.join(WEB, s);
    if (!fs.existsSync(p)) return;
    if (file === "index.html" && !["js/core.js", "js/app.js"].includes(s)) return;
    if (file === "staff.html" && !["js/core.js", "js/staff.js"].includes(s)) return;
    if (file === "admin.html" && !["js/core.js", "js/admin.js"].includes(s)) return;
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
    const splash = doc.querySelector("#splash");
    logs.push("index: splash present = " + !!splash);
    const login = doc.querySelector("#loginForm");
    if (login) {
      doc.querySelector("#loginId").value = "9000000003";
      doc.querySelector("#loginPw").value = "scan2go123";
      login.dispatchEvent(new dom.window.Event("submit", { bubbles: true, cancelable: true }));
      await new Promise((r) => setTimeout(r, 2600));
    }
    logs.push("index: active view = " + (doc.querySelector(".view.active") || {}).id);
    const brandCard = doc.querySelector(".brand-card");
    logs.push("index: brand cards = " + doc.querySelectorAll(".brand-card").length);
    if (brandCard) {
      brandCard.dispatchEvent(new dom.window.Event("click", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 700));
      logs.push("index: after brand pick = " + (doc.querySelector(".view.active") || {}).id +
        " locations=" + doc.querySelectorAll(".branch-row").length);
      const br = doc.querySelector(".branch-row");
      if (br) {
        br.dispatchEvent(new dom.window.Event("click", { bubbles: true }));
        await new Promise((r) => setTimeout(r, 900));
        const scanView = doc.querySelector("#view-scan");
        logs.push("index: toasts after branch click = " +
          JSON.stringify(Array.from(doc.querySelectorAll(".toast")).map((t) => t.textContent.trim())));
        logs.push("index: scan view active = " + (scanView.classList.contains("active")) +
          " cartLines=" + doc.querySelectorAll("#cartLines .line").length);
        const modalBtn = doc.querySelector("#btnManual");
        if (modalBtn) modalBtn.dispatchEvent(new dom.window.Event("click", { bubbles: true }));
        await new Promise((r) => setTimeout(r, 250));
        logs.push("index: modal open = " + !doc.querySelector("#modalRoot").hidden);
        const x = doc.querySelector("#modalX");
        if (x) x.dispatchEvent(new dom.window.Event("click", { bubbles: true }));
        await new Promise((r) => setTimeout(r, 250));
        logs.push("index: modal closed by X = " + doc.querySelector("#modalRoot").hidden);
        const sx = doc.querySelector("#scanClose");
        if (sx) sx.dispatchEvent(new dom.window.Event("click", { bubbles: true }));
        await new Promise((r) => setTimeout(r, 400));
        logs.push("index: scanner X -> " + (doc.querySelector(".view.active") || {}).id);
      }
    }
    logs.push("index: topbar visible = " + !doc.querySelector("#topbar").hidden);
  }

  if (file === "staff.html") {
    const btn = doc.querySelector("#gGo");
    if (btn) btn.dispatchEvent(new dom.window.Event("click", { bubbles: true }));
    await new Promise((r) => setTimeout(r, 500));
    logs.push("staff: console visible = " + !doc.querySelector("#app").hidden);
    for (const p of ["exit", "cash", "inventory", "restock", "sales", "overview"]) {
      const b = doc.querySelector('.side-nav button[data-nav="' + p + '"]');
      if (b) b.dispatchEvent(new dom.window.Event("click", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 300));
      logs.push("staff: panel " + p + " active = " + !!doc.querySelector('.panel[data-panel="' + p + '"].active'));
    }
    await new Promise((r) => setTimeout(r, 300));
    const vInput = doc.querySelector("#qrManual");
    if (vInput) {
      vInput.value = "S2GO1:abcdef";
      const go = doc.querySelector("#qrGo");
      go.dispatchEvent(new dom.window.Event("click", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 400));
      logs.push("staff: verdict rendered = " + (doc.querySelector(".verdict.ok") ? "yes" : "no"));
      logs.push("staff: inventory rows = " + doc.querySelectorAll("#invTable tbody tr").length);
    }
  }

  if (file === "admin.html") {
    const btn = doc.querySelector("#gGo");
    if (btn) btn.dispatchEvent(new dom.window.Event("click", { bubbles: true }));
    await new Promise((r) => setTimeout(r, 500));
    logs.push("admin: console visible = " + !doc.querySelector("#app").hidden);
    for (const p of ["users", "stores", "catalogue", "offers", "reports", "overview"]) {
      const b = doc.querySelector('.side-nav button[data-nav="' + p + '"]');
      if (b) b.dispatchEvent(new dom.window.Event("click", { bubbles: true }));
      await new Promise((r) => setTimeout(r, 300));
      logs.push("admin: panel " + p + " active = " + !!doc.querySelector('.panel[data-panel="' + p + '"].active'));
    }
  }

  dom.window.close();
}

(async () => {
  for (const f of ["index.html", "staff.html", "admin.html"]) {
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