# Modelo final: 4 cuentas por fila (spec inp_tipo_inventario_retencion_cuenta_contable)

from django.db import migrations, models
import django.db.models.deletion


CAMPOS_ANTIGUOS = [
    "arrendamiento_retefuente_declarante",
    "arrendamiento_retefuente_no_declarante",
    "arrendamiento_reteica_no_declarante",
    "compra_retefuente_declarante",
    "compra_retefuente_no_declarante",
    "compra_reteica_no_declarante",
    "honorario_retefuente_declarante",
    "honorario_retefuente_no_declarante",
    "honorario_reteica_no_declarante",
    "servicio_retefuente_declarante",
    "servicio_retefuente_no_declarante",
    "servicio_reteica_no_declarante",
    "venta_retefuente_declarante",
    "venta_retefuente_no_declarante",
    "venta_reteica_declarante",
]

CAMPOS_NUEVOS = [
    (
        "cuenta_retefuente_declarante",
        "ti_ret_rf_decl",
        "cuenta retefuente declarante",
    ),
    (
        "cuenta_retefuente_no_declarante",
        "ti_ret_rf_no_decl",
        "cuenta retefuente no declarante",
    ),
    (
        "cuenta_reteica_declarante",
        "ti_ret_ri_decl",
        "cuenta reteica declarante",
    ),
    (
        "cuenta_reteica_no_declarante",
        "ti_ret_ri_no_decl",
        "cuenta reteica no declarante",
    ),
]

CLASES_VENTA = frozenset({1, 2, 3})
CLASES_COMPRA = frozenset({4, 5, 6, 7, 8})

MAPEO_VENTA = {
    "cuenta_retefuente_declarante": "venta_retefuente_declarante_id",
    "cuenta_retefuente_no_declarante": "venta_retefuente_no_declarante_id",
    "cuenta_reteica_declarante": "venta_reteica_declarante_id",
    "cuenta_reteica_no_declarante": None,
}

MAPEO_COMPRA = {
    "cuenta_retefuente_declarante": "compra_retefuente_declarante_id",
    "cuenta_retefuente_no_declarante": "compra_retefuente_no_declarante_id",
    "cuenta_reteica_declarante": None,
    "cuenta_reteica_no_declarante": "compra_reteica_no_declarante_id",
}

MAPEO_SERVICIO = {
    "cuenta_retefuente_declarante": "servicio_retefuente_declarante_id",
    "cuenta_retefuente_no_declarante": "servicio_retefuente_no_declarante_id",
    "cuenta_reteica_declarante": "servicio_reteica_no_declarante_id",
    "cuenta_reteica_no_declarante": "servicio_reteica_no_declarante_id",
}


def _primer_valor_no_nulo(registro, campos_antiguos: list[str]):
    for campo in campos_antiguos:
        valor = getattr(registro, f"{campo}_id", None)
        if valor is not None:
            return valor
    return None


def _tabla_retencion_existe(schema_editor) -> bool:
    return (
        "inp_tipo_inventario_retencion_cuenta_contable"
        in schema_editor.connection.introspection.table_names()
    )


def _columna_retencion_existe(schema_editor, columna: str) -> bool:
    if not _tabla_retencion_existe(schema_editor):
        return False
    with schema_editor.connection.cursor() as cursor:
        descripcion = schema_editor.connection.introspection.get_table_description(
            cursor,
            "inp_tipo_inventario_retencion_cuenta_contable",
        )
    return any(col.name == columna for col in descripcion)


def _retencion_qs(apps, schema_editor):
    Model = apps.get_model("contabilidad", "TipoInventarioRetencionCuentaContable")
    return Model.objects.using(schema_editor.connection.alias)


def ensure_retencion_table(apps, schema_editor):
    """Crea la tabla base si 0011 quedó registrada sin ejecutar el CreateModel."""
    if _tabla_retencion_existe(schema_editor):
        return
    Model = apps.get_model("contabilidad", "TipoInventarioRetencionCuentaContable")
    schema_editor.create_model(Model)


def migrar_campos_retencion(apps, schema_editor):
    if not _tabla_retencion_existe(schema_editor):
        return
    if not _columna_retencion_existe(schema_editor, "compra_retefuente_declarante_id"):
        return

    for registro in _retencion_qs(apps, schema_editor).all():
        if registro.clase_documento in CLASES_VENTA:
            mapeo = MAPEO_VENTA
        elif registro.clase_documento in CLASES_COMPRA:
            mapeo = MAPEO_COMPRA
        else:
            mapeo = MAPEO_SERVICIO

        cambios: dict[str, int | None] = {}
        for campo_nuevo, campo_antiguo in mapeo.items():
            if campo_antiguo is None:
                cambios[f"{campo_nuevo}_id"] = None
            else:
                cambios[f"{campo_nuevo}_id"] = getattr(registro, campo_antiguo, None)

        for nombre, _, _ in CAMPOS_NUEVOS:
            llave = f"{nombre}_id"
            if cambios.get(llave) is None:
                cambios[llave] = _primer_valor_no_nulo(registro, CAMPOS_ANTIGUOS)

        for llave, valor in cambios.items():
            setattr(registro, llave, valor)
        registro.save(update_fields=list(cambios.keys()))


class Migration(migrations.Migration):

    dependencies = [
        ("contabilidad", "0011_tipoinventarioretencioncuentacontable"),
    ]

    operations = [
        migrations.RunPython(ensure_retencion_table, migrations.RunPython.noop),
        *[
            migrations.AddField(
                model_name="tipoinventarioretencioncuentacontable",
                name=nombre,
                field=models.ForeignKey(
                    blank=True,
                    null=True,
                    on_delete=django.db.models.deletion.SET_NULL,
                    related_name=related_name,
                    to="contabilidad.plandecuentas",
                    verbose_name=verbose_name,
                ),
            )
            for nombre, related_name, verbose_name in CAMPOS_NUEVOS
        ],
        migrations.RunPython(migrar_campos_retencion, migrations.RunPython.noop),
        *[
            migrations.RemoveField(
                model_name="tipoinventarioretencioncuentacontable",
                name=campo,
            )
            for campo in CAMPOS_ANTIGUOS
        ],
        migrations.RemoveField(
            model_name="tipoinventarioretencioncuentacontable",
            name="activo",
        ),
    ]
