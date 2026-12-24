from django.db import migrations, models

def mark_existing_stk_payments(apps, schema_editor):
    Payment = apps.get_model("payments", "Payment")

    Payment.objects.filter(
        method="mpesa",
    ).exclude(
        phone_number="",
    ).update(
        mpesa_channel="stk_push"
    )

def reverse_mark_existing_stk_payments(apps, schema_editor):
    Payment = apps.get_model("payments", "Payment")

    Payment.objects.filter(
        mpesa_channel="stk_push"
    ).update(
        mpesa_channel=""
    )

class Migration(migrations.Migration):
    dependencies = [
        ("payments", "0002_alter_payment_recorded_by_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="payment",
            name="mpesa_channel",
            field=models.CharField(
                max_length=20,
                choices=[
                    ("stk_push", "STK Push"),
                    ("paybill", "PayBill"),
                ],
                blank=True,
                default="",
            ),
        ),
        migrations.AddField(
            model_name="payment",
            name="account_reference",
            field=models.CharField(
                max_length=32,
                blank=True,
                null=True,
                unique=True,
                editable=False
            ),
        ),
        migrations.RunPython(
            mark_existing_stk_payments,
            reverse_mark_existing_stk_payments,
        ),
    ]
