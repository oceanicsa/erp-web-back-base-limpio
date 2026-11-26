"""Alinea default y datos de mostrar_tipo_operacion_dian_en_movimiento.

El AddField histórico (0063) usó default=True; el modelo ahora usa False y el
seed SQL de poblar_tipos_documento también. Esta migración:
- altera el default del campo a False
- pone False en tipos existentes (el seed / ON CONFLICT sigue siendo la fuente
  de verdad para maestros tras re-ejecutar poblar_tipos_documento)
"""

from django.db import migrations, models


def set_mostrar_tipo_operacion_false(apps, schema_editor):
    TipoDocumento = apps.get_model("inventory", "TipoDocumento")
    TipoDocumento.objects.using(schema_editor.connection.alias).update(
        mostrar_tipo_operacion_dian_en_movimiento=False
    )


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0085_quitar_gastos_financieros_catalogo"),
    ]

    operations = [
        migrations.AlterField(
            model_name="tipodocumento",
            name="mostrar_tipo_operacion_dian_en_movimiento",
            field=models.BooleanField(
                default=False,
                help_text=(
                    "Si está desactivado, el movimiento no muestra el campo pero "
                    "usa el tipo de operación DIAN configurado en este tipo de documento."
                ),
                verbose_name="Mostrar tipo de operación DIAN en movimientos",
            ),
        ),
        migrations.RunPython(
            set_mostrar_tipo_operacion_false,
            migrations.RunPython.noop,
        ),
    ]
