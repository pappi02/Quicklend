# QuickLend – Loan Management System

**Live demo:** [quicklend-beta.vercel.app](https://quicklend-beta.vercel.app)

A Django web app for small lenders to record loans end to end: borrower details, guarantors, collateral (with photos), repayments and a full transaction history. Every loan produces a signed, tamper-resistant PDF agreement with a QR code that anyone can scan to verify the document is genuine.

## Features
- **Loan workflow:** create loans with borrower, guarantor and collateral details in one guided flow; view, list and track each loan
- **Repayments & history:** record payments and keep a transaction history per loan
- **PDF loan agreements** generated with ReportLab, digitally signed and locked read-only, then emailed to the borrower
- **QR verification:** each agreement carries a QR code that links to a receipt-verification page
- **Security:** two-factor authentication (django-two-factor-auth / OTP), login-protected views and secure file handling
- **Dashboard** with an overview of loans and payments

## Tech stack
Python · Django 5 · PostgreSQL · django-two-factor-auth · ReportLab · pypdf · qrcode · WhiteNoise · Gunicorn · Render

## Getting started
```bash
git clone https://github.com/pappi02/Quicklend.git
cd Quicklend
python -m venv venv && source venv/bin/activate   # Windows: venv\Scripts\activate
pip install -r requirements.txt
# create a .env file with SECRET_KEY, DEBUG, DATABASE_URL and ALLOWED_HOSTS
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```
Open http://127.0.0.1:8000.

## Deployment
`render.yaml` and `Procfile` deploy the app to Render with Gunicorn; static files are served by WhiteNoise.

## Project structure
```
quicklend/   project settings and URLs
loans/       models (Borrower, Loan, Guarantor, Collateral, Payment, TransactionHistory),
             views, forms, PDF generation and security helpers
templates/   dashboard, loan list/detail, create-loan and confirmation pages
```

## Author
**David Baraka Nyongesa** · [Portfolio](https://david-baraka.vercel.app) · daveeybaraka@gmail.com
