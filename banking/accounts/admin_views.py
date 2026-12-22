"""Staff-only reporting and customer/transaction review screens."""

import json
from datetime import timedelta
from decimal import Decimal
from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.views.generic import DetailView, TemplateView

from bank_accounts.models import Account, AccountStatus
from transfers.models import Transaction

from .models import AdminAuditLog
from .permissions import AdminCapabilityMixin


class AdminDashboardView(AdminCapabilityMixin, TemplateView):
    template_name = "accounts/admin_overview.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        User = get_user_model()
        customers = User.objects.filter(is_staff=False)
        capabilities = context["admin_capabilities"]
        if "customers" in capabilities:
            context.update({
                "total_customers": customers.count(),
                "active_customers": customers.filter(
                    is_active=True,
                    is_frozen=False,
                    account__status=AccountStatus.ACTIVE,
                ).count(),
            })

        if "transactions" in capabilities:
            transactions = Transaction.objects.all()
            now = timezone.now()
            daily_labels = []
            daily_counts = []
            daily_volume = []

            for days_ago in range(6, -1, -1):
                date = (now - timedelta(days=days_ago)).date()
                day_transactions = transactions.filter(created_at__date=date)
                daily_labels.append(date.strftime("%b %d"))
                daily_counts.append(day_transactions.count())
                daily_volume.append(
                    float(day_transactions.aggregate(total=Sum("amount"))["total"] or 0)
                )

            context.update({
                "total_transactions": transactions.count(),
                # Transaction rows are only created on successful atomic transfers.
                "successful_transactions": transactions.count(),
                "transaction_volume": transactions.aggregate(total=Sum("amount"))["total"]
                or Decimal("0.00"),
                "recent_transactions": transactions.select_related(
                    "sender_account__user", "receiver_account__user"
                )[:10],
                "chart_labels": json.dumps(daily_labels),
                "chart_counts": json.dumps(daily_counts),
                "chart_volume": json.dumps(daily_volume),
                "transaction_status_note": (
                    "This app records completed transfers only; failed and pending "
                    "attempts are not persisted."
                ),
            })

        if "audit" in capabilities:
            context["recent_admin_activity"] = AdminAuditLog.objects.select_related(
                "actor"
            )[:8]
        if "ledger" in capabilities:
            context["platform_revenue"] = None
        return context


class AdminCustomerListView(AdminCapabilityMixin, TemplateView):
    capability = "customers"
    template_name = "accounts/admin_users.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        User = get_user_model()
        query = self.request.GET.get("q", "").strip()
        customers = User.objects.filter(is_staff=False).select_related("account")
        if query:
            customers = customers.filter(
                Q(email__icontains=query)
                | Q(first_name__icontains=query)
                | Q(last_name__icontains=query)
                | Q(account__account_number__icontains=query)
            )
        paginator = Paginator(customers.order_by("-date_joined"), 25)
        context.update({
            "users": paginator.get_page(self.request.GET.get("page", 1)),
            "search_query": query,
        })
        return context


class AdminCustomerDetailView(AdminCapabilityMixin, DetailView):
    capability = "customers"
    template_name = "accounts/admin_customer_detail.html"
    context_object_name = "customer"

    def get_object(self, queryset=None):
        User = get_user_model()
        return get_object_or_404(
            User.objects.filter(is_staff=False).select_related("account"),
            pk=self.kwargs["user_id"],
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        account = getattr(self.object, "account", None)
        context["account"] = account
        if account:
            context["transactions"] = (
                Transaction.objects.filter(
                    Q(sender_account=account) | Q(receiver_account=account)
                )
                .select_related("sender_account__user", "receiver_account__user")
                .order_by("-created_at")[:50]
            )
        else:
            context["transactions"] = []
        context["kyc_supported"] = False
        return context


class AdminTransactionListView(AdminCapabilityMixin, TemplateView):
    capability = "transactions"
    template_name = "accounts/admin_transactions.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        query = self.request.GET.get("q", "").strip()
        transactions = Transaction.objects.select_related(
            "sender_account__user", "receiver_account__user"
        )
        if query:
            transactions = transactions.filter(
                Q(reference__icontains=query)
                | Q(sender_account__account_number__icontains=query)
                | Q(receiver_account__account_number__icontains=query)
                | Q(sender_account__user__email__icontains=query)
                | Q(receiver_account__user__email__icontains=query)
                | Q(sender_account__user__first_name__icontains=query)
                | Q(receiver_account__user__first_name__icontains=query)
                | Q(sender_account__user__last_name__icontains=query)
                | Q(receiver_account__user__last_name__icontains=query)
            )
        paginator = Paginator(transactions.order_by("-created_at"), 25)
        context.update({
            "transactions": paginator.get_page(self.request.GET.get("page", 1)),
            "search_query": query,
            "filter_query": urlencode({"q": query}) if query else "",
            "transaction_status_note": (
                "Only successfully completed transfers are stored in the current schema."
            ),
        })
        return context


class AdminTransactionDetailView(AdminCapabilityMixin, DetailView):
    capability = "transactions"
    template_name = "accounts/admin_transaction_detail.html"
    context_object_name = "transaction"
    slug_field = "reference"
    slug_url_kwarg = "reference"
    queryset = Transaction.objects.select_related(
        "sender_account__user", "receiver_account__user"
    ).prefetch_related("ledger_entries")


class AdminAccountListView(AdminCapabilityMixin, TemplateView):
    capability = "accounts"
    template_name = "accounts/admin_accounts.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["accounts"] = (
            Account.objects.filter(user__is_staff=False)
            .select_related("user")
            .order_by("-created_at")
        )
        return context


class AdminAuditLogListView(AdminCapabilityMixin, TemplateView):
    capability = "audit"
    template_name = "accounts/admin_audit.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        query = self.request.GET.get("q", "").strip()
        events = AdminAuditLog.objects.select_related("actor")
        if query:
            events = events.filter(
                Q(target_account_number__icontains=query)
                | Q(actor__email__icontains=query)
                | Q(action__icontains=query)
            )
        context.update({
            "events": Paginator(events, 25).get_page(
                self.request.GET.get("page", 1)
            ),
            "search_query": query,
        })
        return context
