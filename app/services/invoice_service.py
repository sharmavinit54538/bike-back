"""
GST-compliant PDF invoice generator using ReportLab.
"""
import io
from decimal import Decimal
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def generate_order_invoice_pdf(order: Any) -> bytes:
    """Render a clean GST tax invoice PDF for a given Order ORM object."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=15 * mm,
        leftMargin=15 * mm,
        topMargin=15 * mm,
        bottomMargin=15 * mm,
    )
    styles = getSampleStyleSheet()
    elements = []

    elements.append(Paragraph("<b>MOTOPARTS INDIA PRIVATE LIMITED</b>", styles["Title"]))
    elements.append(
        Paragraph(
            "Tax Invoice &bull; Genuine OEM &amp; Performance Motorcycle Spare Parts<br/>"
            "GSTIN: 29AABCM1234F1Z5 &bull; Bengaluru, Karnataka, India",
            styles["Normal"],
        )
    )
    elements.append(Spacer(1, 8 * mm))

    shipping_addr = next((a for a in order.addresses if a.type == "shipping"), None)
    addr_text = "N/A"
    if shipping_addr:
        addr_text = (
            f"{shipping_addr.name}<br/>"
            f"{shipping_addr.address_line_1}<br/>"
            f"{shipping_addr.city}, {shipping_addr.state} - {shipping_addr.pincode}<br/>"
            f"Phone: {shipping_addr.phone}"
        )

    meta_table = Table(
        [
            [
                Paragraph(f"<b>Invoice / Order #:</b> {order.order_number}", styles["Normal"]),
                Paragraph(
                    f"<b>Date:</b> {order.created_at.strftime('%d %b %Y')}",
                    styles["Normal"],
                ),
            ],
            [
                Paragraph(
                    f"<b>Payment Method:</b> {order.payment_method.value.upper()} ({order.payment_status.value})",
                    styles["Normal"],
                ),
                Paragraph(f"<b>Status:</b> {order.status.value.replace('_', ' ').title()}", styles["Normal"]),
            ],
            [
                Paragraph(f"<b>Bill / Ship To:</b><br/>{addr_text}", styles["Normal"]),
                "",
            ],
        ],
        colWidths=[95 * mm, 85 * mm],
    )
    meta_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.grey),
                ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.lightgrey),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    elements.append(meta_table)
    elements.append(Spacer(1, 6 * mm))

    rows = [["#", "Item", "SKU", "Qty", "Unit Price (INR)", "Total (INR)"]]
    for idx, item in enumerate(order.items, start=1):
        rows.append(
            [
                str(idx),
                Paragraph(f"{item.product_name}<br/><font size=8>{item.brand_name}</font>", styles["Normal"]),
                item.product_sku,
                str(item.quantity),
                f"{Decimal(item.unit_price):.2f}",
                f"{Decimal(item.total_price):.2f}",
            ]
        )

    items_table = Table(rows, colWidths=[10 * mm, 75 * mm, 28 * mm, 12 * mm, 28 * mm, 27 * mm])
    items_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#111827")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("ALIGN", (3, 1), (-1, -1), "RIGHT"),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.lightgrey),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(items_table)
    elements.append(Spacer(1, 6 * mm))

    summary_rows = [
        ["Subtotal", f"INR {Decimal(order.subtotal):.2f}"],
        ["Discount", f"- INR {Decimal(order.discount_amount):.2f}"],
        ["Shipping", f"INR {Decimal(order.shipping_amount):.2f}"],
        ["GST (18%)", f"INR {Decimal(order.tax_amount):.2f}"],
        ["Grand Total", f"INR {Decimal(order.total_amount):.2f}"],
    ]
    summary_table = Table(summary_rows, colWidths=[45 * mm, 40 * mm], hAlign="RIGHT")
    summary_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("LINEABOVE", (0, -1), (-1, -1), 1, colors.black),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(summary_table)
    elements.append(Spacer(1, 8 * mm))
    elements.append(
        Paragraph(
            "<i>This is a computer-generated GST tax invoice and does not require a physical signature.</i>",
            styles["Normal"],
        )
    )

    doc.build(elements)
    return buffer.getvalue()
