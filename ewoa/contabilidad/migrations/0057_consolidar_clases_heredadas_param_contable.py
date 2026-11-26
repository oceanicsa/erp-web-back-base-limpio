"""
Consolida filas legacy DS/NC/ND → FV/FC y alinea choices/CheckConstraint de retención.

Tras la herencia única, la API solo parametriza FV/FC. Filas históricas con
clase documento heredable (DS, NC, ND, nota ajuste DS) se migran a la clase
base; si ya existe la fila base, se elimina la legacy.
"""

from __future__ import annotations

from django.db import migrations, models
from django.db.models import Q


# Clase heredable → clase base (espejo de CLASE_BASE_CUENTA_CONTABILIDAD).
_CLASE_BASE = {
    7: 4,  # Documento Soporte → FC
    2: 1,  # NC FV → FV
    3: 1,  # ND FV → FV
    5: 4,  # NC FC → FC
    6: 4,  # ND FC → FC
    8: 4,  # Nota ajuste DS → FC
}


def _consolidar_sql(schema_editor, *, table: str, fk_column: str) -> None:
    """
    Actualiza clase_documento a la base; si ya existe la fila base, borra legacy.

    Usa SQL directo para no depender de nombres históricos de FK en el ORM.
    """
    connection = schema_editor.connection
    legacy = list(_CLASE_BASE.keys())
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT id, {fk_column}, clase_documento FROM {table} "
            f"WHERE clase_documento = ANY(%s)",
            [legacy],
        )
        filas = cursor.fetchall()
        for row_id, fk_value, clase in filas:
            clase_base = _CLASE_BASE[int(clase)]
            cursor.execute(
                f"SELECT id FROM {table} "
                f"WHERE {fk_column} = %s AND clase_documento = %s AND id <> %s",
                [fk_value, clase_base, row_id],
            )
            if cursor.fetchone():
                cursor.execute(f"DELETE FROM {table} WHERE id = %s", [row_id])
            else:
                cursor.execute(
                    f"UPDATE {table} SET clase_documento = %s WHERE id = %s",
                    [clase_base, row_id],
                )


def consolidar_parametrizaciones(apps, schema_editor):
    _consolidar_sql(
        schema_editor,
        table="ttp_forma_pago_cuenta_contable",
        fk_column="forma_pago_id",
    )
    _consolidar_sql(
        schema_editor,
        table="inp_tipo_inventario_cuenta_contable",
        fk_column="tipo_inventario_id",
    )
    _consolidar_sql(
        schema_editor,
        table="inp_tipo_inventario_retencion_cuenta_contable",
        fk_column="grupo_id",
    )


def noop_reverse(apps, schema_editor):
    """No se revierten filas consolidadas (pérdida de distinción legacy)."""


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0056_merge_20260727_1524"),
    ]

    operations = [
        migrations.RunPython(consolidar_parametrizaciones, noop_reverse),
        migrations.AlterField(
            model_name="tipoinventarioretencioncuentacontable",
            name="clase_documento",
            field=models.SmallIntegerField(
                choices=[
                    (1, "Factura venta"),
                    (4, "Factura compra"),
                ],
                db_index=True,
                verbose_name="clase de documento",
            ),
        ),
        migrations.RemoveConstraint(
            model_name="tipoinventarioretencioncuentacontable",
            name="chk_inp_ti_ret_clase_documento",
        ),
        migrations.AddConstraint(
            model_name="tipoinventarioretencioncuentacontable",
            constraint=models.CheckConstraint(
                check=Q(clase_documento__in=[1, 4]),
                name="chk_inp_ti_ret_clase_documento",
            ),
        ),
    ]
