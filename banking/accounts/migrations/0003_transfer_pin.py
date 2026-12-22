from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("accounts", "0002_customuser_is_frozen"),
    ]

    operations = [
        migrations.AddField(
            model_name="customuser",
            name="transfer_pin_hash",
            field=models.CharField(blank=True, max_length=128),
        ),
        migrations.AddField(
            model_name="customuser",
            name="transfer_pin_failed_attempts",
            field=models.PositiveSmallIntegerField(default=0),
        ),
        migrations.AddField(
            model_name="customuser",
            name="transfer_pin_locked_until",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
