"""Builds the one-page loan agreement with a QR code that opens the public verification page."""
import io
import os
from xml.sax.saxutils import escape

from django.conf import settings
from pypdf import PdfReader, PdfWriter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

from .utils_security import generate_serial, make_qr_image, sha256_of_file

NAVY, BLUE, INK, GREY, LINE, PANEL = (
    colors.HexColor(c) for c in ('#0c2447', '#1f6bff', '#14213a', '#5b6b85', '#d5deeb', '#f4f7fb'))
WIDTH, HEIGHT = A4
MARGIN = 42
VALUE = ParagraphStyle('value', fontName='Helvetica-Bold', fontSize=10.5, leading=13, textColor=INK)

TERMS = [
    'Full repayment is required by the due date.',
    'Late payment may result in penalties.',
    'Collateral may be forfeited upon default.',
    'This is a legally binding agreement.',
    'Scan the QR code to check that this agreement is genuine.',
]


def money(value):
    return f'KSh {value:,.2f}'


def section(c, y, title, rows):
    """Two-column label/value panel. Long values wrap and the panel grows. Returns the next y."""
    column = (WIDTH - 2 * MARGIN - 32) / 2
    cells = []
    for label, value in rows:
        text = Paragraph(escape(str(value or 'Not provided')), VALUE)
        cells.append((label, text, text.wrap(column - 12, 200)[1]))
    pairs = [cells[i:i + 2] for i in range(0, len(cells), 2)]
    heights = [max(cell[2] for cell in pair) + 23 for pair in pairs]
    height = sum(heights) + 38
    c.setFillColor(PANEL)
    c.roundRect(MARGIN, y - height, WIDTH - 2 * MARGIN, height, 10, fill=1, stroke=0)
    c.setFillColor(NAVY)
    c.setFont('Helvetica-Bold', 12.5)
    c.drawString(MARGIN + 16, y - 23, title)
    top = y - 40
    for pair, row_height in zip(pairs, heights):
        for i, (label, text, text_height) in enumerate(pair):
            x = MARGIN + 16 + i * column
            c.setFillColor(GREY)
            c.setFont('Helvetica', 8.5)
            c.drawString(x, top - 6, label)
            text.drawOn(c, x, top - 10 - text_height)
        top -= row_height
    return y - height - 14


def generate_loan_pdf_v2(loan_data, file_path, verification_base_url):
    temp_pdf = file_path + '.tmp.pdf'
    serial = generate_serial()
    lender = settings.LENDER_NAME

    c = canvas.Canvas(temp_pdf, pagesize=A4)
    c.setFillColor(NAVY)
    c.rect(0, HEIGHT - 104, WIDTH, 104, fill=1, stroke=0)
    c.setFillColor(BLUE)
    c.rect(0, HEIGHT - 108, WIDTH, 4, fill=1, stroke=0)
    c.setFillColor(colors.white)
    c.setFont('Helvetica-Bold', 22)
    c.drawString(MARGIN, HEIGHT - 52, lender)
    c.setFont('Helvetica', 11.5)
    c.drawString(MARGIN, HEIGHT - 74, 'Loan agreement')
    c.setFont('Helvetica-Bold', 12.5)
    c.drawRightString(WIDTH - MARGIN, HEIGHT - 50, loan_data['agreement_number'])
    c.setFont('Helvetica', 10.5)
    c.drawRightString(WIDTH - MARGIN, HEIGHT - 72, f'Serial {serial}')

    y = section(c, HEIGHT - 128, 'Borrower', [
        ('Full name', loan_data['borrower_name']), ('National ID', loan_data.get('id_number')),
        ('Phone', loan_data['phone_number']), ('Email', loan_data.get('email')),
    ])
    y = section(c, y, 'Loan', [
        ('Loan amount', money(loan_data['loan_amount'])), ('Interest', f"{loan_data['interest_rate']:g}%"),
        ('Total to repay', money(loan_data['total_amount'])), ('Due date', f"{loan_data['end_date']:%d %B %Y}"),
        ('Start date', f"{loan_data['start_date']:%d %B %Y}"),
    ])
    y = section(c, y, 'Security', [
        ('Collateral', loan_data.get('collateral') or 'None'), ('Guarantor', loan_data.get('guarantor') or 'None'),
    ])

    c.setFillColor(NAVY)
    c.setFont('Helvetica-Bold', 12.5)
    c.drawString(MARGIN, y - 10, 'Terms')
    c.setFillColor(INK)
    c.setFont('Helvetica', 10)
    for i, term in enumerate(TERMS, 1):
        c.drawString(MARGIN, y - 12 - 16 * i, f'{i}. {term}')

    for i, party in enumerate(('Borrower', 'Lender')):
        line_y = 118 - i * 46
        c.setStrokeColor(GREY)
        c.setLineWidth(.7)
        c.line(MARGIN, line_y, MARGIN + 210, line_y)
        c.line(MARGIN + 230, line_y, MARGIN + 330, line_y)
        c.setFillColor(GREY)
        c.setFont('Helvetica', 8.5)
        c.drawString(MARGIN, line_y - 12, f'{party} signature')
        c.drawString(MARGIN + 230, line_y - 12, 'Date')
    c.save()

    # The QR code carries the page's fingerprint, so it is stamped on after hashing.
    file_hash = sha256_of_file(temp_pdf)
    verification_url = f'{verification_base_url}?s={serial}&h={file_hash}'
    buffer = io.BytesIO()
    overlay = canvas.Canvas(buffer, pagesize=A4)
    overlay.drawImage(make_qr_image(verification_url), WIDTH - MARGIN - 112, 50, width=112, height=112)
    overlay.setFillColor(GREY)
    overlay.setFont('Helvetica', 8.5)
    overlay.drawCentredString(WIDTH - MARGIN - 56, 40, 'Scan to verify')
    overlay.save()

    writer = PdfWriter(clone_from=PdfReader(temp_pdf))
    writer.pages[0].merge_page(PdfReader(buffer).pages[0])
    writer.add_metadata({'/Title': f"{lender} agreement {loan_data['agreement_number']}", '/Author': lender})
    with open(file_path, 'wb') as f:
        writer.write(f)
    os.remove(temp_pdf)
    return {'serial': serial, 'hash': file_hash, 'verification_url': verification_url}
