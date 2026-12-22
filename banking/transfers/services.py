"""transfers/services.py — Atomic transfer business logic.

Single source of truth for transfer validation and execution.
"""

from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q, Sum
from django.utils import timezone

from bank_accounts.models import Account, AccountStatus

from .models import LedgerEntry, Transaction



class TransferError(Exception):
    """Base class for transfer validation failures."""


class ReceiverNotFoundError(TransferError):
    pass


class SelfTransferError(TransferError):
    pass


class TransferPinNotSetError(TransferError):
    pass


class TransferPinInvalidError(TransferError):
    pass


class TransferPinLockedError(TransferError):
    pass


class InsufficientFundsError(TransferError):
    def __init__(self, available: Decimal):
        self.available = available
        super().__init__("Insufficient funds")


@dataclass
class TransferResult:
    transaction: Transaction


TRANSFER_PIN_MAX_ATTEMPTS = 5
TRANSFER_PIN_LOCKOUT = timedelta(minutes=15)


def _check_transfer_pin(user, submitted_pin: str | None) -> TransferError | None:
    if not user.has_transfer_pin:
        return TransferPinNotSetError(
            "Set a transfer PIN in your profile before sending money."
        )

    now = timezone.now()
    had_lockout = bool(user.transfer_pin_locked_until)
    if user.transfer_pin_locked_until and user.transfer_pin_locked_until > now:
        return TransferPinLockedError(
            "Too many incorrect PIN attempts. Try again in 15 minutes or reset your PIN."
        )

    if user.transfer_pin_locked_until:
        user.transfer_pin_locked_until = None
        user.transfer_pin_failed_attempts = 0

    if not user.check_transfer_pin(submitted_pin or ""):
        user.transfer_pin_failed_attempts += 1
        update_fields = ["transfer_pin_failed_attempts"]
        if had_lockout:
            update_fields.append("transfer_pin_locked_until")
        if user.transfer_pin_failed_attempts >= TRANSFER_PIN_MAX_ATTEMPTS:
            user.transfer_pin_locked_until = now + TRANSFER_PIN_LOCKOUT
            update_fields.append("transfer_pin_locked_until")
            error = TransferPinLockedError(
                "Too many incorrect PIN attempts. Try again in 15 minutes or reset your PIN."
            )
        else:
            error = TransferPinInvalidError("The transfer PIN is incorrect.")
        user.save(update_fields=update_fields)
        return error

    if user.transfer_pin_failed_attempts or had_lockout:
        user.transfer_pin_failed_attempts = 0
        user.transfer_pin_locked_until = None
        user.save(update_fields=[
            "transfer_pin_failed_attempts",
            "transfer_pin_locked_until",
        ])
    return None


def execute_transfer(
    sender_account: Account,
    to_account_number: str,
    amount: Decimal,
    note: str = "",
    *,
    transfer_pin: str | None = None,
) -> TransferResult:
    """Move funds from sender to receiver inside one DB transaction.

    Locks both account rows in primary-key order to reduce deadlock risk.
    SQLite does not implement SELECT FOR UPDATE, so real lock contention must
    be verified against PostgreSQL.
    The transfer engine is the single source of truth for validation:
    ALL business-rule validation is done using locked rows.
    """

    if amount <= Decimal("0.00"):
        raise TransferError("Amount must be greater than zero.")

    pin_error = None
    txn = None
    with transaction.atomic():
        # Fetch and lock both rows in one query ordered by primary key. This gives
        # opposite-direction transfers the same account lock order on databases
        # that support row-level locks (notably PostgreSQL).
        locked_accounts = list(
            Account.objects.select_for_update()
            .filter(
                Q(pk=sender_account.pk)
                | Q(account_number=to_account_number)
            )
            .order_by("pk")
        )

        locked_sender = next(
            (account for account in locked_accounts if account.pk == sender_account.pk),
            None,
        )
        if locked_sender is None:
            raise Account.DoesNotExist(
                f"Account with primary key {sender_account.pk} does not exist."
            )

        locked_receiver = next(
            (
                account
                for account in locked_accounts
                if account.account_number == to_account_number
            ),
            None,
        )
        if locked_receiver is None:
            raise ReceiverNotFoundError("No account found with that number.")

        if locked_receiver.pk == locked_sender.pk:
            raise SelfTransferError("You cannot transfer money to your own account.")

        if locked_sender.status == AccountStatus.FROZEN:
            raise TransferError("Frozen accounts cannot send money")

        sender_user = get_user_model().objects.select_for_update().get(
            pk=locked_sender.user_id
        )
        if sender_user.is_frozen:
            raise TransferError("Frozen users cannot transfer money")

        pin_error = _check_transfer_pin(sender_user, transfer_pin)

        if pin_error is None:
            # Frozen receiver accounts must still be able to receive funds.

            # Business rule: no overdraft (existing behavior).
            if locked_sender.balance < amount:
                raise InsufficientFundsError(locked_sender.balance)

            # 1) Create Transaction record.
            txn = Transaction.objects.create(
                sender_account=locked_sender,
                receiver_account=locked_receiver,
                amount=amount,
                note=note or "",
            )

            # 2) Create DEBIT ledger entry for the sender.
            LedgerEntry.objects.create(
                account=locked_sender,
                transaction=txn,
                entry_type=LedgerEntry.EntryType.DEBIT,
                amount=amount,
            )

            # 3) Create CREDIT ledger entry for the receiver.
            LedgerEntry.objects.create(
                account=locked_receiver,
                transaction=txn,
                entry_type=LedgerEntry.EntryType.CREDIT,
                amount=amount,
            )

            # Double-entry conservation check
            debit_total = (
                LedgerEntry.objects.filter(
                    transaction=txn,
                    entry_type=LedgerEntry.EntryType.DEBIT,
                ).aggregate(total=Sum("amount"))["total"]
                or Decimal("0.00")
            )
            credit_total = (
                LedgerEntry.objects.filter(
                    transaction=txn,
                    entry_type=LedgerEntry.EntryType.CREDIT,
                ).aggregate(total=Sum("amount"))["total"]
                or Decimal("0.00")
            )

            if debit_total != credit_total:
                raise TransferError(
                    "Double-entry validation failed: total debits must equal total credits."
                )

            # Keep existing balance column in sync with ledger.
            locked_sender.balance -= amount
            locked_receiver.balance += amount
            locked_sender.save(update_fields=["balance", "updated_at"])
            locked_receiver.save(update_fields=["balance", "updated_at"])

    if pin_error:
        raise pin_error
    return TransferResult(transaction=txn)
