"""Read-only, in-memory receipts for already recorded payments."""

from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from django.utils import timezone
import reportlab
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


class InvalidReceiptPayment(ValueError):
    """The stored payment cannot safely be represented as a receipt."""


def validate_receipt_payment(payment):
    # Do not call full_clean(): a historic payment is not a new payment against today's balance.
    if payment.status != "recorded":
        raise InvalidReceiptPayment("Only recorded payments can receive a receipt.")
    if payment.amount_paid is None or payment.amount_paid <= 0:
        raise InvalidReceiptPayment("The payment amount is invalid.")
    membership = payment.membership
    if payment.fee_id and payment.fee.association_id != membership.association_id:
        raise InvalidReceiptPayment("The payment fee does not match its association.")
    if payment.charge_id:
        charge = payment.charge
        if (
            charge.membership_id != payment.membership_id
            or charge.association_id != membership.association_id
            or (charge.fee_id and charge.fee.association_id != membership.association_id)
            or (payment.fee_id and charge.fee_id and payment.fee_id != charge.fee_id)
        ):
            raise InvalidReceiptPayment("The payment's related records are inconsistent.")
        if charge.status == "cancelled":
            raise InvalidReceiptPayment("Receipts are unavailable for cancelled charges.")


def _receipt_font():
    # ReportLab ships this font, so all environments use the same font without host paths/assets.
    name = "CampusNexusReceiptVera"
    if name not in pdfmetrics.getRegisteredFontNames():
        path = Path(reportlab.__file__).parent / "fonts" / "Vera.ttf"
        pdfmetrics.registerFont(TTFont(name, str(path)))
    return name


def _timestamp(value):
    return timezone.localtime(value).strftime("%Y-%m-%d %H:%M:%S %Z")


def render_payment_receipt(payment):
    """Render a payment snapshot; never save records or trigger financial services."""
    validate_receipt_payment(payment)
    membership = payment.membership
    member = membership.member
    font = _receipt_font()
    body = ParagraphStyle("ReceiptBody", fontName=font, fontSize=10, leading=15, spaceAfter=9)
    heading = ParagraphStyle(
        "ReceiptHeading", parent=body, fontSize=19, leading=24,
        textColor=colors.HexColor("#183153"), spaceAfter=14,
    )
    story = [Paragraph("Campus Nexus", heading), Paragraph("PAYMENT RECEIPT", body), Spacer(1, 12)]
    glyphs = pdfmetrics.getFont(font).face.charToGlyph
    unsupported_characters = set()

    def field(label, value):
        # Escape database text before Paragraph parses its limited XML markup.
        text = str(value)
        unsupported_characters.update(c for c in text if ord(c) not in glyphs and not c.isspace())
        text = "".join(
            c if ord(c) in glyphs or c.isspace() else f"[U+{ord(c):04X}]" for c in text
        )
        story.append(Paragraph(f"{escape(label)}: {escape(text)}", body))

    if payment.reference_code:
        field("Payment reference", payment.reference_code)
    else:
        field("Internal payment ID", payment.pk)
    field("Member", member.full_name)
    if member.registration_number:
        field("Registration number", member.registration_number)
    field("Association", membership.association.name)
    field("Membership ID", membership.pk)
    field("Amount paid", f"UGX {payment.amount_paid:,.2f}")
    field("Payment method", payment.get_payment_method_display())
    field("Payment date", _timestamp(payment.paid_at))
    field("Recorded date", _timestamp(payment.recorded_at))
    field("Payment status", payment.get_status_display())
    if payment.charge_id:
        field("Charge", payment.charge.title or payment.charge.get_purpose_display())
    elif payment.fee_id:
        field("Fee", payment.fee.get_fee_type_display())
    story.append(Spacer(1, 12))
    story.append(Paragraph("This receipt acknowledges this payment only.", body))
    field("Generated on", _timestamp(timezone.now()))
    if unsupported_characters:
        story.append(Paragraph(
            "Characters unavailable in the receipt font are shown as Unicode code points [U+XXXX].", body
        ))

    output = BytesIO()
    document = SimpleDocTemplate(
        output, pagesize=A4, rightMargin=48, leftMargin=48, topMargin=48, bottomMargin=48,
        title="Campus Nexus Payment Receipt", author="Campus Nexus", invariant=True,
    )
    document.build(story)
    return output.getvalue()
