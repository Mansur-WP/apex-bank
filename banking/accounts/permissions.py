"""Role and capability checks for the staff-facing application."""

from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin

ADMIN_CAPABILITIES = {
    "dashboard",
    "customers",
    "accounts",
    "transactions",
    "ledger",
    "audit",
    "freeze_accounts",
}

ROLE_CAPABILITIES = {
    "Super Admin": ADMIN_CAPABILITIES,
    "Finance Admin": {"dashboard", "transactions", "ledger"},
    "Operations Admin": {
        "dashboard", "accounts", "transactions", "ledger", "audit", "freeze_accounts",
    },
    "Support Admin": {"dashboard", "customers", "accounts", "freeze_accounts"},
    "Compliance Admin": {"dashboard", "customers", "transactions", "ledger", "audit"},
    "Auditor": {"dashboard", "customers", "accounts", "transactions", "ledger", "audit"},
}


def has_admin_capability(user, capability):
    return capability in get_admin_capabilities(user)


def get_admin_capabilities(user):
    if not user.is_authenticated or not user.is_staff:
        return set()
    if user.is_superuser:
        return set(ADMIN_CAPABILITIES)

    assigned_groups = set(user.groups.values_list("name", flat=True))
    assigned_roles = assigned_groups.intersection(ROLE_CAPABILITIES)
    if not assigned_groups:
        return set(ADMIN_CAPABILITIES)
    capabilities = set()
    for role in assigned_roles:
        capabilities.update(ROLE_CAPABILITIES[role])
    return capabilities


class AdminCapabilityMixin(LoginRequiredMixin, UserPassesTestMixin):
    login_url = "/accounts/login/"
    capability = "dashboard"

    def test_func(self):
        return has_admin_capability(self.request.user, self.capability)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["admin_capabilities"] = get_admin_capabilities(self.request.user)
        return context


class CustomerOnlyMixin(LoginRequiredMixin, UserPassesTestMixin):
    login_url = "/accounts/login/"

    def test_func(self):
        return not self.request.user.is_staff
