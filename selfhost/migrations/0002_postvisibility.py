import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("selfhost", "0001_initial")]
    operations = [
        migrations.CreateModel(
            name="PostVisibility",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("visible", "Visible"),
                            ("hidden", "Hidden"),
                            ("archived", "Archived"),
                        ],
                        default="visible",
                        max_length=8,
                    ),
                ),
                ("suppress_newsletter", models.BooleanField(default=False)),
                (
                    "post",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="management_state",
                        to="main.post",
                    ),
                ),
            ],
        ),
    ]
