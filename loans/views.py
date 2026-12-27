import csv
import logging
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.mail import EmailMessage
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.db.models.functions import TruncMonth
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.static import serve

from .forms import BorrowerForm, CollateralForm, GuarantorForm, LoanForm, PaymentForm
from .models import Borrower, CollateralImage, Loan, Payment, TransactionHistory
from .pdf_generator_v2 import generate_loan_pdf_v2

logger = logging.getLogger(__name__)


# ---------- helpers ----------

def refresh_overdue():
    """A loan becomes overdue with time, so bring stored statuses up to date before reading them."""
    today = timezone.localdate()
    Loan.objects.filter(status='active', end_date__lt=today).update(status='past_due')


def loans_with_related():
    return Loan.objects.select_related('borrower').prefetch_related('payments').order_by('-id')


def search_loans(query):
    loans = loans_with_related()
    if query:
        match = (Q(borrower__name__icontains=query) | Q(borrower__id_number__icontains=query)
                 | Q(borrower__phone__icontains=query) | Q(receipt_serial__iexact=query))
        number = query.upper().removeprefix('LN-')
        if number.isdecimal():
            match |= Q(id=number)
        loans = loans.filter(match)
    return loans


def agreement_path(loan):
    return Path(settings.MEDIA_ROOT) / 'pdfs' / f'LN-{loan.id}.pdf'


def log(loan, text):
    TransactionHistory.objects.create(loan=loan, description=text, date=timezone.localdate())


def save_borrower(form):
    """Reuse a returning borrower only when the national ID matches, never on a blank or shared field."""
    data = form.cleaned_data
    existing = Borrower.objects.filter(id_number=data['id_number']).first() if data['id_number'] else None
    if not existing:
        return form.save()
    for field, value in data.items():
        if value:  # keep what is on file (such as ID photos) when a field is left blank
            setattr(existing, field, value)
    existing.save()
    return existing


def write_agreement(request, loan):
    collateral = loan.collateral_set.first()
    guarantor = loan.guarantors.first()
    path = agreement_path(loan)
    path.parent.mkdir(parents=True, exist_ok=True)
    result = generate_loan_pdf_v2({
        'agreement_number': f'LN-{loan.id}',
        'borrower_name': loan.borrower.name,
        'id_number': loan.borrower.id_number,
        'phone_number': loan.borrower.phone,
        'email': loan.borrower.email,
        'loan_amount': loan.amount,
        'interest_rate': loan.interest_rate,
        'total_amount': loan.total_amount,
        'start_date': loan.start_date,
        'end_date': loan.end_date,
        'collateral': collateral.description if collateral else None,
        'guarantor': f'{guarantor.names}, {guarantor.phonenumber}' if guarantor else None,
    }, str(path), verification_base_url=request.build_absolute_uri(reverse('verify_receipt')))
    loan.receipt_serial, loan.receipt_hash = result['serial'], result['hash']
    loan.save()


def email_agreement(loan):
    """Returns True only when the agreement was really handed to the mail server."""
    if not (loan.borrower.email and settings.EMAIL_HOST_USER):
        return False
    support = f' Questions? Contact {settings.SUPPORT_CONTACT}.' if settings.SUPPORT_CONTACT else ''
    message = EmailMessage(
        f'Your loan agreement from {settings.LENDER_NAME}',
        f'Dear {loan.borrower.name},\n\nYour loan agreement LN-{loan.id} is attached. '
        f'You will repay KSh {loan.total_amount:,.2f} by {loan.end_date:%d %B %Y}.{support}\n\n'
        f'{settings.LENDER_NAME}',
        settings.DEFAULT_FROM_EMAIL, [loan.borrower.email],
    )
    try:
        message.attach_file(str(agreement_path(loan)), 'application/pdf')
        return bool(message.send())
    except Exception:
        logger.exception('Could not email agreement for loan %s', loan.id)
        return False


# ---------- pages ----------

