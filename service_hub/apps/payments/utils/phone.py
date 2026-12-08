
import re


def normalize_phone_number(phone_number: str) -> str:
    """
    Normalize Kenyan phone numbers to the 254XXXXXXXXX format.
    """
    if not phone_number:
        raise ValueError("Phone number is required.")

    digits = re.sub(r"\D", "", str(phone_number))

    if digits.startswith("0") and len(digits) == 10:
        digits = "254" + digits[1:]

    elif digits.startswith("7") and len(digits) == 9:
        digits = "254" + digits

    elif digits.startswith("1") and len(digits) == 9:
        digits = "254" + digits

    if not re.fullmatch(r"254[17]\d{8}", digits):
        raise ValueError("Invalid Kenyan phone number.")

    return digits
