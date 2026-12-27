from django.contrib.auth import views as auth_views
from django.urls import include, path

from . import views

urlpatterns = [
    path('', auth_views.LoginView.as_view(redirect_authenticated_user=True), name='login'),
    path('accounts/logout/', auth_views.LogoutView.as_view(), name='logout'),
    path('accounts/', include('django.contrib.auth.urls')),

    path('dashboard/', views.dashboard, name='dashboard'),
    path('loan-list/', views.loan_list, name='loan_list'),
    path('create/', views.create_loan, name='create_loan'),
    path('loan/<int:loan_id>/', views.loan_detail, name='loan_detail'),
    path('loan/<int:loan_id>/created/', views.loan_creation_success, name='loan_creation_success'),
    path('loan/<int:loan_id>/agreement/', views.agreement, name='agreement'),
    path('loan/<int:loan_id>/payment-confirmation/', views.payment_confirmation, name='payment_confirmation'),
    path('borrowers/', views.borrowers, name='borrowers'),
    path('payments/', views.payments, name='payments'),
    path('agreements/', views.agreements, name='agreements'),
    path('reports/', views.reports, name='reports'),
    path('reports/loans.csv', views.export_loans, name='export_loans'),

    # Public: opened by scanning the QR code on an agreement
    path('verify_receipt/', views.verify_receipt, name='verify_receipt'),

    # Uploaded IDs and collateral photos, for signed-in staff only
    path('media/<path:path>', views.private_media, name='private_media'),
]
