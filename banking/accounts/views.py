"""
accounts/views.py — Auth, dashboard, profile, and admin views.
"""

from django.contrib import messages
from django.core.exceptions import ObjectDoesNotExist
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import redirect, render
from django.urls import reverse_lazy
from django.views import View
from django.views.generic import CreateView, TemplateView

from transfers.selectors import get_recent_transactions

from .forms import LoginForm, RegistrationForm, TransferPinForm
from .permissions import CustomerOnlyMixin, get_admin_capabilities


class RegisterView(CreateView):
    form_class = RegistrationForm
    template_name = "accounts/register.html"
    success_url = reverse_lazy("dashboard")

    def form_valid(self, form):
        response = super().form_valid(form)
        login(self.request, self.object)
        messages.success(
            self.request,
            f"Welcome to Apex, {self.object.get_short_name()}! Your account is ready.",
        )
        return response

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("dashboard")
        return super().dispatch(request, *args, **kwargs)


class CustomLoginView(LoginView):
    form_class = LoginForm
    template_name = "accounts/login.html"
    redirect_authenticated_user = True

    def get_success_url(self):
        if self.request.user.is_staff:
            return reverse_lazy("admin_dashboard")
        return super().get_success_url()


class CustomLogoutView(LogoutView):
    pass


class DashboardView(LoginRequiredMixin, TemplateView):
    template_name = "accounts/dashboard.html"
    login_url = "/accounts/login/"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and request.user.is_staff:
            return redirect("admin_dashboard")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["user"] = self.request.user
        try:
            account = self.request.user.account
            context["account"] = account

            context["recent_transactions"] = get_recent_transactions(account, limit=5)
        except ObjectDoesNotExist:
            context["account"] = None
            context["recent_transactions"] = []

        return context


class ProfileView(LoginRequiredMixin, TemplateView):
    template_name = "accounts/profile.html"
    login_url = "/accounts/login/"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["pw_form"] = PasswordChangeForm(self.request.user)
        is_customer = not self.request.user.is_staff
        context["is_customer"] = is_customer
        if not is_customer:
            context["admin_capabilities"] = get_admin_capabilities(self.request.user)
        context["transfer_pin_set"] = (
            self.request.user.has_transfer_pin if is_customer else False
        )
        if is_customer:
            try:
                context["account"] = self.request.user.account
            except ObjectDoesNotExist:
                context["account"] = None
        return context


class SetTransferPinView(CustomerOnlyMixin, View):
    def post(self, request):
        form = TransferPinForm(request.user, request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, "Your transfer PIN has been set.")
        else:
            for field_errors in form.errors.values():
                for error in field_errors:
                    messages.error(request, error)
        return redirect("profile")


class ChangePasswordView(LoginRequiredMixin, View):
    login_url = "/accounts/login/"

    def post(self, request):
        form = PasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            form.save()
            update_session_auth_hash(request, form.user)
            messages.success(request, "Password changed successfully.")
        else:
            for field_errors in form.errors.values():
                for error in field_errors:
                    messages.error(request, error)
        return redirect("profile")