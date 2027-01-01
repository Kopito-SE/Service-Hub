import uuid

from django.db import models
from django.db.models import Q

def generate_receipt_number():
    """
    Generate a unique, human-readable receipt number.
    """
    return f"SHR-{uuid.uuid4().hex[:12].upper()}"

class Receipt(models.Model):
    """
    Permanent snapshot of a successfully settled booking payment.

    References to other components are stored as identifiers, not as cross-component foreign keys.
    """
    # Receipt identity
    receipt_number = models.CharField(
        max_length=20,
        unique=True,
        default=generate_receipt_number,
        editable=False
    )

    # External component identifiers.
    # Deliberately not ForeignKeys.
    booking_id = models.PositiveIntegerField(
        unique=True,
        db_index=True
    )

    checkout_id = models.UUIDField(
        unique=True
    )

    # Customer snapshot
    customer_name = models.CharField(
        max_length=150
    )

    customer_email = models.EmailField(
        blank=True
    )

    customer_phone = models.CharField(
        max_length=20,
        blank=True
    )

    # Business snapshot
    business_name = models.CharField(
        max_length=200
    )

    # Service snapshot
    service_name = models.CharField(
        max_length=200
    )

    # Booking snapshot
    appointment_start = models.DateTimeField()
    appointment_end = models.DateTimeField()

    # Payment snapshot
    amount_paid = models.DecimalField(
        max_digits=12,
        decimal_places=2
    )

    currency = models.CharField(
        max_length=3,
        default="KES",
    )

    # Payment method used, e.g. mpesa, cash, cash, bank_transfer.

    payment_method = models.CharField(
        max_length=30
    )

    # Stores payment transaction details.
    # This supports multiple payment contributing to one checkout.

    payment_details = models.JSONField(
        default=list,
        blank=True
    )
    # M-Pesa receipt number, where applicable
    mpesa_receipt_number = models.CharField(
        max_length=30,
        blank=True
    )

    # Timestamp when settlement was completed.
    paid_at = models.DateTimeField()

    # When this receipt was issued
    issued_at = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:
        ordering = ["-issued_at"]

        constraints = [
            models.CheckConstraint(
                condition=Q(amount_paid__gt=0),
                name="receipt_amount_positive",
            ),
        ]

        indexes = [
            models.Index(
                fields=["issued_at"],
                name="receipt_issued_at_idx",
            ),
        ]
    def __str__(self):
        return (
            f"{self.receipt_number} - Booking #{self.booking_id}"
        )
