"""Semilla idempotente RC (CxC) y CE (CxP) en ctp_tipo_comprobante."""

from __future__ import annotations

from django.db import transaction

from ewoa.contabilidad.models.tipo_comprobante import (
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)

CODIGO_RC_CXC = "RC"
CODIGO_CE_CXP = "CE"
CODIGO_CAJA_MENOR = "PG2"
DESC_RC_CXC = "Recibos de Caja"
DESC_CE_CXP = "Comprobantes de Egreso"
CLASE_CXC_CXP = ClaseDocumentoComprobanteChoices.NOTA_CONTABLE


def _manager(using: str | None):
    return (
        TipoComprobante.objects.using(using) if using else TipoComprobante.objects
    )


def _preservar_rc_caja_menor_si_aplica(manager) -> None:
    """
    Si RC es reembolsos caja menor (clase 105) y aún no hay PG2, copia a PG2
    antes de reasignar RC a recibos CxC.
    """
    rc = manager.filter(codigo=CODIGO_RC_CXC).first()
    if rc is None:
        return
    if rc.cxc_recibo_de_caja:
        return
    if rc.clase_documento != ClaseDocumentoComprobanteChoices.REEMBOLSOS_CAJA_MENOR:
        return
    if manager.filter(codigo=CODIGO_CAJA_MENOR).exists():
        return
    desc_base = (rc.descripcion or "Reembolsos Caja Menor").strip()
    desc_menor = f"{desc_base} — {CODIGO_CAJA_MENOR}"
    manager.create(
        codigo=CODIGO_CAJA_MENOR,
        descripcion=desc_menor,
        clase_documento=ClaseDocumentoComprobanteChoices.REEMBOLSOS_CAJA_MENOR,
        activo=rc.activo,
        cxc_recibo_de_caja=False,
        cxp_comprobante_de_egreso=False,
        pos_recibo_ingreso=False,
        pos_recibo_egreso=False,
    )


def _limpiar_flag_exclusivo(
    manager,
    *,
    campo: str,
    registro_id: int,
) -> None:
    manager.filter(**{campo: True}).exclude(pk=registro_id).update(
        **{campo: False}
    )


@transaction.atomic
def asegurar_tipos_comprobante_cxc_cxp(*, using: str | None = None) -> None:
    """
    Garantiza un tipo activo con cxc_recibo_de_caja y otro con
    cxp_comprobante_de_egreso. Idempotente.
    """
    manager = _manager(using)

    if not manager.filter(cxp_comprobante_de_egreso=True, activo=True).exists():
        ce, _created = manager.update_or_create(
            codigo=CODIGO_CE_CXP,
            defaults={
                "descripcion": DESC_CE_CXP,
                "clase_documento": CLASE_CXC_CXP,
                "activo": True,
                "cxc_recibo_de_caja": False,
                "cxp_comprobante_de_egreso": True,
                "pos_recibo_ingreso": False,
                "pos_recibo_egreso": False,
            },
        )
        _limpiar_flag_exclusivo(
            manager, campo="cxp_comprobante_de_egreso", registro_id=ce.pk
        )

    if manager.filter(cxc_recibo_de_caja=True, activo=True).exists():
        return

    _preservar_rc_caja_menor_si_aplica(manager)
    rc, _created = manager.update_or_create(
        codigo=CODIGO_RC_CXC,
        defaults={
            "descripcion": DESC_RC_CXC,
            "clase_documento": CLASE_CXC_CXP,
            "activo": True,
            "cxc_recibo_de_caja": True,
            "cxp_comprobante_de_egreso": False,
            "pos_recibo_ingreso": False,
            "pos_recibo_egreso": False,
        },
    )
    _limpiar_flag_exclusivo(
        manager, campo="cxc_recibo_de_caja", registro_id=rc.pk
    )


def empresa_id_desde_db_alias(connection) -> int | None:
    """Resuelve SuscriptorEmpresa.id desde alias migrate_empresa o NAME."""
    alias = (connection.alias or "").strip()
    if alias.startswith("empresa_"):
        try:
            return int(alias.split("_", 1)[1])
        except (ValueError, IndexError):
            pass

    db_name = (connection.settings_dict.get("NAME") or "").strip()
    if not db_name:
        return None

    try:
        from django.db import connections

        from ewoa.core.services.admin_db_service import AdminDbService

        AdminDbService._ensure_admin_connection()
        conn_name = AdminDbService.ADMIN_DB_NAME
        with connections[conn_name].cursor() as cursor:
            cursor.execute(
                """
                SELECT id
                FROM core_suscriptorempresa
                WHERE bd_schema = %s
                LIMIT 1
                """,
                [db_name],
            )
            row = cursor.fetchone()
            if row:
                return int(row[0])
    except Exception:
        return None
    return None
