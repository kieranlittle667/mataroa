import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("selfhost", "0002_postvisibility")]
    operations = [
        migrations.CreateModel(
            name="LoginAttempt",
            fields=[
                (
                    "key",
                    models.CharField(max_length=64, primary_key=True, serialize=False),
                ),
                ("failures", models.PositiveIntegerField(default=0)),
                (
                    "window_started",
                    models.DateTimeField(
                        db_index=True, default=django.utils.timezone.now
                    ),
                ),
            ],
        ),
    ]
