from django.urls import path, include

from .admin_views import (
    AdminAccountListView,
    AdminAuditLogListView,
    AdminCustomerDetailView,
    AdminCustomerListView,
    AdminDashboardView,
    AdminTransactionDetailView,
    AdminTransactionListView,
)

urlpatterns = [
    path("", include("accounts.urls_freeze")),
    path("", AdminDashboardView.as_view(), name="admin_dashboard"),
    path("users/", AdminCustomerListView.as_view(), name="admin_users"),
    path(
        "users/<int:user_id>/",
        AdminCustomerDetailView.as_view(),
        name="admin_customer_detail",
    ),
    path(
        "transactions/",
        AdminTransactionListView.as_view(),
        name="admin_transactions",
    ),
    path(
        "transactions/<slug:reference>/",
        AdminTransactionDetailView.as_view(),
        name="admin_transaction_detail",
    ),
    path("accounts/", AdminAccountListView.as_view(), name="admin_accounts"),
    path("audit/", AdminAuditLogListView.as_view(), name="admin_audit"),
]