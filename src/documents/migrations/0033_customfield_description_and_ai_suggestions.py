from django.db import migrations
from django.db import models


class Migration(migrations.Migration):
    dependencies = [
        ("documents", "0032_workflowaction_ai_additional_instructions"),
    ]

    operations = [
        migrations.AddField(
            model_name="customfield",
            name="description",
            field=models.TextField(blank=True, verbose_name="description"),
        ),
        migrations.AddField(
            model_name="customfield",
            name="ai_suggestions",
            field=models.BooleanField(
                default=False,
                verbose_name="enable AI suggestions",
            ),
        ),
    ]
