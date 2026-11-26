from decimal import Decimal

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("inventory", "0101_merge_20260825_1715"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddField(
                    model_name="documento",
                    name="valor_flete",
                    field=models.DecimalField(
                        decimal_places=6,
                        default=Decimal("0"),
                        help_text=(
                            "Cargo de flete en cabecera (mismo modelo que bolsas: "
                            "suma a tot_gran_total)."
                        ),
                        max_digits=20,
                        verbose_name="valor flete",
                    ),
                ),
            ],
            database_operations=[
                migrations.RunSQL(
                    sql=(
                        "ALTER TABLE inm_documento "
                        "ADD COLUMN IF NOT EXISTS valor_flete "
                        "numeric(20, 6) DEFAULT 0 NOT NULL;"
                    ),
                    reverse_sql=(
                        "ALTER TABLE inm_documento "
                        "DROP COLUMN IF EXISTS valor_flete;"
                    ),
                ),
            ],
        ),
    ]