@login_required
def dashboard(request):
    refresh_overdue()
    loans = list(loans_with_related())
    counts = {s: sum(loan.status == s for loan in loans) for s in ('active', 'past_due', 'paid_off')}
    urgent = sorted((loan for loan in loans if loan.status != 'paid_off'), key=lambda loan: loan.end_date)
    return render(request, 'dashboard.html', {
        'lent': sum((loan.amount for loan in loans), Decimal(0)),
        'paid': sum((loan.paid for loan in loans), Decimal(0)),
        'outstanding': sum((loan.balance for loan in loans), Decimal(0)),
        'interest': sum((loan.calculate_total_interest() for loan in loans), Decimal(0)),
        'counts': counts,
        'total': len(loans),
        'loans': urgent[:8],
        'due_soon': sum(loan.status == 'active' and loan.end_date <= timezone.localdate() + timedelta(days=7)
                        for loan in loans),
    })


@login_required
def loan_list(request):
    refresh_overdue()
    query = request.GET.get('search', '').strip()
    status = request.GET.get('status', '')
    loans = search_loans(query)
    if status in dict(Loan.STATUS_CHOICES):
        loans = loans.filter(status=status)
    return render(request, 'loan_list.html', {
        'loans': loans, 'query': query, 'status': status, 'statuses': Loan.STATUS_CHOICES,
    })


@login_required
def loan_detail(request, loan_id):
    refresh_overdue()
    loan = get_object_or_404(loans_with_related(), id=loan_id)
    form = PaymentForm(request.POST or None, loan=loan)
    if request.method == 'POST':
        with transaction.atomic():
            # Lock the loan so two payments sent together cannot both pass the balance check.
            Loan.objects.select_for_update().get(id=loan.id)
            if form.is_valid():
                payment = form.save(commit=False)
                payment.loan = loan
                payment.save()
                log(loan, f'Payment of KSh {payment.amount:,.2f} received')
                return redirect('payment_confirmation', loan_id=loan.id)
    return render(request, 'loan_detail.html', {
        'loan': loan, 'form': form,
        'payments': loan.payments.order_by('-date', '-id'),
        'history': loan.transactionhistory_set.order_by('-id'),
        'has_agreement': agreement_path(loan).exists(),
    })


@login_required
def payment_confirmation(request, loan_id):
    loan = get_object_or_404(Loan, id=loan_id)
    return render(request, 'payment_confirmation.html', {
        'loan': loan, 'payment': loan.payments.order_by('id').last(),
    })


@login_required
def create_loan(request):
    data = (request.POST, request.FILES) if request.method == 'POST' else ()
    borrower_form = BorrowerForm(*data)
    loan_form = LoanForm(*data)
    guarantor_form = GuarantorForm(*data)
    collateral_form = CollateralForm(*data)
    forms = [borrower_form, loan_form, guarantor_form, collateral_form]

    if request.method == 'POST':
        if all([form.is_valid() for form in forms]):
            with transaction.atomic():
                loan = loan_form.save(commit=False)
                loan.borrower = save_borrower(borrower_form)
                loan.save()
                if guarantor_form.has_changed():
                    guarantor_form.instance.loan = loan
                    guarantor_form.save()
                if collateral_form.has_changed():
                    collateral_form.instance.loan = loan
                    collateral_form.instance.status = 'secured'
                    collateral = collateral_form.save()
                    for image in collateral_form.cleaned_data['collateral_images']:
                        CollateralImage.objects.create(collateral=collateral, image=image)
                write_agreement(request, loan)
                log(loan, f'Loan of KSh {loan.amount:,.2f} created')
            if email_agreement(loan):
                messages.success(request, f'The agreement was emailed to {loan.borrower.email}.')
            else:
                messages.info(request, 'The agreement was not emailed. Download it below to share it.')
            return redirect('loan_creation_success', loan_id=loan.id)
        messages.error(request, 'Please correct the fields marked below.')

    return render(request, 'create_loan.html', {
        'sections': [
            ('Borrower', '', borrower_form),
            ('Loan', '', loan_form),
            ('Guarantor', 'Optional', guarantor_form),
            ('Collateral', 'Optional', collateral_form),
        ],
    })


