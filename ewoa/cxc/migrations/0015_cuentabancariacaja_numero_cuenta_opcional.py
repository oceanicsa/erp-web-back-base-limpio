"""
Migración: numero_cuenta en CuentaBancariaCaja pasa a ser opcional.

- El campo acepta cadena vacía (blank=True, default="").
- El UniqueConstraint se convierte en parcial: solo aplica
  cuando numero_cuenta no está vacío, permitiendo múltiples
  registros sin número de cuenta para el mismo banco/caja.
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("cxc", "0014_remove_bancocaja_uuid_and_more"),
    ]

    operations = [
        # 1. Quitar el constraint absoluto anterior
        migrations.RemoveConstraint(
            model_name="cuentabancariacaja",
            name="cxc_uq_cuenta_banco_numero",
        ),
        # 2. Hacer el campo opcional
        migrations.AlterField(
            model_name="cuentabancariacaja",
            name="numero_cuenta",
            field=models.CharField(
                blank=True,
                default="",
                max_length=50,
                verbose_name="número cuenta",
            ),
        ),
        # 3. Agregar constraint parcial (solo cuando numero_cuenta != "")
        migrations.AddConstraint(
            model_name="cuentabancariacaja",
            constraint=models.UniqueConstraint(
                condition=~models.Q(numero_cuenta=""),
                fields=("banco_caja", "numero_cuenta"),
                name="cxc_uq_cuenta_banco_numero",
            ),
        ),
    ]
