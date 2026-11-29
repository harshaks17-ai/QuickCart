"""Generate a printable barcode sheet, grouped by supermarket, for scanner testing."""
from __future__ import annotations

import html
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models.catalog import Branch, BranchProduct, Product, Store

OUT = Path(__file__).resolve().parents[1] / "web" / "barcodes.html"

CSS = """
*{box-sizing:border-box}
body{margin:0;font-family:"Segoe UI",system-ui,-apple-system,sans-serif;background:#F4F1EC;color:#14181F}
header{padding:26px 24px;background:linear-gradient(120deg,#FF5A1F,#F2A900 60%,#0E8F8F);color:#fff}
header h1{margin:0 0 6px;font-size:24px;letter-spacing:-.02em}
header p{margin:0;opacity:.92;font-size:14px}
.toolbar{display:flex;gap:10px;flex-wrap:wrap;padding:14px 24px;background:#fff;border-bottom:1px solid #E5E0D8}
.toolbar button{padding:10px 18px;border-radius:999px;border:0;background:#14181F;color:#fff;font-weight:600;cursor:pointer}
.toolbar button.alt{background:#EDE9E2;color:#2B323D}
section{padding:18px 24px 4px}
h2{font-size:16px;margin:0 0 4px;display:flex;align-items:center;gap:8px}
h2 .dot{width:10px;height:10px;border-radius:50%}
section p.sub{margin:0 0 12px;color:#7B8494;font-size:13px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:12px}
.card{background:#fff;border:1px solid #E5E0D8;border-radius:14px;padding:12px;text-align:center;break-inside:avoid;box-shadow:0 1px 2px rgba(20,24,31,.05)}
.card h3{margin:0 0 2px;font-size:13px;line-height:1.25}
.card .brand{font-size:10.5px;color:#7B8494;text-transform:uppercase;letter-spacing:.08em}
.card .price{margin:6px 0 0;font-weight:700;color:#C73C0B}
.card img{width:100%;margin-top:6px}
.card .code{font-family:ui-monospace,Consolas,monospace;font-size:10.5px;color:#7B8494}
footer{padding:20px 24px;color:#7B8494;font-size:13px}
@media print{
 header{background:#FF5A1F !important;-webkit-print-color-adjust:exact;print-color-adjust:exact}
 .toolbar{display:none}
 body{background:#fff}
 .card{box-shadow:none}
}
"""


def main() -> None:
    db = SessionLocal()
    try:
        stores = db.scalars(select(Store).order_by(Store.name)).all()
        sections: list[str] = []
        total = 0
        for store in stores:
            rows = db.execute(
                select(BranchProduct, Product, Branch)
                .join(Product, BranchProduct.product_id == Product.id)
                .join(Branch, BranchProduct.branch_id == Branch.id)
                .where(Branch.store_id == store.id)
                .order_by(Product.name)
            ).all()
            first_branch = {}
            for bp, p, b in rows:
                first_branch.setdefault(p.id, b)

            cards = []
            for bp, p, b in rows:
                if first_branch.get(p.id) is not b:
                    continue  # one sheet entry per product
                total += 1
                url = "https://api.qrserver.com/v1/create-barcode/?type=code128&scale=3&text=" + p.barcode
                cards.append(
                    f'<div class="card"><h3>{html.escape(p.name)}</h3>'
                    f'<div class="brand">{html.escape(p.brand)} &middot; {html.escape(p.category)}</div>'
                    f'<img src="{url}" alt="{html.escape(p.barcode)}">'
                    f'<div class="code">{html.escape(p.barcode)}</div>'
                    f'<div class="price">{b.name.split()[0]} &middot; Rs.{bp.price_paise / 100:.2f}</div></div>'
                )

            sections.append(
                f'<section><h2><span class="dot" style="background:{store.accent}"></span>'
                f'{html.escape(store.name)}</h2>'
                f'<p class="sub">{html.escape(store.tagline)} &middot; {len(rows)} barcodes across '
                f'{len(store.branches) if isinstance(store.branches, list) else 0} locations</p>'
                f'<div class="grid">{"".join(cards)}</div></section>'
            )
    finally:
        db.close()

    doc = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Scan2Go test barcodes</title><style>{CSS}</style></head>
<body>
<header>
  <h1>Scan2Go test barcodes</h1>
  <p>{total} barcodes across every seeded supermarket &middot; generated {datetime.now().strftime('%d %b %Y')}</p>
</header>
<div class="toolbar">
  <button onclick="window.print()">Print this sheet</button>
  <button class="alt" onclick="location.href='/'">Open the customer app</button>
  <button class="alt" onclick="location.href='/staff.html'">Store console</button>
</div>
{''.join(sections)}
<footer>
  Each barcode belongs to one supermarket only. Pick that supermarket in the app, then scan
  any of its barcodes. Prices shown are the live branch price.
</footer>
</body></html>"""

    OUT.write_text(doc, encoding="utf-8")
    print(f"wrote {OUT} with {total} barcodes")


if __name__ == "__main__":
    main()