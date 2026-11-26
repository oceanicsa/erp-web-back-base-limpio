# pylint: disable=line-too-long

from django.db import migrations, models


def _add_excluir_plano_banco_si_falta(apps, schema_editor):
    if schema_editor.connection.vendor != "postgresql":
        return
    schema_editor.execute(
        """
        DO $bl$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = 'nomina_concepto_calculado'
                  AND column_name = 'excluir_plano_banco'
            ) THEN
                ALTER TABLE nomina_concepto_calculado
                ADD COLUMN excluir_plano_banco BOOLEAN NOT NULL DEFAULT FALSE;
            END IF;
        END
        $bl$;
        """
    )


class Migration(migrations.Migration):

    dependencies = [
        ("nomina", "0030_nomina_electronica_inc_folio"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddField(
                    model_name="nominaconceptocalculado",
                    name="excluir_plano_banco",
                    field=models.BooleanField(
                        default=False,
                        verbose_name="excluir plano banco",
                    ),
                ),
            ],
            database_operations=[
                migrations.RunPython(
                    _add_excluir_plano_banco_si_falta,
                    migrations.RunPython.noop,
                ),
            ],
        ),
    ]
