"""transfers/views_ledger.py — Ledger audit and user ledger views."""

from django.core.exceptions import ObjectDoesNotExist
from django.core.paginator import Paginator

from django.shortcuts import redirect, render
from django.views import View

from accounts.permissions import (
    AdminCapabilityMixin,
    CustomerOnlyMixin,
    get_admin_capabilities,
)

from .models import LedgerEntry


def _get_logged_in_account(request):
    """Return the bank account tied to the current user, or None."""
    try:
        return request.user.account
    except ObjectDoesNotExist:
        return None


class LedgerAuditView(AdminCapabilityMixin, View):
    """Staff-only: show all ledger entries across the platform."""

    capability = "ledger"
    template_name = "transfers/ledger_entries.html"

    def get(self, request):
        page_number = request.GET.get("page", 1)
        qs = (
            LedgerEntry.objects.select_related("transaction", "account")
            .all()
            .order_by("-created_at")
        )
        paginator = Paginator(qs, 15)
        page_obj = paginator.get_page(page_number)

        return render(
            request,
            self.template_name,
            {
                "scope": "admin",
                "rows": page_obj.object_list,
                "page_obj": page_obj,
                "total_count": qs.count(),
                "account": None,
                "filter_query": "",
                "admin_capabilities": get_admin_capabilities(request.user),
            },
        )


class MyLedgerEntriesView(CustomerOnlyMixin, View):
    """User: show only ledger entries affecting the user's account."""

    template_name = "transfers/ledger_entries.html"

    def get(self, request):
        account = _get_logged_in_account(request)
        if account is None:
            return redirect("dashboard")

        page_number = request.GET.get("page", 1)
        qs = (
            LedgerEntry.objects.select_related("transaction", "account")
            .filter(account=account)
            .order_by("-created_at")
        )
        paginator = Paginator(qs, 15)
        page_obj = paginator.get_page(page_number)

        return render(
            request,
            self.template_name,
            {
                "scope": "user",
                "rows": page_obj.object_list,
                "page_obj": page_obj,
                "total_count": qs.count(),
                "account": account,
                "filter_query": "",
            },
        )
