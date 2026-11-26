"""Campo es_domicilio en DocumentoPago (pago a domicilio POS / delivery).

Nota: el campo también se introduce en ``0069_domicilio_pos`` (rama paralela).
Esta migración solo asegura la columna en BD; el estado del modelo lo aporta
0069 cuando ambas ramas confluyen (evita DuplicateColumn / FieldError).
"""

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0073_documento_retenciones_tipo_operacion"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            # No tocar el estado: si 0069 ya corrió, el campo existe;
            # si aún no, 0069 lo añadirá al estado en su rama.
            state_operations=[],
            database_operations=[
                migrations.RunSQL(
                    sql=(
                        "ALTER TABLE inm_documento_pago "
                        "ADD COLUMN IF NOT EXISTS es_domicilio boolean "
                        "NOT NULL DEFAULT false;"
                    ),
                    reverse_sql=migrations.RunSQL.noop,
                ),
            ],
        ),
    ]
