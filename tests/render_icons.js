/* Rasterize the new QuickCart mark into the PWA PNG icons (192, 512, maskable). */
const puppeteer = require("puppeteer");
const fs = require("fs");
const path = require("path");

const ICONS = path.join(__dirname, "..", "web", "icons");

function svgMarkup({ size, maskable }) {
  // maskable: full-bleed background, artwork inside the center 78% safe circle
  const inner = maskable
    ? '<g transform="translate(13.2 13.2) scale(0.78)">' + ART + "</g>"
    : ART;
  return (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" width="' + size + '" height="' + size + '">' +
    "<defs>" +
    '<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">' +
    '<stop offset="0" stop-color="#FF8A4C"/><stop offset="1" stop-color="#FF4D0F"/></linearGradient>' +
    '<clipPath id="clip"><circle cx="58" cy="56" r="23"/></clipPath>' +
    "</defs>" +
    '<rect width="120" height="120" rx="' + (maskable ? 0 : 30) + '" fill="url(#bg)"/>' +
    inner +
    "</svg>"
  );
}

const ART =
  '<circle cx="58" cy="56" r="28" fill="none" stroke="#FFFFFF" stroke-width="10"/>' +
  '<g fill="#FFFFFF">' +
  '<rect x="42" y="40" width="3" height="32"/><rect x="48" y="40" width="1.5" height="32"/>' +
  '<rect x="52" y="40" width="4" height="32"/><rect x="59" y="40" width="2" height="32"/>' +
  '<rect x="64" y="40" width="1.5" height="32"/><rect x="68" y="40" width="3.5" height="32"/></g>' +
  '<g clip-path="url(#clip)"><path d="M36 56 H80" stroke="#2DD4BF" stroke-width="2.5" stroke-linecap="round"/></g>' +
  '<path d="M76 74 L96 94" stroke="#FFFFFF" stroke-width="10" stroke-linecap="round"/>';

(async () => {
  const browser = await puppeteer.launch({ headless: "new", args: ["--no-sandbox"] });
  const targets = [
    { file: "icon-192.png", size: 192, maskable: false },
    { file: "icon-512.png", size: 512, maskable: false },
    { file: "icon-maskable.png", size: 512, maskable: true },
  ];
  for (const t of targets) {
    const page = await browser.newPage();
    await page.setViewport({ width: t.size, height: t.size, deviceScaleFactor: 1 });
    await page.setContent(
      '<body style="margin:0">' + svgMarkup({ size: t.size, maskable: t.maskable }) + "</body>"
    );
    const buf = await page.screenshot({ type: "png" });
    fs.writeFileSync(path.join(ICONS, t.file), buf);
    console.log("wrote", t.file, buf.length, "bytes");
    await page.close();
  }
  await browser.close();
  // touch any old cache-busting query differences: report readback sizes
  for (const t of targets) {
    console.log(t.file, fs.statSync(path.join(ICONS, t.file)).size, "bytes on disk");
  }
})();
