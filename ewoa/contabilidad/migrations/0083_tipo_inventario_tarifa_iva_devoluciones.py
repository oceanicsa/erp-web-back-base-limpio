"""Cuenta de devoluciones por tarifa IVA en tipo inventario."""

from django.db import migrations, models
import django.db.models.deletion

TABLA_TARIFA = "inp_tipo_inventario_tarifa_iva_cuenta_contable"
TABLA_REGISTRO = "inp_tipo_inventario_cuenta_contable"
COL_DEVOLUCIONES = "cuenta_contable_devoluciones_id"
COL_PUENTE = "cuenta_contable_devoluciones_descuentos_id"


def _tabla_existe(connection, tabla: str) -> bool:
    return tabla in set(connection.introspection.table_names())


def _columna_existe(connection, tabla: str, columna: str) -> bool:
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT 1
            FROM information_schema.columns
            WHERE table_schema = current_schema()
              AND table_name = %s
              AND column_name = %s
            LIMIT 1
            """,
            [tabla, columna],
        )
        return cursor.fetchone() is not None


def aplicar_columna_y_backfill(apps, schema_editor):
    """
    Añade la columna y copia la puente del registro padre.

    Si el tenant aún no tiene tablas de tipo inventario (historial incompleto),
    no hace nada en BD; el estado de migraciones sigue al día.
    """
    connection = schema_editor.connection
    if not _tabla_existe(connection, TABLA_TARIFA):
        return
    if not _columna_existe(connection, TABLA_TARIFA, COL_DEVOLUCIONES):
        with connection.cursor() as cursor:
            cursor.execute(
                f"""
                ALTER TABLE {TABLA_TARIFA}
                ADD COLUMN {COL_DEVOLUCIONES} bigint NULL
                REFERENCES ctp_plan_de_cuentas(id)
                ON DELETE CASCADE DEFERRABLE INITIALLY DEFERRED
                """
            )
    if not _tabla_existe(connection, TABLA_REGISTRO):
        return
    if not _columna_existe(connection, TABLA_REGISTRO, COL_PUENTE):
        return
    with connection.cursor() as cursor:
        cursor.execute(
            f"""
            UPDATE {TABLA_TARIFA} t
            SET {COL_DEVOLUCIONES} = r.{COL_PUENTE}
            FROM {TABLA_REGISTRO} r
            WHERE t.tipo_inventario_cuenta_id = r.id
              AND t.{COL_DEVOLUCIONES} IS NULL
              AND r.{COL_PUENTE} IS NOT NULL
            """
        )


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0082_sembrar_tipos_comprobante_cxc_cxp"),
    ]

    operations = [
        migrations.SeparateDatabaseAndState(
            state_operations=[
                migrations.AddField(
                    model_name="tipoinventariotarifaivacuentacontable",
                    name="cuenta_contable_devoluciones",
                    field=models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="tipos_inventario_tarifa_iva_devoluciones",
                        to="contabilidad.plandecuentas",
                        verbose_name="cuenta contable devoluciones",
                    ),
                ),
            ],
            database_operations=[
                migrations.RunPython(
                    aplicar_columna_y_backfill,
                    migrations.RunPython.noop,
                ),
            ],
        ),
    ]
