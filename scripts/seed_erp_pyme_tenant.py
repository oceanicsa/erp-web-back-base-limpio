#!/usr/bin/env python
"""Prepara un tenant ERP para pruebas ERP Pyme v2 (FV, NC FV, FC, NC FC).

Uso (empresa real, p. ej. id 13):
  docker compose -f testing.local.yml -p erp-web-back-dev exec -T \\
    -e EMPRESA_ID=13 \\
    -e ERP_PYME_SECRET='...' \\
    -e ERP_PYME_NIT=9013808841 \\
    django python /app/scripts/seed_erp_pyme_tenant.py

Migraciones previas (si aplica):
  python manage.py migrate core 0020
  python manage.py migrate_empresa <EMPRESA_ID>
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")

import django

django.setup()

from django.db import connections

from ewoa.common.models.tercero import TerceroEmail
from ewoa.contabilidad.constants.erp_pyme_integracion import ERP_PYME_URL_API_DEFAULT
from ewoa.contabilidad.models.erp_pyme_integracion_config import (
    ErpPymeIntegracionConfig,
    ErpPymeTipoDocumentoHabilitado,
)
from ewoa.contabilidad.models.erp_pyme_webhook_index import ErpPymeWebhookIndex
from ewoa.contabilidad.services.erp_pyme_integracion_config_service import (
    ErpPymeIntegracionConfigService,
)
from ewoa.core.middleware import _thread_locals, clear_current_db_name, set_current_db_name
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.forma_pago import FormaDePago
from ewoa.inventory.models.productos import Producto
from ewoa.inventory.models.tipo_documento import TipoDocumento
from ewoa.common.models.vendedor import Vendedores

EMPRESA_ID = int(os.environ.get("EMPRESA_ID", "13"))
SECRET = os.environ.get("ERP_PYME_SECRET", "").strip()
NIT = os.environ.get("ERP_PYME_NIT", "").strip()
URL = os.environ.get("ERP_PYME_URL", ERP_PYME_URL_API_DEFAULT).strip()
PATRON = os.environ.get("ERP_PYME_PATRON", "FEP").strip().upper()
CODIGO_PRODUCTO = os.environ.get("ERP_PYME_CODIGO_EXTERNO", "EWO-TEST-001").strip()

TIPOS_CODIGO_ERP = {
    TipoDocumentoConstants.CLASE_FACTURA_VENTA: os.environ.get(
        "ERP_PYME_CODIGO_FV", "FEP"
    ).strip().upper(),
    TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA: os.environ.get(
        "ERP_PYME_CODIGO_NC_FV", "NCV"
    ).strip().upper(),
    TipoDocumentoConstants.CLASE_FACTURA_COMPRA: os.environ.get(
        "ERP_PYME_CODIGO_FC", "FCP"
    ).strip().upper(),
    TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA: os.environ.get(
        "ERP_PYME_CODIGO_NC_FC", "NCP"
    ).strip().upper(),
}

# Código transacción Oceanic (si difiere del tipo ERP Web)
TIPOS_CODIGO_OCEANIC = {
    TipoDocumentoConstants.CLASE_FACTURA_VENTA: os.environ.get(
        "ERP_PYME_OCEANIC_FV", "FEP"
    ).strip().upper(),
    TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA: os.environ.get(
        "ERP_PYME_OCEANIC_NC_FV", "NPC"
    ).strip().upper(),
    TipoDocumentoConstants.CLASE_FACTURA_COMPRA: os.environ.get(
        "ERP_PYME_OCEANIC_FC", "FC"
    ).strip().upper(),
    TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA: os.environ.get(
        "ERP_PYME_OCEANIC_NC_FC", "NCC"
    ).strip().upper(),
}


def _ok(msg: str) -> None:
    print(f"  OK  {msg}")


def _warn(msg: str) -> None:
    print(f"  WARN {msg}")


def _fail(msg: str) -> int:
    print(f"  FAIL {msg}")
    return 1


def _bind_tenant(empresa_id: int):
    empresa = (
        SuscriptorEmpresa.objects.using("default")
        .filter(pk=empresa_id)
        .only("id", "nit", "bd_schema")
        .first()
    )
    if empresa is None:
        raise SystemExit(_fail(f"Empresa {empresa_id} no existe en Admin DB"))

    db_alias = get_company_db_name(empresa_id)
    if not db_alias:
        raise SystemExit(_fail(f"No se pudo resolver BD para empresa {empresa_id}"))

    set_current_db_name(db_alias)
    _thread_locals.current_empresa = empresa
    return empresa, db_alias


def _asegurar_tipo(db_alias: str, clase: int, codigo: str) -> TipoDocumento | None:
    tipo = (
        TipoDocumento.objects.using(db_alias)
        .filter(clase_documento=clase, codigo=codigo, activo=True)
        .first()
    )
    if tipo:
        _ok(f"Tipo {codigo} clase={clase} id={tipo.id}")
        return tipo

    tipo = (
        TipoDocumento.objects.using(db_alias)
        .filter(clase_documento=clase, activo=True)
        .order_by("id")
        .first()
    )
    if tipo:
        _warn(
            f"No existe tipo codigo={codigo} clase={clase}; "
            f"se usa {tipo.codigo} id={tipo.id}"
        )
        return tipo

    _warn(f"Sin tipo activo clase={clase} codigo={codigo}")
    return None


def _asegurar_producto(db_alias: str) -> None:
    producto = (
        Producto.objects.using(db_alias)
        .filter(codigo=CODIGO_PRODUCTO, activo=True)
        .first()
    )
    if producto:
        _ok(f"Producto {CODIGO_PRODUCTO} id={producto.id}")
        return
    _warn(f"Producto {CODIGO_PRODUCTO} no encontrado; créalo o importa catálogo")


def _asegurar_forma_pago(db_alias: str) -> None:
    forma = (
        FormaDePago.objects.using(db_alias)
        .filter(codigo_externo="1", activo=True)
        .first()
    )
    if forma:
        _ok(f"Forma pago codigo_externo=1 id={forma.id}")
        return
    _warn("Forma de pago con codigo_externo=1 no encontrada")


def _asegurar_vendedor(db_alias: str) -> None:
    vendedor = (
        Vendedores.objects.using(db_alias)
        .filter(codigo_externo="01", activo=True)
        .first()
    )
    if vendedor:
        _ok(f"Vendedor codigo_externo=01 id={vendedor.id}")
        return
    _warn("Vendedor con codigo_externo=01 no encontrado (requerido FV/NC FV)")


def _asegurar_tercero_email(db_alias: str) -> None:
    tercero_id = (
        TerceroEmail.objects.using(db_alias)
        .order_by("id")
        .values_list("tercero_id", flat=True)
        .first()
    )
    if tercero_id:
        _ok(f"Tercero con email id={tercero_id}")
        return
    _warn("Ningún tercero con email; Oceanic puede rechazar envío")


def main() -> int:
    if not SECRET:
        return _fail("define ERP_PYME_SECRET")

    print(f"=== Seed ERP Pyme tenant empresa {EMPRESA_ID} ===")

    empresa, db_alias = _bind_tenant(EMPRESA_ID)
    nit = NIT or (empresa.nit or "").strip()
    if not nit:
        return _fail("define ERP_PYME_NIT o configura nit en SuscriptorEmpresa")
    _ok(f"BD={db_alias} NIT={nit}")

    config = ErpPymeIntegracionConfig.objects.using(db_alias).order_by("-id").first()
    if config is None:
        config = ErpPymeIntegracionConfig.objects.using(db_alias).create()
    config.activo = True
    config.url_api = URL
    config.codigo_documento_oceanic = ""
    config.patron_contable_oceanic = PATRON
    config.establecer_token(SECRET)
    config.save(using=db_alias)
    _ok(f"Config activa url={URL} patron={PATRON} (codigo por tipo)")

    tipos: list[TipoDocumento] = []
    tipos_por_clase: dict[int, TipoDocumento] = {}
    for clase, codigo in TIPOS_CODIGO_ERP.items():
        tipo = _asegurar_tipo(db_alias, clase, codigo)
        if tipo:
            tipos.append(tipo)
            tipos_por_clase[clase] = tipo

    ErpPymeTipoDocumentoHabilitado.objects.using(db_alias).filter(
        config=config
    ).exclude(tipo_documento_id__in=[t.id for t in tipos]).delete()
    for clase, tipo in tipos_por_clase.items():
        codigo_oceanic = TIPOS_CODIGO_OCEANIC.get(clase, "")
        hab, _ = ErpPymeTipoDocumentoHabilitado.objects.using(db_alias).get_or_create(
            config=config,
            tipo_documento_id=tipo.id,
        )
        if codigo_oceanic and codigo_oceanic != (tipo.codigo or "").upper():
            hab.codigo_documento_oceanic = codigo_oceanic
            hab.save(using=db_alias, update_fields=["codigo_documento_oceanic"])
    _ok(
        "Tipos habilitados: "
        + ", ".join(
            f"{t.codigo}->{TIPOS_CODIGO_OCEANIC.get(int(t.clase_documento), t.codigo)}"
            for t in tipos
        )
    )

    _asegurar_producto(db_alias)
    _asegurar_forma_pago(db_alias)
    _asegurar_vendedor(db_alias)
    _asegurar_tercero_email(db_alias)

    try:
        ErpPymeWebhookIndex.objects.using("default").update_or_create(
            empresa_id=empresa.id,
            defaults={"webhook_token": config.webhook_token},
        )
        webhook_url = ErpPymeIntegracionConfigService._webhook_url_publica(config)
        _ok(f"Índice webhook empresa_id={empresa.id}")
        _ok(f"Webhook URL: {webhook_url}")
    except Exception as exc:
        _warn(f"Índice webhook no sincronizado: {exc}")
        _warn("Ejecute: python manage.py migrate core 0020")

    connections[db_alias].close()
    clear_current_db_name()
    _thread_locals.current_empresa = None

    print("\n=== Seed completado ===")
    print("Siguiente paso E2E:")
    print(
        f"  ERP_PYME_SECRET=... ERP_PYME_NIT={nit} EMPRESA_ID={EMPRESA_ID} "
        "python scripts/test_erp_pyme_e2e_tipos_documento.py"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
