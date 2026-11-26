# Alineación ccm_recibo_cuenta_bancaria con especificación (cuenta + valor_recibido).
# Si había filas antiguas, se eliminan (el esquema anterior no es migrable sin datos).

from decimal import Decimal

import django.core.validators
import django.db.models.deletion
from django.db import migrations, models


def _vaciar_recibos_cuenta_bancaria(apps, schema_editor):
    # Usar la BD de esta migración: sin .using(), el router manda el ORM a
    # default (no hay usuario en migrate/migrate_empresa) y el DELETE falla
    # con "relation ... does not exist" en la BD equivocada.
    ReciboCuentaBancaria = apps.get_model("cxc", "ReciboCuentaBancaria")
    alias = schema_editor.connection.alias
    ReciboCuentaBancaria.objects.using(alias).all().delete()


class Migration(migrations.Migration):

    dependencies = [
        ("cxc", "0003_consecutivonotacreditocxc"),
    ]

    operations = [
        migrations.RunPython(_vaciar_recibos_cuenta_bancaria, migrations.RunPython.noop),
        migrations.RemoveField(
            model_name="recibocuentabancaria",
            name="descripcion",
        ),
        migrations.RemoveField(
            model_name="recibocuentabancaria",
            name="estado",
        ),
        migrations.RemoveField(
            model_name="recibocuentabancaria",
            name="fecha",
        ),
        migrations.RemoveField(
            model_name="recibocuentabancaria",
            name="tabla",
        ),
        migrations.AddField(
            model_name="recibocuentabancaria",
            name="cuenta_bancaria_caja",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.RESTRICT,
                related_name="recibos_detalle",
                to="cxc.cuentabancariacaja",
                verbose_name="cuenta bancaria / caja",
            ),
        ),
        migrations.AddField(
            model_name="recibocuentabancaria",
            name="valor_recibido",
            field=models.DecimalField(
                decimal_places=6,
                max_digits=20,
                validators=[
                    django.core.validators.MinValueValidator(Decimal("0.000001"))
                ],
                verbose_name="valor recibido",
            ),
        ),
    ]
