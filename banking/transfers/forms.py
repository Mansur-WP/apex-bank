"""
transfers/forms.py — TransferForm for Phase 3.
"""

from django import forms
from django.core.validators import RegexValidator


class TransferForm(forms.Form):
    to_account_number = forms.CharField(
        label="Recipient account number",
        max_length=32,
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": "Enter 10-digit account number (spaces are okay)",
            "autocomplete": "off",
            "inputmode": "numeric",
            "maxlength": "32",
        }),
    )
    amount = forms.DecimalField(
        label="Amount (NGN)",
        max_digits=12,
        decimal_places=2,
        widget=forms.NumberInput(attrs={
            "class": "form-control",
            "placeholder": "0.00",
            "step": "0.01",
            "min": "0.01",
        }),
    )
    transfer_pin = forms.CharField(
        label="6-digit transfer PIN",
        min_length=6,
        max_length=6,
        validators=[RegexValidator(r"\A[0-9]{6}\Z", "PIN must contain 6 digits.")],
        widget=forms.PasswordInput(attrs={
            "class": "form-control",
            "placeholder": "Enter your transfer PIN",
            "inputmode": "numeric",
            "autocomplete": "off",
            "maxlength": "6",
            "pattern": "[0-9]{6}",
        }),
    )
    note = forms.CharField(
        label="Narration (optional)",
        max_length=200,
        required=False,
        widget=forms.TextInput(attrs={
            "class": "form-control",
            "placeholder": "What's this transfer for?",
        }),
    )

    def clean_to_account_number(self):
        value = "".join(self.cleaned_data["to_account_number"].split())
        if len(value) != 10 or not value.isdigit():
            raise forms.ValidationError(
                "Enter a valid 10-digit account number. Spaces are okay."
            )
        return value

    def clean_amount(self):
        amount = self.cleaned_data.get("amount")
        if amount is not None and amount <= 0:
            raise forms.ValidationError("Amount must be greater than zero.")
        return amount
