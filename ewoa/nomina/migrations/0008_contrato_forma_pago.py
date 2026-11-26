from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0104_documento_correo_message_id_unique"),
        ("nomina", "0007_entidad_nit"),
    ]

    operations = [
        migrations.AddField(
            model_name="contratoempleado",
            name="forma_pago",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="contratos_nomina",
                to="inventory.formadepago",
                verbose_name="forma de pago",
            ),
        ),
    ]
