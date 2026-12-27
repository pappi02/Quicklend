import io
import tempfile
from datetime import timedelta
from decimal import Decimal
from urllib.parse import urlencode

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from pypdf import PdfReader

from .models import Borrower, CollateralImage, Guarantor, Loan, Payment


def photo(name='photo.png'):
    data = io.BytesIO()
    Image.new('RGB', (4, 4), 'blue').save(data, 'PNG')
    return SimpleUploadedFile(name, data.getvalue(), 'image/png')


@override_settings(SECURE_SSL_REDIRECT=False, EMAIL_HOST_USER='', STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class LoanTests(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        overrides = override_settings(MEDIA_ROOT=media.name)
        overrides.enable()
        self.addCleanup(overrides.disable)
        self.today = timezone.localdate()
        self.client.force_login(User.objects.create_user('staff', password='test-only'))

    def make_loan(self, days=30, **borrower):
        person = Borrower.objects.create(**{'name': 'Test Person', 'phone': '0700000000',
                                            'business_type': 'student', **borrower})
        return Loan.objects.create(borrower=person, amount=Decimal(10000), interest_rate=Decimal(10),
                                   repayment_period_weeks=4, start_date=self.today - timedelta(days=60),
                                   end_date=self.today + timedelta(days=days))

    def form(self, **changes):
        return {'name': 'Asha Demo', 'phone': '0711000000', 'id_number': '111', 'email': '',
                'business_type': 'business', 'amount': '20000', 'interest_rate': '10',
                'repayment_period_weeks': '4', 'start_date': self.today,
                'end_date': self.today + timedelta(days=28), 'names': '', 'phonenumber': '',
                'national_id': '', 'emails': '', 'description': '', 'value': '', **changes}

    def create(self, **changes):
        response = self.client.post(reverse('create_loan'), self.form(**changes))
        self.assertEqual(response.status_code, 302, response.context and [
            form.errors for _, _, form in response.context['sections']])
        return Loan.objects.latest('id')

    def test_every_page_opens(self):
        loan = self.create()
        for name in ('dashboard', 'loan_list', 'create_loan', 'borrowers', 'payments', 'agreements', 'reports',
                     'export_loans'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        for name in ('loan_detail', 'loan_creation_success', 'agreement', 'payment_confirmation'):
            self.assertEqual(self.client.get(reverse(name, args=[loan.id])).status_code, 200, name)

    def test_login_is_required(self):
        loan = self.make_loan()
        self.client.logout()
        for name in ('dashboard', 'loan_list', 'create_loan', 'borrowers', 'payments', 'agreements', 'reports',
                     'export_loans'):
            self.assertEqual(self.client.get(reverse(name)).status_code, 302, name)
        for name in ('loan_detail', 'loan_creation_success', 'agreement', 'payment_confirmation'):
            self.assertEqual(self.client.get(reverse(name, args=[loan.id])).status_code, 302, name)
        self.assertEqual(self.client.get('/media/pdfs/LN-1.pdf').status_code, 302)
        self.client.post(reverse('loan_detail', args=[loan.id]), {'amount': 1})
        self.assertFalse(Payment.objects.exists())

    def test_create_saves_guarantor_id_and_every_photo(self):
        loan = self.create(names='Guarantor Demo', phonenumber='0722', national_id='9', description='Laptop',
                           value='30000', collateral_images=[photo('a.png'), photo('b.png')])
        self.assertEqual(loan.borrower.id_number, '111')
        self.assertEqual(Guarantor.objects.get().loan, loan)
        self.assertEqual(CollateralImage.objects.count(), 2)

    def test_blank_optional_sections_save_nothing(self):
        loan = self.create()
        self.assertFalse(loan.guarantors.exists() or loan.collateral_set.exists())

    def test_blank_email_does_not_merge_borrowers(self):
        first, second = self.create(id_number=''), self.create(name='Brian Demo', id_number='')
        self.assertNotEqual(first.borrower, second.borrower)
        first.borrower.refresh_from_db()
        self.assertEqual(first.borrower.name, 'Asha Demo')

    def test_same_national_id_reuses_borrower(self):
        self.assertEqual(self.create().borrower, self.create(phone='0799').borrower)

    def test_bad_dates_are_rejected(self):
        self.assertEqual(self.client.post(reverse('create_loan'), self.form(end_date=self.today)).status_code, 200)
        self.assertFalse(Loan.objects.exists() or Borrower.objects.exists())

    def test_each_loan_has_its_own_agreement(self):
        first, second = self.create(), self.create(name='Brian Demo', id_number='222')
        for loan in (first, second):
            body = b''.join(self.client.get(reverse('agreement', args=[loan.id])).streaming_content)
            pages = PdfReader(io.BytesIO(body)).pages
            self.assertEqual(len(pages), 1)
            self.assertIn(loan.borrower.name, pages[0].extract_text())

    def test_payments_close_the_loan_and_cannot_exceed_balance(self):
        loan = self.make_loan()
        url = reverse('loan_detail', args=[loan.id])
        data = {'amount': '11001', 'date': self.today, 'payment_type': 'cash'}
        self.assertEqual(self.client.post(url, data).status_code, 200)
        self.assertFalse(Payment.objects.exists())
        self.client.post(url, {**data, 'amount': '11000'})
        loan.refresh_from_db()
        self.assertEqual((loan.status, loan.balance), ('paid_off', 0))
        self.assertEqual(loan.transactionhistory_set.count(), 1)

    def test_loan_becomes_overdue(self):
        loan = self.make_loan(days=-1)
        Loan.objects.filter(id=loan.id).update(status='active')
        self.assertEqual(self.client.get(reverse('dashboard')).context['counts']['past_due'], 1)

    def test_verification_needs_serial_and_hash(self):
        loan = self.create()
        self.client.logout()
        url = reverse('verify_receipt')
        good = self.client.get(f"{url}?{urlencode({'s': loan.receipt_serial, 'h': loan.receipt_hash})}")
        self.assertContains(good, 'Asha Demo')
        bad = self.client.get(f"{url}?{urlencode({'s': loan.receipt_serial, 'h': 'x'})}")
        self.assertNotContains(bad, 'Asha Demo', status_code=404)
        self.assertEqual(self.client.get(f'{url}?s=&h=').status_code, 404)

    def test_csv_cannot_carry_a_formula(self):
        self.make_loan(name='=1+1')
        self.assertIn("'=1+1", self.client.get(reverse('export_loans')).content.decode())
