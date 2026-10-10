from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.catalog import Branch, BranchProduct, Product

OUT = Path(__file__).resolve().parents[1] / "web" / "barcodes.html"

CSS = """
*{box-sizing:border-box}
body{margin:0;font-family:"Segoe UI",system-ui,sans-serif;background:#f6f4fb;color:#1a1030}
header{padding:28px 24px;background:linear-gradient(135deg,#2a1160,#5b21b6 55%,#a21caf);color:#fff}
header h1{margin:0 0 6px;font-size:24px}
header p{margin:0;opacity:.9;font-size:14px}
.toolbar{display:flex;gap:10px;flex-wrap:wrap;padding:16px 24px;background:#fff;border-bottom:1px solid #e6e0f5}
.toolbar button{padding:10px 18px;border-radius:999px;border:0;background:#5b21b6;color:#fff;font-weight:600;cursor:pointer}
.toolbar button.alt{background:#e9e2ff;color:#3b1d78}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:14px;padding:24px}
.card{background:#fff;border:1px solid #e6e0f5;border-radius:16px;padding:14px;text-align:center;break-inside:avoid}
.card h3{margin:0 0 2px;font-size:14px}
.card .brand{font-size:11px;color:#7a7290;text-transform:uppercase;letter-spacing:.08em}
.card .price{margin:6px 0 0;font-weight:700;color:#5b21b6}
.card img{width:100%;margin-top:8px}
.card .code{font-family:ui-monospace,monospace;font-size:11px;color:#6b6191}
footer{padding:20px 24px;color:#6b6191;font-size:13px}
@media print{
 header{background:#5b21b6 !important;-webkit-print-color-adjust:exact;print-color-adjust:exact}
 .toolbar{display:none}
 .card{box-shadow:none;border-color:#ccc}
 body{background:#fff}
}
"""


def main() -> None:
    db = SessionLocal()
    try:
        branch = db.scalars(select(Branch).order_by(Branch.name)).first()
        rows = db.execute(
            select(BranchProduct, Product)
            .join(Product, BranchProduct.product_id == Product.id)
            .where(BranchProduct.branch_id == branch.id)
            .order_by(Product.name)
        ).all()
    finally:
        db.close()

    cards = []
    for bp, p in rows:
        barcode = p.barcode
        url = "https://api.qrserver.com/v1/create-barcode/?type=code128&scale=3&text=" + barcode
        cards.append(
            f'<div class="card"><h3>{html.escape(p.name)}</h3>'
            f'<div class="brand">{html.escape(p.brand)} &middot; {html.escape(p.category)}</div>'
            f'<img src="{url}" alt="{html.escape(barcode)}">'
            f'<div class="code">{html.escape(barcode)}</div>'
            f'<div class="price">{html.escape(str(bp.price_paise))} paise = Rs.{bp.price_paise / 100:.2f}</div></div>'
        )

    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Scan2Go test barcodes</title><style>{CSS}</style></head>
<body>
<header>
  <h1>Scan2Go test barcodes</h1>
  <p>{len(cards)} products from {html.escape(branch.name)} &middot; generated {datetime.now().strftime('%d %b %Y')}</p>
</header>
<div class="toolbar">
  <button onclick="window.print()">Print this sheet</button>
  <button class="alt" onclick="location.href='/'">Open the customer app</button>
</div>
<div class="grid">{''.join(cards)}</div>
<footer>
  Cut, fold or just prop these in front of the phone camera and scan.
  Prices shown are the branch price in paise, exactly as the server charges.
</footer>
</body></html>"""

    OUT.write_text(doc, encoding="utf-8")
    print(f"wrote {OUT} with {len(cards)} barcodes")


if __name__ == "__main__":
    main()