from rest_framework_simplejwt.token_blacklist.models import (
    BlacklistedToken,
    OutstandingToken,
)


def revoke_all_refresh_tokens(user):
    """
    Blacklist every outstanding refresh token for a user so that existing
    sessions cannot be refreshed after a password change or reset.

    Access tokens already issued remain valid until they expire (15 minutes).
    """
    already_blacklisted = BlacklistedToken.objects.filter(
        token__user=user
    ).values_list("token_id", flat=True)

    tokens = OutstandingToken.objects.filter(user=user).exclude(
        pk__in=already_blacklisted
    )

    BlacklistedToken.objects.bulk_create(
        [BlacklistedToken(token=token) for token in tokens],
        ignore_conflicts=True,
    )
