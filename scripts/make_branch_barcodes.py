"""Generate the DMart Gandhinagar test barcode sheet and save it to the H: drive.

Every barcode on this sheet is stocked at DMart Gandhinagar (DM-AHM-01) ONLY.
Scanning one of them at any other location is refused by the server.
"""
from __future__ import annotations

import html
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.catalog import Branch, BranchProduct, Product, Store

BRANCH_CODE = "DM-AHM-01"
DEMO_BATCH = "GHN-1"
OUT_DIR = Path("H:/")
OUT_HTML = OUT_DIR / "DMart-Gandhinagar-barcodes.html"
OUT_DATA = OUT_DIR / "DMart-Gandhinagar-barcodes.csv"

CSS = """
*{box-sizing:border-box}
body{margin:0;font-family:"Segoe UI",system-ui,-apple-system,sans-serif;background:#F4F1EC;color:#14181F}
header{padding:26px 24px;background:linear-gradient(120deg,#E23744,#8C1119);color:#fff}
header h1{margin:0 0 6px;font-size:24px;letter-spacing:-.02em}
header p{margin:0;opacity:.94;font-size:14px}
.badge-row{display:flex;gap:8px;flex-wrap:wrap;margin-top:14px}
.badge{background:rgba(255,255,255,.18);border:1px solid rgba(255,255,255,.35);border-radius:999px;padding:6px 12px;font-size:12px;font-weight:700}
.toolbar{display:flex;gap:10px;flex-wrap:wrap;padding:14px 24px;background:#fff;border-bottom:1px solid #E5E0D8}
.toolbar button{padding:10px 18px;border-radius:999px;border:0;background:#14181F;color:#fff;font-weight:600;cursor:pointer}
.toolbar button.alt{background:#EDE9E2;color:#2B323D}
.warn{margin:16px 24px 0;padding:12px 16px;border-radius:12px;background:#FFF6DF;border:1px solid rgba(242,169,0,.5);color:#8A5F00;font-size:13px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:12px;padding:18px 24px}
.card{background:#fff;border:1px solid #E5E0D8;border-radius:14px;padding:12px;text-align:center;break-inside:avoid}
.card h3{margin:0 0 2px;font-size:13px;line-height:1.25}
.card .brand{font-size:10.5px;color:#7B8494;text-transform:uppercase;letter-spacing:.08em}
.card img{width:100%;margin-top:6px}
.card .code{font-family:ui-monospace,Consolas,monospace;font-size:10.5px;color:#55606F;font-weight:600}
.card .price{margin-top:4px;font-weight:700;color:#A71D3A}
footer{padding:20px 24px;color:#7B8494;font-size:13px}
@media print{header{background:#E23744 !important;-webkit-print-color-adjust:exact;print-color-adjust:exact}.toolbar{display:none}.warn{background:#fff6df !important;-webkit-print-color-adjust:exact;print-color-adjust:exact}.card{box-shadow:none}}
"""


def main() -> None:
    db = SessionLocal()
    try:
        branch = db.scalars(select(Branch).where(Branch.code == BRANCH_CODE)).first()
        if branch is None:
            raise SystemExit(f"Branch {BRANCH_CODE} is not seeded. Run the seed first.")
        store = db.get(Store, branch.store_id)
        rows = db.execute(
            select(BranchProduct, Product)
            .join(Product, BranchProduct.product_id == Product.id)
            .where(
                BranchProduct.branch_id == branch.id,
                BranchProduct.batch_no == DEMO_BATCH,  # branch locked demo items only
            )
            .order_by(Product.name)
        ).all()
    finally:
        db.close()

    cards, csv_lines = [], ["name,brand,barcode,price_rupees,gst_percent,branch_code"]
    for bp, p in rows:
        url = "https://api.qrserver.com/v1/create-barcode/?type=code128&scale=3&text=" + p.barcode
        cards.append(
            f'<div class="card"><h3>{html.escape(p.name)}</h3>'
            f'<div class="brand">{html.escape(p.brand)} &middot; {html.escape(p.category)}</div>'
            f'<img src="{url}" alt="{html.escape(p.barcode)}">'
            f'<div class="code">{html.escape(p.barcode)}</div>'
            f'<div class="price">Rs.{bp.price_paise / 100:.2f}</div></div>'
        )
        csv_lines.append(
            f'"{p.name}","{p.brand}",{p.barcode},{bp.price_paise / 100:.2f},{p.gst_percent},{BRANCH_CODE}'
        )

    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>DMart Gandhinagar test barcodes</title><style>{CSS}</style></head>
<body>
<header>
  <h1>DMart &middot; Gandhinagar</h1>
  <p>{html.escape(branch.address)}, {html.escape(branch.city)} {html.escape(branch.pincode)} &middot;
     {len(rows)} products &middot; generated {datetime.now().strftime('%d %b %Y')}</p>
  <div class="badge-row">
    <span class="badge">branch code {html.escape(branch.code)}</span>
    <span class="badge">GSTIN {html.escape(branch.gstin)}</span>
    <span class="badge">scanner test only</span>
  </div>
</header>
<div class="toolbar">
  <button onclick="window.print()">Print this sheet</button>
  <button class="alt" onclick="location.href='/staff.html'">Store console</button>
  <button class="alt" onclick="location.href='/'">Customer app</button>
</div>
<div class="warn">
  These barcodes are stocked at <b>{html.escape(branch.name)}</b> only. Pick this location in the
  app before scanning. Scanning any of them from another DMart or any other store is refused.
</div>
<div class="grid">{''.join(cards)}</div>
<footer>
  Prices are the live branch prices in rupees. The CSV next to this file has the same list for
  automated tests.
</footer>
</body></html>"""

    OUT_HTML.write_text(doc, encoding="utf-8")
    OUT_DATA.write_text("\n".join(csv_lines) + "\n", encoding="utf-8")
    print(f"wrote {OUT_HTML} ({len(rows)} barcodes)")
    print(f"wrote {OUT_DATA}")


if __name__ == "__main__":
    main()