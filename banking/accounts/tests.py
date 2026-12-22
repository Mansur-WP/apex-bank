"""
accounts/tests.py — Authentication and dashboard access tests.
"""

from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from .models import AdminAuditLog

User = get_user_model()


class AuthFlowTests(TestCase):
    def test_register_login_dashboard_logout(self):
        register_url = reverse("register")
        response = self.client.post(
            register_url,
            {
                "first_name": "Tayo",
                "last_name": "Ade",
                "email": "tayo@apex.test",
                "password1": "SecurePass123!",
                "password2": "SecurePass123!",
            },
        )
        self.assertRedirects(response, reverse("dashboard"))

        user = User.objects.get(email="tayo@apex.test")
        self.assertEqual(user.account.balance, Decimal("10000.00"))

        self.client.logout()
        login_ok = self.client.login(email="tayo@apex.test", password="SecurePass123!")
        self.assertTrue(login_ok)

        dash = self.client.get(reverse("dashboard"))
        self.assertEqual(dash.status_code, 200)
        self.assertContains(dash, "₦10,000.00")

        logout = self.client.post(reverse("logout"))
        self.assertRedirects(logout, "/accounts/login/")

    def test_dashboard_requires_login(self):
        response = self.client.get(reverse("dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response.url)


class AdminDashboardTests(TestCase):
    def setUp(self):
        self.staff = User.objects.create_user(
            email="admin@apex.test",
            password="SecurePass123!",
            first_name="Admin",
            last_name="Staff",
            is_staff=True,
        )
        self.customer = User.objects.create_user(
            email="customer@apex.test",
            password="SecurePass123!",
            first_name="Customer",
            last_name="Apex",
        )
        self.client.force_login(self.staff)

    def test_dashboard_renders_and_account_actions_are_available(self):
        response = self.client.get(reverse("admin_dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'action="/admin-dashboard/freeze/"')
        self.assertContains(response, 'action="/admin-dashboard/unfreeze/"')

        freeze_response = self.client.post(
            reverse("freeze_account"),
            {"account_number": self.customer.account.account_number},
        )
        self.assertRedirects(freeze_response, reverse("admin_dashboard"))
        self.customer.account.refresh_from_db()
        self.assertEqual(self.customer.account.status, "frozen")

        unfreeze_response = self.client.post(
            reverse("unfreeze_account"),
            {"account_number": self.customer.account.account_number},
        )
        self.assertRedirects(unfreeze_response, reverse("admin_dashboard"))
        self.customer.account.refresh_from_db()
        self.assertEqual(self.customer.account.status, "active")
        self.assertEqual(AdminAuditLog.objects.count(), 2)
        self.assertEqual(
            AdminAuditLog.objects.filter(actor=self.staff).count(),
            2,
        )

    def test_staff_is_redirected_to_admin_and_customer_routes_are_blocked(self):
        response = self.client.get(reverse("dashboard"))
        self.assertRedirects(response, reverse("admin_dashboard"))
        self.assertEqual(self.client.get(reverse("transfer")).status_code, 403)
        self.assertEqual(
            self.client.get(reverse("verify_recipient")).status_code,
            403,
        )
        self.assertEqual(self.client.get(reverse("my_ledger")).status_code, 403)

    def test_admin_dashboard_does_not_count_staff_as_customers(self):
        response = self.client.get(reverse("admin_dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["total_customers"], 1)
        self.assertNotContains(response, "Personal wallet")

    def test_customer_search_and_detail_pages_show_customer_data(self):
        response = self.client.get(
            reverse("admin_users"),
            {"q": self.customer.account.account_number},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.customer.email)
        self.assertNotIn(self.staff, list(response.context["users"]))

        detail = self.client.get(
            reverse("admin_customer_detail", args=[self.customer.pk])
        )
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, self.customer.account.account_number)
        self.assertContains(detail, "KYC data and document review are not implemented")

    def test_staff_profile_has_no_customer_bank_tools(self):
        response = self.client.get(reverse("profile"))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Bank Account")
        self.assertNotContains(response, "Transfer PIN")
        self.assertEqual(
            self.client.post(reverse("set_transfer_pin"), {}).status_code,
            403,
        )

    def test_role_group_restricts_admin_capabilities(self):
        finance_role = Group.objects.create(name="Finance Admin")
        self.staff.groups.add(finance_role)

        self.assertEqual(self.client.get(reverse("admin_dashboard")).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin_transactions")).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin_users")).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin_accounts")).status_code, 403)
        self.assertEqual(self.client.get(reverse("admin_audit")).status_code, 403)

    def test_staff_with_unrecognized_group_gets_no_admin_capabilities(self):
        unknown_group = Group.objects.create(name="Temporary Staff")
        self.staff.groups.add(unknown_group)

        self.assertEqual(self.client.get(reverse("admin_dashboard")).status_code, 403)

    def test_auditor_role_is_read_only(self):
        auditor_role = Group.objects.create(name="Auditor")
        self.staff.groups.add(auditor_role)

        self.assertEqual(self.client.get(reverse("admin_audit")).status_code, 200)
        self.assertEqual(self.client.get(reverse("admin_transactions")).status_code, 200)
        self.assertEqual(self.client.get(reverse("freeze_account")).status_code, 403)

    def test_recorded_customer_transfer_is_searchable_and_reviewable(self):
        from transfers.services import execute_transfer

        receiver = User.objects.create_user(
            email="receiver@apex.test",
            password="SecurePass123!",
            first_name="Transfer",
            last_name="Receiver",
        )
        self.customer.set_transfer_pin("246810")
        self.customer.save(update_fields=[
            "transfer_pin_hash",
            "transfer_pin_failed_attempts",
            "transfer_pin_locked_until",
        ])
        transaction = execute_transfer(
            self.customer.account,
            receiver.account.account_number,
            Decimal("125.50"),
            transfer_pin="246810",
        ).transaction

        response = self.client.get(
            reverse("admin_transactions"),
            {"q": transaction.reference},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, transaction.reference)
        self.assertContains(response, "Completed")

        detail = self.client.get(
            reverse("admin_transaction_detail", args=[transaction.reference])
        )
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "DEBIT")
        self.assertContains(detail, "CREDIT")

    def test_staff_login_redirects_to_admin_dashboard(self):
        self.client.logout()
        response = self.client.post(
            reverse("login"),
            {"username": "admin@apex.test", "password": "SecurePass123!"},
        )
        self.assertRedirects(response, reverse("admin_dashboard"))


class TransferPinSetupTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="pin-user@apex.test",
            password="SecurePass123!",
            first_name="Pin",
            last_name="User",
        )
        self.client.force_login(self.user)

    def test_user_can_set_pin_after_confirming_password(self):
        response = self.client.post(
            reverse("set_transfer_pin"),
            {
                "current_password": "SecurePass123!",
                "pin": "246810",
                "pin_confirmation": "246810",
            },
        )

        self.assertRedirects(response, reverse("profile"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.has_transfer_pin)
        self.assertNotEqual(self.user.transfer_pin_hash, "246810")
        self.assertTrue(self.user.check_transfer_pin("246810"))
        profile_response = self.client.get(reverse("profile"))
        self.assertContains(profile_response, "Change Transfer PIN")

    def test_pin_must_match_and_current_password_must_be_correct(self):
        response = self.client.post(
            reverse("set_transfer_pin"),
            {
                "current_password": "wrong-password",
                "pin": "246810",
                "pin_confirmation": "135790",
            },
        )

        self.assertRedirects(response, reverse("profile"))
        self.user.refresh_from_db()
        self.assertFalse(self.user.has_transfer_pin)
