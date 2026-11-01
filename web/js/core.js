/* Scan2Go shared runtime: api client, session, icons, 3D fx, toasts. */
(function () {
  "use strict";

  const S = {};

  /* ------------------------------------------------------------- storage */
  S.KEYS = { access: "s2g.access", refresh: "s2g.refresh", user: "s2g.user", branch: "s2g.branch" };

  S.session = {
    get access() { return localStorage.getItem(S.KEYS.access) || ""; },
    get refresh() { return localStorage.getItem(S.KEYS.refresh) || ""; },
    get user() {
      try { return JSON.parse(localStorage.getItem(S.KEYS.user) || "null"); } catch (e) { return null; }
    },
    get branch() {
      try { return JSON.parse(localStorage.getItem(S.KEYS.branch) || "null"); } catch (e) { return null; }
    },
    set branch(v) {
      if (v) localStorage.setItem(S.KEYS.branch, JSON.stringify(v));
      else localStorage.removeItem(S.KEYS.branch);
    },
    save(tokens) {
      localStorage.setItem(S.KEYS.access, tokens.access_token);
      localStorage.setItem(S.KEYS.refresh, tokens.refresh_token);
      localStorage.setItem(S.KEYS.user, JSON.stringify(tokens.user));
    },
    clear() {
      localStorage.removeItem(S.KEYS.access);
      localStorage.removeItem(S.KEYS.refresh);
      localStorage.removeItem(S.KEYS.user);
    },
  };

  /* ----------------------------------------------------------------- dom */
  S.$ = (sel, root) => (root || document).querySelector(sel);
  S.$$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  S.el = function (tag, attrs, children) {
    const node = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach((k) => {
        const v = attrs[k];
        if (v === null || v === undefined || v === false) return;
        if (k === "class") node.className = v;
        else if (k === "html") node.innerHTML = v;
        else if (k === "text") node.textContent = v;
        else if (k === "style" && typeof v === "object") {
          Object.keys(v).forEach((prop) => {
            // custom properties need setProperty; Object.assign drops them
            if (prop.slice(0, 2) === "--") node.style.setProperty(prop, v[prop]);
            else node.style[prop] = v[prop];
          });
        }
        else if (k.slice(0, 2) === "on" && typeof v === "function") node.addEventListener(k.slice(2), v);
        else if (k === "dataset") Object.assign(node.dataset, v);
        else node.setAttribute(k, v === true ? "" : v);
      });
    }
    (Array.isArray(children) ? children : children ? [children] : []).forEach((c) => {
      if (c === null || c === undefined || c === false) return;
      node.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
    });
    return node;
  };

  S.clear = (node) => { while (node && node.firstChild) node.removeChild(node.firstChild); return node; };

  /* ----------------------------------------------------------------- api */
  class ApiError extends Error {
    constructor(payload, status) {
      super((payload && payload.message) || "Request failed");
      this.code = (payload && payload.code) || "error";
      this.status = status;
      this.payload = payload;
    }
  }
  S.ApiError = ApiError;

  async function raw(path, opts) {
    const o = opts || {};
    const headers = Object.assign({ Accept: "application/json" }, o.headers || {});
    if (o.body !== undefined && typeof o.body !== "string") {
      headers["Content-Type"] = "application/json";
      o.body = JSON.stringify(o.body);
    }
    if (S.session.access) headers["Authorization"] = "Bearer " + S.session.access;
    if (S.session.branch && S.session.branch.id && path.indexOf("/api/cart") === 0 && !headers["X-Branch-Id"]) {
      headers["X-Branch-Id"] = S.session.branch.id;
    }

    let res;
    try {
      res = await fetch(path, Object.assign({}, o, { headers }));
    } catch (netErr) {
      throw new ApiError({ code: "network", message: "No connection. Check your network and try again." }, 0);
    }

    if (res.status === 204) return null;

    const isJson = (res.headers.get("content-type") || "").includes("json");
    const data = isJson ? await res.json().catch(() => null) : null;

    if (!res.ok) {
      throw new ApiError((data && data.error) || { code: "http_" + res.status, message: res.statusText }, res.status);
    }
    return data;
  }

  let refreshing = null;
  async function refreshSession() {
    if (refreshing) return refreshing;
    const rt = S.session.refresh;
    if (!rt) return null;
    refreshing = raw("/api/auth/refresh", { method: "POST", body: { refresh_token: rt } })
      .then((tokens) => {
        S.session.save(tokens);
        return tokens;
      })
      .catch(() => {
        S.session.clear();
        return null;
      })
      .finally(() => { refreshing = null; });
    return refreshing;
  }

  S.api = async function (path, opts) {
    const o = opts || {};
    try {
      return await raw(path, o);
    } catch (err) {
      if (err.status === 401 && S.session.refresh && !(o && o._retried)) {
        const ok = await refreshSession();
        if (ok) return raw(path, Object.assign({}, o, { _retried: true }));
        S.session.clear();
        window.dispatchEvent(new CustomEvent("s2g:signed-out"));
      }
      throw err;
    }
  };

  S.get = (p) => S.api(p);
  S.post = (p, b) => S.api(p, { method: "POST", body: b === undefined ? {} : b });
  S.put = (p, b) => S.api(p, { method: "PUT", body: b || {} });
  S.patch = (p, b) => S.api(p, { method: "PATCH", body: b || {} });
  S.del = (p) => S.api(p, { method: "DELETE" });

  /* -------------------------------------------------------------- format */
  S.money = function (paise) {
    const n = Number(paise || 0) / 100;
    return n.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  };
  S.rupee = function (paise) { return "₹" + S.money(paise); };
  S.date = function (iso, withTime) {
    if (!iso) return "";
    const d = new Date(iso.endsWith("Z") ? iso : iso + "Z");
    const opts = { day: "2-digit", month: "short", year: "numeric" };
    if (withTime) { opts.hour = "2-digit"; opts.minute = "2-digit"; }
    return d.toLocaleString("en-IN", opts);
  };
  S.timeLeft = function (iso) {
    const d = new Date(iso.endsWith("Z") ? iso : iso + "Z").getTime() - Date.now();
    if (d <= 0) return "expired";
    const s = Math.floor(d / 1000);
    const m = Math.floor(s / 60);
    return m + "m " + String(s % 60).padStart(2, "0") + "s";
  };

  /* ---------------------------------------------------------------- icons */
  const P = (d, extra) =>
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" ' +
    (extra || "") + '>' + d + "</svg>";

  S.ICONS = {
    scan: P('<path d="M3 7V5a2 2 0 0 1 2-2h2"/><path d="M17 3h2a2 2 0 0 1 2 2v2"/><path d="M21 17v2a2 2 0 0 1-2 2h-2"/><path d="M7 21H5a2 2 0 0 1-2-2v-2"/><path d="M3 12h18"/>'),
    cart: P('<circle cx="9" cy="20" r="1.4"/><circle cx="18" cy="20" r="1.4"/><path d="M2 3h2.2l2.3 12.2a2 2 0 0 0 2 1.6h8.6a2 2 0 0 0 2-1.6L21 8H6"/>'),
    plus: P('<path d="M12 5v14M5 12h14"/>'),
    minus: P('<path d="M5 12h14"/>'),
    trash: P('<path d="M4 7h16M10 11v6M14 11v6"/><path d="M6 7l1 13a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-13"/><path d="M9 7V5a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v2"/>'),
    check: P('<path d="M20 6L9 17l-5-5"/>'),
    checkCircle: P('<circle cx="12" cy="12" r="9"/><path d="M8.5 12.5l2.5 2.5 4.5-5"/>'),
    x: P('<path d="M18 6L6 18M6 6l12 12"/>'),
    alert: P('<path d="M12 9v5"/><path d="M12 17.5v.01"/><path d="M10.3 3.9L2.6 17.2A2 2 0 0 0 4.3 20h15.4a2 2 0 0 0 1.7-2.8L13.7 3.9a2 2 0 0 0-3.4 0z"/>'),
    info: P('<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8v.01"/>'),
    arrowRight: P('<path d="M5 12h14M13 6l6 6-6 6"/>'),
    arrowLeft: P('<path d="M19 12H5M11 18l-6-6 6-6"/>'),
    chevronDown: P('<path d="M6 9l6 6 6-6"/>'),
    store: P('<path d="M3 9l1.5-5h15L21 9"/><path d="M4 9v11h16V9"/><path d="M3 9a3 3 0 0 0 6 0 3 3 0 0 0 6 0 3 3 0 0 0 6 0"/>'),
    pin: P('<path d="M12 21s7-5.7 7-11a7 7 0 1 0-14 0c0 5.3 7 11 7 11z"/><circle cx="12" cy="10" r="2.6"/>'),
    card: P('<rect x="2.5" y="5" width="19" height="14" rx="3"/><path d="M2.5 10h19"/>'),
    cash: P('<rect x="2" y="6" width="20" height="12" rx="2.5"/><circle cx="12" cy="12" r="2.8"/>'),
    qr: P('<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><path d="M14 14h3v3h-3zM19 14h2M14 19h3M19 19h2"/>'),
    receipt: P('<path d="M5 3v18l2.2-1.4L9.4 21l2.2-1.4L13.8 21l2.2-1.4L18.2 21 19 19.6V3z"/><path d="M8.5 8h7M8.5 12h7M8.5 16h4"/>'),
    shield: P('<path d="M12 3l7.5 3v5.5c0 4.6-3.1 8.4-7.5 9.5-4.4-1.1-7.5-4.9-7.5-9.5V6z"/><path d="M9 12l2 2 4-4"/>'),
    bolt: P('<path d="M13 2L4.5 13.5H11l-1 8.5 8.5-11.5H12z"/>'),
    clock: P('<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.2 2"/>'),
    logout: P('<path d="M14 4H7a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h7"/><path d="M17 8l4 4-4 4M21 12H10"/>'),
    user: P('<circle cx="12" cy="8" r="4"/><path d="M4 20c1.6-3.6 4.4-5.4 8-5.4s6.4 1.8 8 5.4"/>'),
    lock: P('<rect x="4.5" y="10" width="15" height="10" rx="3"/><path d="M8 10V7.5a4 4 0 0 1 8 0V10"/>'),
    box: P('<path d="M3 8l9-5 9 5v8l-9 5-9-5z"/><path d="M3 8l9 5 9-5M12 13v8"/>'),
    chart: P('<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>'),
    users: P('<circle cx="9" cy="8" r="3.4"/><path d="M2.5 20c1.3-3.2 3.7-4.8 6.5-4.8s5.2 1.6 6.5 4.8"/><path d="M16.5 5.2a3.4 3.4 0 0 1 0 6.6M18 20c-.4-2-1.4-3.5-2.8-4.4"/>'),
    tag: P('<path d="M12.6 3H20a1 1 0 0 1 1 1v7.4a2 2 0 0 1-.6 1.4l-8 8a2 2 0 0 1-2.8 0l-6.6-6.6a2 2 0 0 1 0-2.8l8-8a2 2 0 0 1 1.4-.6z"/><circle cx="16.5" cy="7.5" r="1.3"/>'),
    refresh: P('<path d="M20 12a8 8 0 1 1-2.6-5.9"/><path d="M20 4v5h-5"/>'),
    eye: P('<path d="M2 12s3.6-6.4 10-6.4S22 12 22 12s-3.6 6.4-10 6.4S2 12 2 12z"/><circle cx="12" cy="12" r="2.7"/>'),
    eyeOff: P('<path d="M10.6 5.7A11 11 0 0 1 12 5.6c6.4 0 10 6.4 10 6.4a17.6 17.6 0 0 1-2.4 3.1M7.6 7.6C4.4 9.2 2 12 2 12s3.6 6.4 10 6.4a11 11 0 0 0 3.3-.5"/><path d="M9.9 9.9a2.9 2.9 0 1 0 4.2 4.2"/><path d="M3 3l18 18"/>'),
    camera: P('<path d="M4 8.5h3l1.6-2.2h6.8L17 8.5h3a1.5 1.5 0 0 1 1.5 1.5v8A1.5 1.5 0 0 1 20 19.5H4A1.5 1.5 0 0 1 2.5 18v-8A1.5 1.5 0 0 1 4 8.5z"/><circle cx="12" cy="14" r="3.6"/>'),
    keyboard: P('<rect x="2" y="6" width="20" height="12" rx="2.5"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M8 14h8"/>'),
    download: P('<path d="M12 3v12M7.5 10.5L12 15l4.5-4.5"/><path d="M4 20h16"/>'),
    history: P('<path d="M3.5 12a8.5 8.5 0 1 0 2.6-6.1"/><path d="M3 4v5h5"/><path d="M12 7.5V12l3 2"/>'),
    search: P('<circle cx="11" cy="11" r="7"/><path d="M20 20l-3.5-3.5"/>'),
    power: P('<path d="M12 3v9"/><path d="M6.8 6.2a8 8 0 1 0 10.4 0"/>'),
    copy: P('<rect x="9" y="9" width="12" height="12" rx="2.5"/><path d="M15 5.5A2.5 2.5 0 0 0 12.5 3H5.5A2.5 2.5 0 0 0 3 5.5v7A2.5 2.5 0 0 0 5.5 15"/>'),
    send: P('<path d="M21 3L10.5 13.5M21 3l-6.8 18-3.7-7.5L3 9.8z"/>'),
    star: '<svg viewBox="0 0 24 24" fill="currentColor" stroke="none"><path d="M12 2.6l2.9 5.9 6.5.95-4.7 4.6 1.1 6.45L12 17.45 6.2 20.5l1.1-6.45-4.7-4.6 6.5-.95z"/></svg>',
    starO: P('<path d="M12 3.5l2.7 5.5 6 .9-4.35 4.25L17.4 20 12 17.15 6.6 20l1.05-5.9L3.3 9.9l6-.9z"/>'),
    chevronLeft: P('<path d="M15 6l-6 6 6 6"/>'),
    location: P('<path d="M12 21s7-5.7 7-11a7 7 0 1 0-14 0c0 5.3 7 11 7 11z"/><circle cx="12" cy="10" r="2.6"/>'),
    building: P('<path d="M4 21V6l7-3v18M11 21V9l8 3v9"/><path d="M2 21h20"/><path d="M7 9v.01M7 13v.01M7 17v.01M15 13v.01M15 17v.01"/>'),
    smile: P('<circle cx="12" cy="12" r="9"/><path d="M8.5 14.5c.9 1.2 2.1 1.8 3.5 1.8s2.6-.6 3.5-1.8"/><path d="M9 9.5v.01M15 9.5v.01"/>'),
  };

  S.emblem = function (store, cls) {
    const id = "em" + Math.random().toString(36).slice(2, 8);
    const accent = (store && store.accent) || "#FF5A1F";
    const deep = (store && store.ink) || "#14181F";
    const mark = (store && store.logo_text) || String((store && store.name) || "?").slice(0, 2).toUpperCase();
    const logo = (store && store.logo_url) || "";
    const body = EMBLEMS[(store && store.emblem) || "lens"] || EMBLEMS.lens;
    /* brand-tile always comes along: it carries the plate, the gradient and the
       artwork sizing. cls only adds size/shape variants on top of it. */
    const tile = cls ? "brand-tile " + cls : "brand-tile";

    if (logo) {
      return (
        '<span class="' + tile + ' has-logo">' +
        '<img class="tile-logo" src="' + logo + '" alt="' +
        String((store && store.name) || "").replace(/[<>&"]/g, "") + '" loading="lazy" />' +
        "</span>"
      );
    }

    return (
      '<span class="' + tile + '" style="--bc:' + accent + ';--bi:' + deep + '">' +
      '<svg viewBox="0 0 64 64" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">' +
      '<defs>' +
      '<linearGradient id="' + id + '" x1="0" y1="0" x2="1" y2="1">' +
      '<stop offset="0%" stop-color="' + accent + '"/><stop offset="100%" stop-color="' + deep + '"/></linearGradient>' +
      '<linearGradient id="' + id + 'g" x1="0" y1="0" x2="0" y2="1">' +
      '<stop offset="0%" stop-color="#fff" stop-opacity=".22"/><stop offset="100%" stop-color="#fff" stop-opacity="0"/>' +
      '</linearGradient></defs>' +
      '<rect width="64" height="64" rx="18" fill="url(#' + id + ')"/>' +
      '<rect width="64" height="64" rx="18" fill="url(#' + id + 'g)"/>' +
      '<g transform="translate(32 26) scale(0.72) translate(-24 -24)" fill="none" stroke="#fff" ' +
      'stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" opacity=".5">' + body + "</g>" +
      '<text x="32" y="50" text-anchor="middle" font-family="Space Grotesk, Segoe UI, sans-serif" ' +
      'font-size="24" font-weight="700" fill="#fff" letter-spacing="0.5">' + mark + "</text>" +
      "</svg>" +
      "</span>"
    );
  };

  S.icon = function (name, cls) {
    const svg = S.ICONS[name] || S.ICONS.info;
    return cls ? svg.replace("<svg ", '<svg class="' + cls + '" ') : svg;
  };

  /* ---------------------------------------------------------------- logo */
  /* "Lens": an aperture iris with a scan beam. Built at runtime so every
     supermarket brand can wear its own colour. */
  S.logo = function (opts) {
    const o = opts || {};
    const a = o.accent || "#FF5A1F";
    const b = o.accent2 || "#0E8F8F";
    const plate = o.plate || "#14181F";
    const id = o.id || "lg" + Math.random().toString(36).slice(2, 8);
    const cls = o.cls ? ' class="' + o.cls + '"' : "";
    const spin = o.spin === false ? "" : ' style="transform-origin:50% 50%;animation:irisSpin 14s linear infinite"';
    const beam = o.spin === false ? "" : ' style="animation:beamSweep 3.4s cubic-bezier(.16,1,.3,1) infinite"';

    return (
      '<svg viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg"' + cls + " aria-hidden=\"true\">" +
      "<defs>" +
      '<linearGradient id="' + id + 'a" x1="0" y1="0" x2="1" y2="1">' +
      '<stop offset="0%" stop-color="' + a + '"/><stop offset="100%" stop-color="' + b + '"/></linearGradient>' +
      '<linearGradient id="' + id + 'b" x1="0" y1="0" x2="0" y2="1">' +
      '<stop offset="0%" stop-color="#ffffff"/><stop offset="100%" stop-color="#ffffff" stop-opacity=".82"/></linearGradient>' +
      '<clipPath id="' + id + 'c"><rect x="2" y="2" width="60" height="60" rx="16"/></clipPath>' +
      "</defs>" +
      '<g clip-path="url(#' + id + 'c)">' +
      '<rect x="2" y="2" width="60" height="60" rx="16" fill="' + plate + '"/>' +
      '<circle cx="32" cy="32" r="27" fill="url(#' + id + 'a)" opacity=".16"/>' +
      /* aperture iris: three arcs at different radii, rotated */
      '<g transform="rotate(0 32 32)"' + spin + ">" +
      '<circle cx="32" cy="32" r="20" stroke="url(#' + id + 'a)" stroke-width="3.4" ' +
      'stroke-linecap="round" stroke-dasharray="30 86" opacity=".95"/>' +
      '<circle cx="32" cy="32" r="20" stroke="' + a + '" stroke-width="3.4" ' +
      'stroke-linecap="round" stroke-dasharray="26 100" transform="rotate(120 32 32)" opacity=".7"/>' +
      '<circle cx="32" cy="32" r="20" stroke="' + b + '" stroke-width="3.4" ' +
      'stroke-linecap="round" stroke-dasharray="26 100" transform="rotate(240 32 32)" opacity=".85"/>' +
      "</g>" +
      /* inner lens */
      '<circle cx="32" cy="32" r="12.5" stroke="#ffffff" stroke-width="2.6" opacity=".92"/>' +
      '<circle cx="32" cy="32" r="6.4" fill="url(#' + id + 'a)"/>' +
      /* barcode bars inside the lens */
      '<g stroke="#ffffff" stroke-width="1.5" stroke-linecap="round" opacity=".95">' +
      '<path d="M28 28.4v7.2"/><path d="M30.6 28.4v7.2"/><path d="M33.4 28.4v7.2"/><path d="M36 28.4v7.2"/>' +
      "</g>" +
      /* scan beam sweeping through the plate */
      '<g' + beam + ">" +
      '<rect x="-4" y="30.6" width="72" height="2.8" rx="1.4" fill="url(#' + id + 'b)"/>' +
      '<rect x="-4" y="29.4" width="72" height="5.2" rx="2.6" fill="url(#' + id + 'a)" opacity=".22"/>' +
      "</g>" +
      "</g>" +
      '<rect x="2.6" y="2.6" width="58.8" height="58.8" rx="15.4" stroke="rgba(255,255,255,.28)" stroke-width="1.2"/>' +
      "</svg>"
    );
  };

  S.brandVars = function (store) {
    const accent = (store && store.accent) || "#FF5A1F";
    const ink = (store && store.ink) || "#14181F";
    const root = document.documentElement;
    root.style.setProperty("--brand", accent);
    root.style.setProperty("--brand-ink", "#ffffff");
    root.style.setProperty("--brand-soft", accent + "1f");
  };

  /* -------------------------------------------------------- brand emblem */
  /* Original geometric marks, one silhouette per brand. If a store has a
     logo_url set in the dashboard we use that image instead. */
  const EMBLEMS = {
    basket: '<path d="M6 20h36l-4-12H10z" fill="none" stroke-width="3"/><path d="M14 8c0-3 4-3 4 0M24 8c0-4 6-4 6 0M34 8c0-3 4-3 4 0" fill="none" stroke-width="3"/><path d="M17 20v5M27 20v5M37 20v5" stroke-width="3"/>',
    sun: '<circle cx="24" cy="24" r="9" fill="none" stroke-width="3"/><path d="M24 4v6M24 38v6M4 24h6M38 24h6M10 10l4 4M34 34l4 4M38 10l-4 4M14 34l-4 4" stroke-width="3"/>',
    pin: '<path d="M24 44s14-14 14-23a14 14 0 1 0-28 0c0 9 14 23 14 23z" fill="none" stroke-width="3"/><circle cx="24" cy="20" r="5" fill="none" stroke-width="3"/>',
    star: '<path d="M24 6l5.4 11.6 12.6 1.6-9.3 8.8 2.4 12.6L24 34.6 12.9 40.6l2.4-12.6L6 19.2l12.6-1.6z" fill="none" stroke-width="3"/>',
    bag: '<path d="M12 18h24l-2 24H14z" fill="none" stroke-width="3"/><path d="M19 18v-4a5 5 0 0 1 10 0v4" fill="none" stroke-width="3"/>',
    leaf: '<path d="M40 8C22 8 10 18 10 32c0 4 1 6 1 6s2-14 14-19c-9 6-11 18-11 18s18 4 25-13c1-4 1-16 1-16z" fill="none" stroke-width="3"/>',
    box: '<path d="M8 17l16-9 16 9v18l-16 9-16-9z" fill="none" stroke-width="3"/><path d="M8 17l16 9 16-9M24 26v18" fill="none" stroke-width="3"/>',
    bolt: '<path d="M27 4L12 27h10l-3 17 15-23H24z" fill="none" stroke-width="3"/>',
    hanger: '<path d="M24 12a4 4 0 0 1 4 4c0 3-4 3-4 6" fill="none" stroke-width="3"/><path d="M24 22L7 38c-2 2 0 5 3 5h28c3 0 5-3 3-5z" fill="none" stroke-width="3"/>',
    cart: '<path d="M8 10h6l5 22h19l5-16H15" fill="none" stroke-width="3"/><circle cx="21" cy="40" r="3" fill="none" stroke-width="3"/><circle cx="36" cy="40" r="3" fill="none" stroke-width="3"/>',
    lotus: '<path d="M24 40c-8 0-14-6-14-13 0-6 5-11 11-12 0-5 1-9 3-9s3 4 3 9c6 1 11 6 11 12 0 7-6 13-14 13z" fill="none" stroke-width="3"/><path d="M10 27c-3-2-4-5-4-8 4 0 7 2 9 5M38 27c3-2 4-5 4-8-4 0-7 2-9 5" fill="none" stroke-width="3"/>',
    wheat: '<path d="M24 44V14" stroke-width="3"/><path d="M24 20c-6-2-8-6-8-10 5 0 8 3 8 7zM24 20c6-2 8-6 8-10-5 0-8 3-8 7zM24 30c-6-2-8-6-8-10 5 0 8 3 8 7zM24 30c6-2 8-6 8-10-5 0-8 3-8 7z" fill="none" stroke-width="3"/>',
    lens: '<circle cx="24" cy="24" r="14" fill="none" stroke-width="3"/><path d="M12 24h24" stroke-width="3"/>',
  };



  /* --------------------------------------------------------------- toasts */
  S.toast = function (message, kind, ms) {
    let host = S.$(".toasts");
    if (!host) {
      host = S.el("div", { class: "toasts" });
      document.body.appendChild(host);
    }
    const type = kind || "info";
    const node = S.el("div", { class: "toast " + type });
    node.innerHTML = S.icon(type === "ok" ? "checkCircle" : type === "err" ? "alert" : "info") +
      "<div class='grow'>" + String(message).replace(/[<>&]/g, (c) => ({ "<": "&lt;", ">": "&gt;", "&": "&amp;" }[c])) + "</div>";
    host.appendChild(node);
    setTimeout(() => {
      node.classList.add("out");
      setTimeout(() => node.remove(), 320);
    }, ms || 3600);
  };

  /* -------------------------------------------------------------- 3d fx */
  S.tilt = function (node, strength) {
    if (!node || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const max = strength == null ? 9 : strength;
    let raf = null;
    const move = (e) => {
      const r = node.getBoundingClientRect();
      const px = (e.clientX - r.left) / r.width - 0.5;
      const py = (e.clientY - r.top) / r.height - 0.5;
      if (raf) cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        node.classList.add("is-tilting");
        node.style.transform =
          "perspective(900px) rotateX(" + (-py * max).toFixed(2) + "deg) rotateY(" +
          (px * max).toFixed(2) + "deg) translateZ(6px) scale(1.012)";
      });
    };
    const leave = () => {
      if (raf) cancelAnimationFrame(raf);
      node.classList.remove("is-tilting");
      node.style.transform = "";
    };
    node.addEventListener("pointermove", move);
    node.addEventListener("pointerleave", leave);
    node.addEventListener("pointercancel", leave);
  };

  S.parallax = function (root) {
    if (!root || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let tx = 0, ty = 0, cx = 0, cy = 0, raf = null;
    const loop = () => {
      cx += (tx - cx) * 0.06;
      cy += (ty - cy) * 0.06;
      root.style.setProperty("--px", cx.toFixed(2) + "px");
      root.style.setProperty("--py", cy.toFixed(2) + "px");
      if (Math.abs(tx - cx) > 0.001 || Math.abs(ty - cy) > 0.001) raf = requestAnimationFrame(loop);
    };
    window.addEventListener("pointermove", (e) => {
      tx = (e.clientX / window.innerWidth - 0.5) * 46;
      ty = (e.clientY / window.innerHeight - 0.5) * 46;
      if (!raf) raf = requestAnimationFrame(loop);
    }, { passive: true });
  };

  S.ripple = function (root, selector) {
    (root || document).addEventListener("pointerdown", (e) => {
      const btn = e.target.closest(selector || ".btn, .icon-btn");
      if (!btn) return;
      const r = btn.getBoundingClientRect();
      const size = Math.max(r.width, r.height);
      const dot = S.el("span", {
        class: "ripple",
        style: {
          width: size + "px", height: size + "px",
          left: e.clientX - r.left - size / 2 + "px",
          top: e.clientY - r.top - size / 2 + "px",
        },
      });
      btn.appendChild(dot);
      setTimeout(() => dot.remove(), 680);
    });
  };

  /* count-up for money values */
  S.countTo = function (node, from, to, ms, format) {
    const start = performance.now();
    const dur = ms || 620;
    const fmt = format || S.money;
    const step = (t) => {
      const p = Math.min(1, (t - start) / dur);
      const eased = 1 - Math.pow(1 - p, 3);
      node.textContent = fmt(Math.round(from + (to - from) * eased));
      if (p < 1) requestAnimationFrame(step);
    };
    requestAnimationFrame(step);
  };

  /* staggered entrance for a list of nodes */
  S.stagger = function (nodes, step) {
    Array.from(nodes).forEach((n, i) => {
      n.style.animationDelay = (i * (step || 55)) + "ms";
      n.classList.add("enter");
    });
  };

  S.haptics = function (ms) {
    if (navigator.vibrate) { try { navigator.vibrate(ms || 12); } catch (e) {} }
  };

  /* ------------------------------------------------------------ passwords */
  /* Phones type passwords blind: one tap must reveal what was typed. Wraps
     each password input in .pw-wrap and floats an eye button inside it, so it
     lines up whatever sits around the field (labels, hints, console gates). */
  S.wirePasswordToggles = function (root) {
    root = root || document;
    root.querySelectorAll("input[type=password]").forEach((inp) => {
      const field = inp.closest(".field") || inp.parentElement;
      if (!field || inp.dataset.eye === "1") return;
      inp.dataset.eye = "1";

      const wrap = S.el("div", { class: "pw-wrap" });
      inp.parentNode.insertBefore(wrap, inp);
      wrap.appendChild(inp);

      const btn = S.el("button", {
        class: "pw-eye",
        type: "button",
        "aria-label": "Show password",
        "aria-controls": inp.id || "",
      });
      btn.innerHTML = S.icon("eye");
      btn.addEventListener("click", () => {
        const reveal = inp.type === "password";
        inp.type = reveal ? "text" : "password";
        btn.innerHTML = S.icon(reveal ? "eyeOff" : "eye");
        btn.setAttribute("aria-label", reveal ? "Hide password" : "Show password");
      });
      wrap.appendChild(btn);
    });
  };

  /* ------------------------------------------------------------------ pwa */
  /* A stale service worker is worse than no service worker: it pins an old
     build to the phone and every later fix silently fails to arrive. Two
     things stop that dead:
       - updateViaCache:"none" forces the browser to re-download sw.js itself
         instead of trusting whatever the HTTP cache holds;
       - we ask for an update on every load and whenever the tab comes back,
         so a deploy reaches an already-open page within one foregrounding.
     A waiting worker is activated immediately and the page reloads once, so
     the user never sees a half-updated shell. */
  S.registerSW = function () {
    if (!("serviceWorker" in navigator)) return;
    if (location.protocol !== "https:" && location.hostname !== "localhost" && location.hostname !== "127.0.0.1") return;

    let reloading = false;
    // Only reload when a *new* worker takes over an already-controlled page,
    // i.e. an update. On a first-ever visit there is no controller yet, and
    // clients.claim() would otherwise fire this and blank-reload the page the
    // moment it finished loading.
    if (navigator.serviceWorker.controller) {
      navigator.serviceWorker.addEventListener("controllerchange", () => {
        if (reloading) return;
        reloading = true;
        location.reload();
      });
    }

    function apply(reg) {
      if (!reg) return;
      if (reg.waiting) reg.waiting.postMessage({ type: "activate" });
      reg.addEventListener("updatefound", () => {
        const next = reg.installing;
        if (!next) return;
        next.addEventListener("statechange", () => {
          if (next.state === "installed" && navigator.serviceWorker.controller) {
            next.postMessage({ type: "activate" });
          }
        });
      });
    }

    function check() {
      navigator.serviceWorker.register("/sw.js", { updateViaCache: "none" })
        .then(apply)
        .catch(() => {});
    }

    window.addEventListener("load", check);
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "visible") check();
    });
  };

  window.S = S;
})();