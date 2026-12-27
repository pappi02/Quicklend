from django import forms
from django.utils import timezone

from .models import Borrower, Collateral, Guarantor, Loan, Payment


class DateInput(forms.DateInput):
    input_type = 'date'

    def __init__(self, **kwargs):
        super().__init__(format='%Y-%m-%d', **kwargs)


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    """Validates every uploaded file, not only the last one."""
    widget = MultipleFileInput

    def has_changed(self, initial, data):
        return bool(data)

    def clean(self, data, initial=None):
        files = data if isinstance(data, (list, tuple)) else [data]
        return [super(MultipleImageField, self).clean(f, initial) for f in files if f]


class BorrowerForm(forms.ModelForm):
    class Meta:
        model = Borrower
        fields = ['name', 'phone', 'id_number', 'email', 'business_type', 'front_id', 'back_id']
        labels = {
            'name': 'Full name', 'phone': 'Phone number', 'id_number': 'National ID number',
            'business_type': 'Borrower type', 'front_id': 'ID photo (front)', 'back_id': 'ID photo (back)',
        }
        widgets = {'front_id': forms.FileInput, 'back_id': forms.FileInput}


class LoanForm(forms.ModelForm):
    class Meta:
        model = Loan
        fields = ['amount', 'interest_rate', 'repayment_period_weeks', 'start_date', 'end_date']
        labels = {
            'amount': 'Loan amount (KSh)', 'interest_rate': 'Interest for the whole loan (%)',
            'repayment_period_weeks': 'Repayment period (weeks)', 'end_date': 'Due date',
        }
        widgets = {'start_date': DateInput(), 'end_date': DateInput()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['start_date'].initial = timezone.localdate

    def clean(self):
        data = super().clean()
        if data.get('amount') is not None and data['amount'] <= 0:
            self.add_error('amount', 'Enter an amount above zero.')
        if data.get('interest_rate') is not None and data['interest_rate'] < 0:
            self.add_error('interest_rate', 'Interest cannot be negative.')
        if data.get('repayment_period_weeks') is not None and data['repayment_period_weeks'] < 1:
            self.add_error('repayment_period_weeks', 'Enter at least 1 week.')
        if data.get('start_date') and data.get('end_date') and data['end_date'] <= data['start_date']:
            self.add_error('end_date', 'The due date must be after the start date.')
        return data


class OptionalSectionMixin:
    """A form section the user may leave blank; it is only validated and saved when filled in."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, empty_permitted=True, use_required_attribute=False, **kwargs)


class GuarantorForm(OptionalSectionMixin, forms.ModelForm):
    class Meta:
        model = Guarantor
        fields = ['names', 'phonenumber', 'national_id', 'emails']
        labels = {
            'names': 'Full name', 'phonenumber': 'Phone number',
            'national_id': 'National ID number', 'emails': 'Email',
        }


class CollateralForm(OptionalSectionMixin, forms.ModelForm):
    collateral_images = MultipleImageField(label='Photos', required=False)

    class Meta:
        model = Collateral
        fields = ['description', 'value']
        labels = {'description': 'Item', 'value': 'Estimated value (KSh)'}


class PaymentForm(forms.ModelForm):
    class Meta:
        model = Payment
        fields = ['amount', 'date', 'payment_type']
        labels = {'amount': 'Amount (KSh)', 'payment_type': 'Paid by'}
        widgets = {'date': DateInput()}

    def __init__(self, *args, loan, **kwargs):
        self.loan = loan
        super().__init__(*args, **kwargs)
        self.fields['date'].initial = timezone.localdate

    def clean_amount(self):
        amount, balance = self.cleaned_data['amount'], self.loan.calculate_remaining_balance()
        if amount <= 0:
            raise forms.ValidationError('Enter an amount above zero.')
        if amount > balance:
            raise forms.ValidationError(f'This is more than the balance of KSh {balance:,.2f}.')
        return amount
