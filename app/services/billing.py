from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.catalog import Branch, Store
from app.models.order import Bill, BillCounter, Order
from app.models.user import User
from app.schemas.shop import GstSlabOut


def format_rupees(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    paise = abs(int(paise))
    return f"{sign}Rs.{paise // 100}.{paise % 100:02d}"


def _store_logo_path(store: Store) -> Path | None:
    """The uploaded logo, or the bundled brand mark — whichever the store has.

    Uploaded logos live under /logos; shipped brand art under /brand-logos
    (web/logos on disk). The bill must carry the supermarket's own mark."""
    url = (getattr(store, "logo_url", None) or "").strip()
    if not url:
        return None
    name = url.split("/")[-1]
    web_dir = Path(__file__).resolve().parents[2] / "web"
    candidates = [settings.logos_dir / name, web_dir / "logos" / name]
    for cand in candidates:
        if cand.exists():
            return cand
    return None


_ONES = ["Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
         "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
         "Seventeen", "Eighteen", "Nineteen"]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _two(n: int) -> str:
    return _ONES[n] if n < 20 else _TENS[n // 10] + (" " + _ONES[n % 10] if n % 10 else "")


def _three(n: int) -> str:
    return (_ONES[n // 100] + " Hundred" + (" " + _two(n % 100) if n % 100 else "")) if n >= 100 else _two(n)


def amount_in_words(paise: int) -> str:
    """Indian numbering: 'Rs. Seven Hundred Forty Four and Paise Forty Five only'."""
    rupees, cents = divmod(abs(int(paise)), 100)
    if rupees == 0:
        words = "Zero"
    else:
        parts = []
        crore, rupees = divmod(rupees, 10_000_000)
        lakh, rupees = divmod(rupees, 100_000)
        thousand, rupees = divmod(rupees, 1_000)
        if crore:
            parts.append(_two(crore) + " Crore")
        if lakh:
            parts.append(_two(lakh) + " Lakh")
        if thousand:
            parts.append(_two(thousand) + " Thousand")
        if rupees:
            parts.append(_three(rupees))
        words = " ".join(parts)
    return f"Rs. {words} and Paise {cents:02d} only"


def next_bill_number(db: Session, branch: Branch) -> str:
    counter = db.get(BillCounter, branch.id, with_for_update=False)
    if counter is None:
        try:
            with db.begin_nested():
                db.add(BillCounter(branch_id=branch.id, seq=1))
                db.flush()
            seq = 1
        except IntegrityError:
            seq = db.execute(
                update(BillCounter)
                .where(BillCounter.branch_id == branch.id)
                .values(seq=BillCounter.seq + 1)
                .returning(BillCounter.seq)
            ).scalar_one()
    else:
        seq = db.execute(
            update(BillCounter)
            .where(BillCounter.branch_id == branch.id)
            .values(seq=BillCounter.seq + 1)
            .returning(BillCounter.seq)
        ).scalar_one()
    return f"{branch.code}-{seq:06d}"


def issue_bill(db: Session, order: Order, branch: Branch) -> Bill:
    existing = db.scalars(select(Bill).where(Bill.order_id == order.id)).first()
    if existing is not None:
        return existing
    bill = Bill(
        bill_no=next_bill_number(db, branch),
        order_id=order.id,
        branch_id=branch.id,
        gstin=branch.gstin,
        issued_at=datetime.utcnow(),
    )
    db.add(bill)
    db.flush()
    return bill


def bill_pdf_path(bill: Bill) -> Path:
    return settings.bills_dir / f"{bill.bill_no}.pdf"


def build_bill_pdf(db: Session, order: Order, bill: Bill, branch: Branch, store: Store, user: User) -> bytes:
    from reportlab.graphics.barcode import createBarcodeDrawing
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_RIGHT
    from reportlab.lib.pagesizes import A5
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        KeepTogether,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    styles = getSampleStyleSheet()
    violet = colors.HexColor("#5B21B6")
    muted = colors.HexColor("#555555")

    title = ParagraphStyle(
        "t", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=13, textColor=violet, spaceAfter=1
    )
    body = ParagraphStyle("b", parent=styles["Normal"], fontSize=8.5, leading=11)
    body_r = ParagraphStyle("br", parent=body, alignment=TA_RIGHT)
    center = ParagraphStyle("c", parent=body, alignment=TA_CENTER)
    small = ParagraphStyle("s", parent=body, fontSize=7.2, leading=9, textColor=muted)
    small_center = ParagraphStyle("sc", parent=small, alignment=TA_CENTER)

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A5,
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=10 * mm,
        bottomMargin=10 * mm,
        title=f"Bill {bill.bill_no}",
        author=store.name,
    )

    flow: list = []
    # the supermarket's own logo: uploaded image or bundled brand mark
    logo_path = _store_logo_path(store)
    if logo_path is not None:
        try:
            from reportlab.platypus import Image as RLImage

            img = RLImage(str(logo_path), width=16 * mm, height=16 * mm)
            img.hAlign = "CENTER"
            flow.append(img)
            flow.append(Spacer(1, 2 * mm))
        except Exception:
            pass
    flow.append(Paragraph(store.name.upper(), title))
    flow.append(Paragraph("TAX INVOICE", center))
    flow.append(Paragraph(f"{branch.name} &middot; {branch.address}, {branch.city} {branch.pincode}", small))
    flow.append(Paragraph(f"GSTIN: {branch.gstin or 'NA'} &middot; Ph: {branch.phone or 'NA'}", small))
    flow.append(Spacer(1, 4 * mm))

    meta = [
        ["Bill No", bill.bill_no, "Date", bill.issued_at.strftime("%d-%b-%Y %H:%M")],
        ["Order No", order.order_no, "Payment", order.payment_mode.value.upper()],
        ["Customer", (user.full_name or "Guest")[:28], "Mobile", user.phone or "-"],
    ]
    meta_tbl = Table(meta, colWidths=[18 * mm, 55 * mm, 18 * mm, 45 * mm])
    meta_tbl.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (0, -1), "Helvetica-Bold", 8),
                ("FONT", (2, 0), (2, -1), "Helvetica-Bold", 8),
                ("FONT", (1, 0), (1, -1), "Helvetica", 8),
                ("FONT", (3, 0), (3, -1), "Helvetica", 8),
                ("TEXTCOLOR", (0, 0), (-1, -1), colors.black),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    flow.append(meta_tbl)
    flow.append(Spacer(1, 3 * mm))

    rows = [["Item", "HSN", "Qty", "Rate", "Disc", "Taxable", "GST", "Amount"]]
    for it in order.items:
        rows.append(
            [
                Paragraph(it.name[:38], body),
                it.hsn_code or "-",
                str(it.qty),
                f"{it.unit_price_paise / 100:.2f}",
                f"{it.discount_paise / 100:.2f}",
                f"{it.taxable_paise / 100:.2f}",
                f"{it.gst_paise / 100:.2f}",
                f"{it.total_paise / 100:.2f}",
            ]
        )

    items_tbl = Table(
        rows,
        colWidths=[46 * mm, 13 * mm, 8 * mm, 15 * mm, 14 * mm, 17 * mm, 13 * mm, 19 * mm],
        repeatRows=1,
    )
    items_tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), violet),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8),
                ("FONT", (1, 1), (-1, -1), "Helvetica", 7.6),
                ("FONT", (0, 1), (0, -1), "Helvetica", 7.6),
                ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CCCCCC")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F6F3FF")]),
                ("TOPPADDING", (0, 0), (-1, -1), 2),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
            ]
        )
    )
    flow.append(items_tbl)
    flow.append(Spacer(1, 2 * mm))

    totals_rows = [
        ["Gross Total", f"{order.subtotal_paise / 100:.2f}"],
        ["Discount", f"- {order.discount_total_paise / 100:.2f}"],
        ["Taxable Value", f"{order.taxable_paise / 100:.2f}"],
        ["GST Total", f"{order.gst_total_paise / 100:.2f}"],
        ["GRAND TOTAL", f"{order.total_paise / 100:.2f}"],
    ]
    totals_tbl = Table(totals_rows, colWidths=[45 * mm, 30 * mm], hAlign="RIGHT")
    totals_tbl.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), "Helvetica", 8.5),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("FONT", (0, -1), (-1, -1), "Helvetica-Bold", 10),
                ("TEXTCOLOR", (0, -1), (-1, -1), violet),
                ("LINEABOVE", (0, -1), (-1, -1), 0.7, violet),
                ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
            ]
        )
    )
    flow.append(totals_tbl)
    flow.append(Spacer(1, 2 * mm))
    flow.append(Paragraph("Amount in words: " + amount_in_words(order.total_paise), small))
    flow.append(Spacer(1, 3 * mm))

    slabs = _gst_slabs(order)
    if slabs:
        gst_rows = [["GST%", "Taxable", "CGST", "SGST", "Total"]]
        for s in slabs:
            gst_rows.append(
                [
                    f"{s.gst_percent}%",
                    f"{s.taxable_paise / 100:.2f}",
                    f"{s.cgst_paise / 100:.2f}",
                    f"{s.sgst_paise / 100:.2f}",
                    f"{s.total_paise / 100:.2f}",
                ]
            )
        gst_tbl = Table(gst_rows, colWidths=[16 * mm, 24 * mm, 22 * mm, 22 * mm, 24 * mm], hAlign="LEFT")
        gst_tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EDE9FE")),
                    ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.6),
                    ("FONT", (0, 1), (-1, -1), "Helvetica", 7.6),
                    ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#CCCCCC")),
                    ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5),
                ]
            )
        )
        flow.append(gst_tbl)
        flow.append(Spacer(1, 3 * mm))

    flow.append(KeepTogether([Paragraph("Scan at the exit desk to verify this bill.", center), Spacer(1, 2 * mm)]))
    flow.append(Paragraph("Computer generated bill &middot; no signature required", small_center))
    flow.append(Paragraph("Thank you for shopping with us. Please visit again.", small_center))
    flow.append(Spacer(1, 4 * mm))

    from reportlab.graphics.shapes import Drawing

    drawing = createBarcodeDrawing("Code128", value=bill.bill_no, barWidth=0.85, height=16, humanReadable=0)
    flow.append(drawing)

    doc.build(flow)
    return buffer.getvalue()


def _gst_slabs(order: Order) -> list[GstSlabOut]:
    slabs: dict[int, list[int]] = {}
    for it in order.items:
        row = slabs.setdefault(it.gst_percent, [0, 0, 0])
        row[0] += it.taxable_paise
        row[1] += it.gst_paise // 2
        row[2] += it.gst_paise - it.gst_paise // 2
    out: list[GstSlabOut] = []
    for rate, vals in sorted(slabs.items()):
        from app.services.pricing import round_half_up

        gst = round_half_up(vals[0] * rate, 100)
        out.append(
            GstSlabOut(
                gst_percent=rate,
                taxable_paise=vals[0],
                cgst_paise=gst // 2,
                sgst_paise=gst - gst // 2,
                total_paise=vals[0] + gst,
            )
        )
    return out


def store_pdf(bill: Bill, pdf_bytes: bytes) -> Path:
    path = bill_pdf_path(bill)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(pdf_bytes)
    return path


def read_pdf(bill: Bill) -> bytes:
    path = bill_pdf_path(bill)
    if path.exists():
        return path.read_bytes()
    return b""