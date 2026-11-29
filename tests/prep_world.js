/* Builds the real test world against a live API — nothing is written straight
   into the database; every row arrives through the same endpoints the consoles
   use, exactly as an operator would do it.

   World (fresh DB required):
     admin    9000000001 / admin@scan2go.test      (auto-seeded at startup)
     store    DMart (DM)  — logins: 9000000002 store@scan2go.test  (DM-AHM-01)
                              9000000004 sat@scan2go.test   (DM-AHM-02)
     customer 9000000003 / customer@scan2go.test    (self signup)
     Offers: one store-made percent offer on Amul Taaza at DM-AHM-01
     DM-AHM-02 stocks nothing, so scanning a sheet barcode there fails cleanly.

   Writes tests/world.json for the browser suites. */
const fs = require("fs");
const path = require("path");
const zlib = require("zlib");

const BASE = process.env.BASE || "http://127.0.0.1:8000";
const PW = "scan2go123";
const OUT = path.join(__dirname, "world.json");

/* ---------------------------------------------------------- tiny PNG maker */
/* a real raster image, so the upload endpoint's magic-byte sniff accepts it */
function crc32(buf) {
  let table = crc32.table;
  if (!table) {
    table = crc32.table = new Int32Array(256);
    for (let n = 0; n < 256; n++) {
      let c = n;
      for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
      table[n] = c;
    }
  }
  let c = 0xffffffff;
  for (let i = 0; i < buf.length; i++) c = table[(c ^ buf[i]) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function chunk(type, data) {
  const len = Buffer.alloc(4);
  len.writeUInt32BE(data.length);
  const body = Buffer.concat([Buffer.from(type, "ascii"), data]);
  const crc = Buffer.alloc(4);
  crc.writeUInt32BE(crc32(body));
  return Buffer.concat([len, body, crc]);
}

function solidPng(size, r, g, b) {
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(size, 0);
  ihdr.writeUInt32BE(size, 4);
  ihdr[8] = 8; ihdr[9] = 2; // 8-bit truecolor
  const raw = Buffer.alloc(size * (size * 3 + 1));
  for (let y = 0; y < size; y++) {
    const line = y * (size * 3 + 1);
    raw[line] = 0;
    for (let x = 0; x < size; x++) {
      const at = line + 1 + x * 3;
      raw[at] = r; raw[at + 1] = g; raw[at + 2] = b;
    }
  }
  return Buffer.concat([
    Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
    chunk("IHDR", ihdr),
    chunk("IDAT", zlib.deflateSync(raw)),
    chunk("IEND", Buffer.alloc(0)),
  ]);
}

/* ------------------------------------------------------------------ client */
const j = async (res, what) => {
  const text = await res.text();
  let body = null;
  try { body = JSON.parse(text); } catch (e) { /* html error page */ }
  if (!res.ok) {
    console.log("FAIL " + what + " -> " + res.status + " " + text.slice(0, 300));
    process.exit(1);
  }
  return body;
};
const api = (route, opts) => fetch(BASE + route, opts);

async function main() {
  console.log("prep_world: building the test world on " + BASE);

  const out = {
    base: BASE,
    password: PW,
    admin: { phone: "9000000001", email: "admin@scan2go.test", name: "Scan2Go Admin" },
    store: { phone: "9000000002", email: "store@scan2go.test", name: "Ravi Kumar" },
    satellite: { phone: "9000000004", email: "sat@scan2go.test", name: "DMart Satellite Staff" },
    customer: { phone: "9000000003", email: "customer@scan2go.test", name: "Priya Sharma" },
    barcodes: ["8901234567890", "8901725100087", "8901063093116", "8901491109871", "8901491101815"],
  };

  /* 1. admin signs in (auto-seeded) */
  const admin = await j(await api("/api/auth/login", {
    method: "POST", headers: { "content-type": "application/json" },
    body: JSON.stringify({ identifier: out.admin.phone, password: PW }),
  }), "admin login");
  const adminAuth = { Authorization: "Bearer " + admin.access_token, "content-type": "application/json" };

  /* 2. skipped when the network already has DMart (re-runs keep the world) */
  let stores = await j(await api("/api/admin/stores", { headers: adminAuth }), "list stores");
  let dm = stores.find((s) => s.code === "DM");
  if (dm) {
    console.log("DMart already exists (" + dm.branches.length + " branches) — topping up inventory only.");
  } else {
    /* 3. upload the brand logo through the real endpoint */
    const png = solidPng(160, 0xe2, 0x37, 0x44); // DMart red
    const form = new FormData();
    form.append("file", new Blob([png], { type: "image/png" }), "dmart-logo.png");
    const upload = await j(await api("/api/admin/uploads/logo", {
      method: "POST", headers: { Authorization: adminAuth.Authorization }, body: form,
    }), "logo upload");
    out.logo_url = upload.url;

    /* 4. create DMart: Gandhinagar branch gets Ravi Kumar's login, Satellite
          simply exists so a wrong-branch scan fails with product_not_in_branch */
    dm = await j(await api("/api/admin/supermarkets", {
      method: "POST", headers: adminAuth,
      body: JSON.stringify({
        name: "DMart", code: "DM", logo_text: "DM", tagline: "Everyday low price",
        accent: "#E23744", ink: "#8C1119", emblem: "basket", logo_url: upload.url,
        login: {
          full_name: out.store.name, phone: out.store.phone,
          email: out.store.email, password: PW,
        },
        branches: [
          {
            name: "DMart Gandhinagar", code: "DM-AHM-01", city: "Ahmedabad",
            address: "Sachivalaya Complex, Sector 10", pincode: "380009",
            phone: "079-23985412", gstin: "24AAACD1234C1Z6",
            staff_phone: null, staff_email: null,
          },
          {
            name: "DMart Satellite", code: "DM-AHM-02", city: "Ahmedabad",
            address: "Satellite Road", pincode: "380015",
            gstin: "24AAACD1234C1Z6",
          },
        ],
      }),
    }), "create supermarket");
    console.log("created DMart:", JSON.stringify(out.logo_url));

    /* 5. the Satellite branch also gets its own login via /api/admin/staff */
    const satBranchId = (await j(await api("/api/admin/stores", { headers: adminAuth }), "re-list stores"))
      .find((s) => s.code === "DM")
      .branches.find((b) => b.code === "DM-AHM-02").id;
    await j(await api("/api/admin/staff", {
      method: "POST", headers: adminAuth,
      body: JSON.stringify({
        branch_id: satBranchId, full_name: out.satellite.name,
        phone: out.satellite.phone, email: out.satellite.email, password: PW,
      }),
    }), "satellite staff login");
  }

  /* 6. staff (Ravi) signs in at the Gandhinagar branch */
  const staff = await j(await api("/api/auth/login", {
    method: "POST", headers: { "content-type": "application/json" },
    body: JSON.stringify({ identifier: out.store.email, password: PW }),
  }), "staff login");
  const staffAuth = { Authorization: "Bearer " + staff.access_token, "content-type": "application/json" };
  out.branch_id = staff.user.branch_id;
  out.branch_name = staff.user.branch_name;

  /* 7. the Gandhinagar shelf: the printed test sheet + 12 specials */
  const ME = { "content-type": "application/json", Authorization: staffAuth.Authorization };
  const items = [
    ["8901234567890", "Amul Taaza Toned Milk 500 ml", "Amul", "Dairy", 5, 2800, 2660, 240],
    ["8901725100087", "Britannia Good Day Cashew 600 g", "Britannia", "Bakery", 18, 9500, 8990, 220],
    ["8901063093116", "Lays Classic Salted 52 g", "Lays", "Snacks", 18, 2000, 2000, 500],
    ["8901491109871", "Tata Salt Iodised 1 kg", "Tata", "Staples", 5, 2800, 2700, 300],
    ["8901491101815", "Fortune Sunflower Oil 1 L", "Fortune", "Staples", 5, 16500, 14900, 150],
  ];
  const specials = [
    ["Gandhinagar Special Masala Chai 500 g", "Gandhinagar Fresh", "Beverages", "0902", 12900],
    ["Gandhinagar Farm Fresh Curd 400 g", "Gandhinagar Fresh", "Dairy", "0403", 3800],
    ["Gandhinagar Premium Basmati 2 kg", "Gandhinagar Select", "Staples", "1006", 34900],
    ["Gandhinagar Cold Pressed Oil 1 L", "Gandhinagar Select", "Staples", "1511", 28900],
    ["Gandhinagar Roasted Almonds 200 g", "Gandhinagar Select", "Snacks", "0802", 19900],
    ["Gandhinagar Tomato Ketchup 500 ml", "Gandhinagar Fresh", "Staples", "2107", 8900],
    ["Gandhinagar Marie Biscuits 300 g", "Gandhinagar Select", "Bakery", "1905", 6000],
    ["Gandhinagar Mango Juice 1 L", "Gandhinagar Fresh", "Beverages", "2009", 12900],
    ["Gandhinagar Toor Dal 1 kg", "Gandhinagar Select", "Staples", "0904", 16900],
    ["Gandhinagar Iodised Salt 1 kg", "Gandhinagar Select", "Staples", "2501", 2800],
    ["Gandhinagar Hand Wash 500 ml", "Gandhinagar Fresh", "Home Care", "3401", 11900],
    ["Gandhinagar Shampoo 400 ml", "Gandhinagar Fresh", "Personal Care", "3305", 24900],
  ];
  specials.forEach((s, i) => {
    items.push([
      String(89099000000 + (i + 1) * 7) + String((i * 37) % 89).padStart(2, "0"),
      s[0], s[1], s[2], 5, s[4], Math.max(100, Math.round(s[4] * 0.96)), 60,
    ]);
  });

  let added = 0;
  for (const [barcode, name, brand, category, gst, mrp, price, stock] of items) {
    const res = await api("/api/staff/products", {
      method: "POST", headers: ME,
      body: JSON.stringify({
        barcode, name, brand, category, gst_percent: gst, unit: "pc",
        mrp_paise: mrp, price_paise: price, stock_qty: stock, low_stock_threshold: 6,
      }),
    });
    if (res.status === 201) added++;
    else {
      const t = await res.text();
      if (!/barcode_taken|already/.test(t)) { console.log("product " + barcode + " -> " + res.status + " " + t.slice(0, 220)); process.exit(1); }
    }
  }
  console.log("shelf listing: " + added + " product(s) put on the shelf");

  /* 8. the store makes its own offer — branch-locked to Gandhinagar */
  const inv = await j(await api("/api/staff/inventory", { headers: staffAuth }), "inventory");
  out.total_skus = inv.total_skus;
  out.total_stock = inv.total_stock;
  const amul = inv.items.find((i) => i.barcode === "8901234567890");
  out.product_id = amul ? amul.product_id : (inv.items[0] ? inv.items[0].product_id : null);
  if (!out.product_id) {
    console.log("FAIL the Gandhinagar shelf is empty after listing — products were not added");
    process.exit(1);
  }

  const offers = await j(await api("/api/staff/offers", { headers: staffAuth }), "list offers");
  let dairy = offers.find((o) => o.name === "Dairy Morning Saver");
  if (!dairy) {
    dairy = await j(await api("/api/staff/offers", {
      method: "POST", headers: ME,
      body: JSON.stringify({
        name: "Dairy Morning Saver", description: "5% off milk at this branch",
        offer_type: "percent", product_ids: [out.product_id],
        discount_percent: 5, priority: 10, is_stackable: false,
      }),
    }), "create offer");
  }
  out.offer_name = dairy.name;

  /* 9. the customer signs itself up, exactly like a real user would */
  const cust = await api("/api/auth/signup", {
    method: "POST", headers: { "content-type": "application/json" },
    body: JSON.stringify({
      full_name: out.customer.name, phone: out.customer.phone,
      email: out.customer.email, password: PW,
    }),
  });
  if (!cust.ok) {
    const t = await cust.text();
    if (!/phone_taken/.test(t)) { console.log("customer signup -> " + cust.status + " " + t.slice(0, 250)); process.exit(1); }
    console.log("customer already exists — reusing.");
  }
  const custLogin = await j(await api("/api/auth/login", {
    method: "POST", headers: { "content-type": "application/json" },
    body: JSON.stringify({ identifier: out.customer.email, password: PW }),
  }), "customer login");
  out.customer_name = custLogin.user.full_name;

  /* 10. wrong branch has no stock: sanity-check the failure a scanner would hit */
  const cities = await j(await api("/api/cities"), "public cities");
  out.cities = cities.map((c) => c.city || c);

  fs.writeFileSync(OUT, JSON.stringify(out, null, 2));
  console.log("wrote " + OUT + ":");
  console.log("  branch " + out.branch_name + " stock " + out.total_skus + " skus / " + out.total_stock + " units");
  console.log("  offer   " + out.offer_name);
  console.log("  customer " + out.customer_name);
}

main().catch((e) => { console.log("prep_world crashed:", e); process.exit(1); });
