# QuickLend – Loan Management System

A Django web app for small lenders to record loans end to end: borrower details, guarantors, collateral (with photos), repayments and a full transaction history. Every loan produces a PDF agreement with a QR code that anyone can scan to check it against the lender's records.

## Features
- **Loans:** borrower, guarantor and collateral details (with photos) in one form; search and filter by status
- **Repayments:** record payments, see the balance and a history per loan; overdue loans are flagged automatically
- **PDF agreements** generated with ReportLab, one file per loan, emailed to the borrower when email is set up
- **QR verification:** a public page confirms an agreement's serial and fingerprint
- **Reports:** totals by month, overdue loans and a CSV download
- **Private by default:** every page except login, password reset and QR verification needs a signed-in user, including uploaded IDs and photos

## Tech stack
Python · Django 5 · PostgreSQL · ReportLab · pypdf · qrcode · WhiteNoise · Gunicorn · Render

## Getting started
```bash
git clone https://github.com/pappi02/Quicklend.git
cd Quicklend
python -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
echo "DEBUG=True" > .env
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```
Open http://127.0.0.1:8000.

## Settings
| Variable | Needed | Purpose |
|---|---|---|
| `SECRET_KEY` | In production | Django secret key |
| `DEBUG` | Local only | `True` for local development; off by default |
| `DATABASE_URL` | In production | PostgreSQL URL; SQLite is used when it is missing |
| `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` | In production | Your domain, and the same with `https://` |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | Optional | Gmail address and app password for sending agreements |
| `LENDER_NAME`, `SUPPORT_CONTACT` | Optional | Shown in the app, on agreements and in emails |

Run the tests with `python manage.py test`.

## Deployment
`render.yaml` and `Procfile` deploy the app to Render with Gunicorn; static files are served by WhiteNoise. Uploaded photos and agreements are saved in `media/`, so the server needs a persistent disk.

## Project structure
```
quicklend/   project settings and URLs
loans/       models (Borrower, Loan, Guarantor, Collateral, Payment, TransactionHistory),
             views, forms, PDF generation and security helpers
templates/   dashboard, loan list/detail, create-loan and confirmation pages
```

## Author
**David Baraka Nyongesa** · [Portfolio](https://david-baraka.vercel.app) · daveeybaraka@gmail.com
