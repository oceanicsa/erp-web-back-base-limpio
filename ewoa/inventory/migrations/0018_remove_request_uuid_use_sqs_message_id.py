# Generated manually for removing request_uuid and using sqs_message_id instead

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0017_add_company_id_request_uuid_to_faclatam_peticion"),
    ]

    operations = [
        # Eliminar índice de request_uuid
        migrations.RemoveIndex(
            model_name="faclatampeticion",
            name="inventory_f_request_idx",
        ),
        # Eliminar campo request_uuid
        migrations.RemoveField(
            model_name="faclatampeticion",
            name="request_uuid",
        ),
        # Hacer sqs_message_id único e indexado
        migrations.AlterField(
            model_name="faclatampeticion",
            name="sqs_message_id",
            field=models.CharField(
                blank=True,
                db_index=True,
                help_text="ID del mensaje en SQS (usado para identificar la petición en callbacks)",
                max_length=100,
                null=True,
                unique=True,
                verbose_name="SQS Message ID",
            ),
        ),
        # Agregar índice explícito para sqs_message_id (aunque ya tiene db_index=True)
        migrations.AddIndex(
            model_name="faclatampeticion",
            index=models.Index(fields=["sqs_message_id"], name="inventory_f_sqs_msg_idx"),
        ),
    ]

