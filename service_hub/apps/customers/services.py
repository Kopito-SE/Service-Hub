import re
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.template.defaultfilters import length

from .models import Customer

class CustomerService:
    """
    Handle customer creation, contact normalization,
    and existing customer identification.
    """
    @staticmethod
    def normalize_email(email):
        if not email or not email.strip():
            raise ValidationError({
                "email": "Email address required."
            })
        normalized_email = email.strip().lower()
        validate_email(normalized_email)

        return normalized_email

    @staticmethod
    def normalize_phone_number(phone_number):

        if not phone_number:
            raise ValidationError({
                "phone_number": "Phone number is required."
            })
        # Remove spaces, hyphens and common formatting characters.
        number = re.sub(r"[\s\-()]", "", phone_number)

        if number.startswith("+"):
            number = number[1:]

        if number.startswith("0") and len(number) == 10:
            number = "254" + number[1:]

        if (
            number.startswith("254")
            and len(number) == 12
            and number[3] in ("7", "1")
            and number.isdigit()
        ):
            return "+" + number

        raise ValidationError({
            "phone_number": "Enter a valid Kenyan mobile number."
        })

    @staticmethod
    def _validate_customer_details(*, full_name, email, phone_number):
        if not full_name or not full_name.strip():
            raise ValidationError({
                "full_name": "Full name is required."
            })

        return {
            "full_name": full_name.strip(),
            "email": CustomerService.normalize_email(email),
            "phone_number": CustomerService.normalize_phone_number(
                phone_number
            ),
        }

    @staticmethod
    @transaction.atomic
    def create_guest_customer(*, full_name, email, phone_number):
        """
        Create an independent customer record for a guest checkout
        Multiple guest customer may share the same email or phone
        """
        customer_data = CustomerService._validate_customer_details(
            full_name=full_name,
            email=email,
            phone_number=phone_number
        )

        customer = Customer.objects.create(**customer_data)

        return customer

    @staticmethod
    def create_or_get_customer(*, full_name, email, phone_number):
        """
        Identify an existing customer using both contact details.
        Retained for workflows that explicitly require existing customer identification.
        Guest checkout must not use this.
        """
        customer_data = CustomerService._validate_customer_details(
            full_name=full_name,
            email=email,
            phone_number=phone_number
        )

        full_name = customer_data["full_name"]
        email = customer_data["email"]

        phone_number = customer_data["phone_number"]

        email_matches = list(
            Customer.objects.filter(email=email)[:2]
        )

        phone_matches = list(
            Customer.objects.filter(phone_number=phone_number)[:2]
        )

        if length(email_matches) > 1 or len(phone_matches) > 1:
            raise ValidationError(
                "Customer identity is ambiguous. Manual review is required."
            )

        email_customer = email_matches[0] if email_matches else None
        phone_customer = phone_matches[0] if phone_matches else None

        if email_customer and phone_customer:
            if email_customer.pk != phone_customer.pk:
                raise ValidationError(
                    "The provided email and phone belong to different customer records."
                )
            return email_customer, False

        if email_customer or phone_customer:
            raise ValidationError(
                "One contact detail matches an existing customer, "
                "but the other does not. Customer verification is required."
            )

        customer = Customer.objects.create(
            full_name=full_name,
            email=email,
            phone_number=phone_number
        )

        return customer, True

    @staticmethod
    def get_customer(*, customer_id: int):
        try:
            return Customer.objects.get(pk=customer_id)

        except Customer.DoesNotExist as exc:
            raise ValidationError({
                "customer_id": "The guest customer does not exist."
            }) from exc