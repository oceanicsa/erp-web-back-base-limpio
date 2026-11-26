# Token en URL webhook (patrón Wompi/QR).

import uuid

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0063_erp_pyme_integracion"),
        ("contabilidad", "0068_erp_pyme_v2_webhook"),
    ]

    operations = [
        migrations.AddField(
            model_name="erppymeintegracionconfig",
            name="webhook_token",
            field=models.UUIDField(
                db_index=True,
                default=uuid.uuid4,
                editable=False,
                unique=True,
                verbose_name="token URL webhook",
            ),
        ),
    ]
