from apps.authentication.tasks import send_authentication_email


class AuthenticationEmailService:

    @staticmethod
    def send_verification_email(*, email, otp):
        subject = "Verify your Service Hub account"

        message = (
            f"Your Service Hub verification code is {otp}.\n\n"
            "This code expires in 10 minutes.\n"
            "If you did not request this, ignore this email."
        )

        send_authentication_email.delay(
            subject=subject,
            message=message,
            recipient=email
        )