@login_required
def loan_creation_success(request, loan_id):
    return render(request, 'loan_creation_success.html', {
        'loan': get_object_or_404(Loan.objects.select_related('borrower'), id=loan_id),
    })


@login_required
def agreement(request, loan_id):
    loan = get_object_or_404(Loan, id=loan_id)
    path = agreement_path(loan)
    if not path.exists():
        raise Http404('No agreement on file for this loan.')
    return FileResponse(path.open('rb'), as_attachment=True, filename=path.name)


@login_required
def borrowers(request):
    query = request.GET.get('search', '').strip()
    people = Borrower.objects.annotate(
        loan_count=Count('loan'), borrowed=Sum('loan__amount'),
        open_loans=Count('loan', filter=~Q(loan__status='paid_off')),
    ).order_by('name')
    if query:
        people = people.filter(Q(name__icontains=query) | Q(phone__icontains=query) | Q(id_number__icontains=query))
    return render(request, 'borrowers.html', {'borrowers': people, 'query': query})


@login_required
def payments(request):
    rows = Payment.objects.select_related('loan__borrower').order_by('-date', '-id')
    return render(request, 'payments.html', {'payments': rows[:200], 'total': rows.aggregate(t=Sum('amount'))['t'] or 0})


@login_required
def agreements(request):
    loans = [loan for loan in loans_with_related() if loan.receipt_serial]
    for loan in loans:
        loan.has_file = agreement_path(loan).exists()
    return render(request, 'agreements.html', {'loans': loans})


@login_required
def reports(request):
    refresh_overdue()

    def by_month(model, field):
        rows = model.objects.annotate(m=TruncMonth(field)).values('m').annotate(total=Sum('amount'), n=Count('id'))
        return {row['m']: row for row in rows}

    lent, paid = by_month(Loan, 'start_date'), by_month(Payment, 'date')
    months = [{
        'month': m,
        'loans': lent.get(m, {}).get('n', 0),
        'lent': lent.get(m, {}).get('total', 0),
        'paid': paid.get(m, {}).get('total', 0),
    } for m in sorted({*lent, *paid}, reverse=True)[:12]]
    overdue = list(loans_with_related().filter(status='past_due'))
    return render(request, 'reports.html', {
        'months': months, 'overdue': overdue, 'overdue_total': sum((loan.balance for loan in overdue), Decimal(0)),
    })


@login_required
def export_loans(request):
    refresh_overdue()
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="loans.csv"'
    writer = csv.writer(response)
    writer.writerow(['Loan', 'Borrower', 'Phone', 'Amount', 'Interest %', 'Total due', 'Paid', 'Balance',
                     'Start', 'Due', 'Status'])

    def safe(text):  # stop spreadsheets from running a name that starts like a formula
        return f"'{text}" if text[:1] in ('=', '+', '-', '@') else text

    for loan in loans_with_related():
        writer.writerow([f'LN-{loan.id}', safe(loan.borrower.name), safe(loan.borrower.phone), loan.amount,
                         loan.interest_rate, loan.total_amount, loan.paid, loan.balance, loan.start_date,
                         loan.end_date, loan.get_status_display()])
    return response


def verify_receipt(request):
    """Public page behind the agreement's QR code. Shows details only when serial and hash both match."""
    serial, digest = request.GET.get('s', ''), request.GET.get('h', '')
    loan = Loan.objects.select_related('borrower').filter(receipt_serial=serial).first() if serial else None
    valid = bool(loan and loan.receipt_hash and constant_time_compare(loan.receipt_hash, digest))
    return render(request, 'verify_receipt.html', {
        'loan': loan if valid else None, 'serial': serial, 'valid': valid,
    }, status=200 if valid else 404)


@login_required
def private_media(request, path):
    return serve(request, path, document_root=settings.MEDIA_ROOT)
