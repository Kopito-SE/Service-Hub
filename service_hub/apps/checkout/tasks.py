from celery import shared_task

from apps.checkout.services.expiry_service import CheckoutExpiryService


@shared_task(
    name="apps.checkout.expire_stale_checkouts",
    bind=True,
    max_retries=3,
    default_retry_delay=30,
    ignore_result=False,
)
def expire_stale_checkouts_task(self, limit=100):
    try:
        return CheckoutExpiryService.expire_stale_checkouts(limit=limit)
    except Exception as exc:
        raise self.retry(exc=exc)
