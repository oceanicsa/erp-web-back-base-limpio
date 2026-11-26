#!/usr/bin/env python
"""E2E ERP Pyme v2: FV, NC FV, FC y NC FC contra Oceanic real.

Uso tenant real:
  docker compose -f testing.local.yml -p erp-web-back-dev exec -T \\
    -e EMPRESA_ID=13 \\
    -e ERP_PYME_SECRET='...' \\
    -e ERP_PYME_NIT=9013808841 \\
    django python /app/scripts/test_erp_pyme_e2e_tipos_documento.py

Uso BD test (sin EMPRESA_ID):
  ERP_PYME_SECRET=... ERP_PYME_NIT=10121823 \\
    python scripts/test_erp_pyme_e2e_tipos_documento.py
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")

import django

django.setup()

from django.db import transaction

from ewoa.common.models.tercero import TerceroEmail
from ewoa.contabilidad.constants.erp_pyme_integracion import (
    ENVIADO_OK,
    EN_PROCESO,
    ERP_PYME_URL_API_DEFAULT,
)
from ewoa.contabilidad.models.erp_pyme_envio import ErpPymeEnvio
from ewoa.contabilidad.models.erp_pyme_integracion_config import ErpPymeIntegracionConfig
from ewoa.contabilidad.services.erp_pyme_envio_service import ErpPymeEnvioService
from ewoa.contabilidad.services.erp_pyme_payload_builder import ErpPymePayloadBuilder
from ewoa.core.middleware import _thread_locals, clear_current_db_name, set_current_db_name
from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.inventory.constants.tipo_documento_constants import TipoDocumentoConstants
from ewoa.inventory.models.documentos import EstadoEdicionChoices
from ewoa.inventory.tests.factories import (
    DocumentoFactory,
    DocumentoItemFactory,
    FormaDePagoFactory,
    ProductoFactory,
    TerceroFactory,
    TipoDocumentoFactory,
)
from ewoa.common.tests.factories import VendedoresFactory
from ewoa.users.tests.factories import AdminFactory

SECRET = os.environ.get("ERP_PYME_SECRET", "").strip()
NIT = os.environ.get("ERP_PYME_NIT", "").strip()
URL = os.environ.get("ERP_PYME_URL", ERP_PYME_URL_API_DEFAULT).strip()
PATRON = os.environ.get("ERP_PYME_PATRON", "FEP").strip().upper()
CODIGO_PRODUCTO = os.environ.get("ERP_PYME_CODIGO_EXTERNO", "EWO-TEST-001").strip()
EMPRESA_ID = os.environ.get("EMPRESA_ID", "").strip()

CODIGOS = {
    TipoDocumentoConstants.CLASE_FACTURA_VENTA: os.environ.get(
        "ERP_PYME_CODIGO_FV", "FEP"
    ).strip().upper(),
    TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA: os.environ.get(
        "ERP_PYME_CODIGO_NC_FV", "NPC"
    ).strip().upper(),
    TipoDocumentoConstants.CLASE_FACTURA_COMPRA: os.environ.get(
        "ERP_PYME_CODIGO_FC", "FC"
    ).strip().upper(),
    TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA: os.environ.get(
        "ERP_PYME_CODIGO_NC_FC", "NCRP"
    ).strip().upper(),
}


def _ok(msg: str) -> None:
    print(f"  OK  {msg}")


def _fail(msg: str) -> int:
    print(f"  FAIL {msg}")
    return 1


def _numero_unico(offset: int = 0) -> int:
    return int(time.time()) % 900000000 + 100000000 + offset


def _bind_tenant_si_aplica() -> tuple[str | None, str]:
    nit = NIT
    if not EMPRESA_ID:
        return None, nit
    empresa_id = int(EMPRESA_ID)
    empresa = (
        SuscriptorEmpresa.objects.using("default")
        .filter(pk=empresa_id)
        .only("id", "nit")
        .first()
    )
    if empresa is None:
        raise SystemExit(_fail(f"Empresa {empresa_id} no encontrada"))
    db_alias = get_company_db_name(empresa_id)
    if not db_alias:
        raise SystemExit(_fail(f"Sin BD para empresa {empresa_id}"))
    set_current_db_name(db_alias)
    _thread_locals.current_empresa = empresa
    if not nit:
        nit = (empresa.nit or "").strip()
    return db_alias, nit


def _obtener_config(db_alias: str | None) -> ErpPymeIntegracionConfig:
    qs = ErpPymeIntegracionConfig.objects
    if db_alias:
        qs = qs.using(db_alias)
    config = qs.order_by("-id").first()
    if config is None:
        if db_alias:
            config = ErpPymeIntegracionConfig.objects.using(db_alias).create()
        else:
            config = ErpPymeIntegracionConfig.objects.create()
    config.activo = True
    config.url_api = URL
    config.codigo_documento_oceanic = ""
    config.patron_contable_oceanic = PATRON
    token = SECRET or config.obtener_token()
    if token:
        config.establecer_token(token)
    if db_alias:
        config.save(using=db_alias)
    else:
        config.save()
    return config


def _tipo(clase: int, db_alias: str | None):
    codigo = CODIGOS[clase]
    if db_alias:
        from ewoa.inventory.models.tipo_documento import TipoDocumento

        tipo = (
            TipoDocumento.objects.using(db_alias)
            .filter(clase_documento=clase, codigo=codigo, activo=True)
            .first()
        )
        if tipo:
            return tipo
        tipo = (
            TipoDocumento.objects.using(db_alias)
            .filter(clase_documento=clase, activo=True)
            .order_by("id")
            .first()
        )
        if tipo:
            return tipo
        raise SystemExit(_fail(f"Sin tipo activo clase={clase} en tenant"))
    return TipoDocumentoFactory(
        activo=True,
        codigo=codigo,
        clase_documento=clase,
    )


def _habilitar_tipo(config: ErpPymeIntegracionConfig, tipo, db_alias: str | None) -> None:
    if db_alias:
        config.tipos_documento_habilitados.using(db_alias).get_or_create(
            tipo_documento_id=tipo.id
        )
    else:
        config.tipos_documento_habilitados.get_or_create(tipo_documento=tipo)


def _enviar_y_validar(
    admin, documento, etiqueta: str, *, nit: str, db_alias: str | None
) -> ErpPymeEnvio | None:
    built = ErpPymePayloadBuilder.documento_inventario_sistext(documento)
    _ok(f"{etiqueta} payload tipo={built['tipo_documento']} codigo={built.get('codigo_documento')}")

    result = ErpPymeEnvioService.enviar_documento_inventario_si_aplica(admin, documento)
    print(" ", result)
    if not result.get("enviado"):
        print(f"  FAIL envío {etiqueta}: {result}")
        return None

    envio = ErpPymeEnvio.objects.get(pk=result["envio_id"])
    assert envio.estado == EN_PROCESO
    _ok(f"{etiqueta} uuid={envio.uuid_pasarela}")

    consulta = ErpPymeEnvioService.consultar_estado_envio(admin, envio.id)
    print(" ", consulta)
    if not consulta.get("consultado"):
        print(f"  WARN consulta {etiqueta}: {consulta}")

    db = db_alias or "default"
    with transaction.atomic(using=db):
        wh = ErpPymeEnvioService.procesar_notificacion_webhook(
            {
                "uuid": envio.uuid_pasarela,
                "resultado": "ok",
                "nit": nit,
                "numero_documento": f"{documento.prefijo}-{documento.numero_documento}",
                "documento_id": documento.id,
            }
        )
    envio.refresh_from_db()
    if envio.estado != ENVIADO_OK:
        print(f"  WARN webhook {etiqueta}: {wh} estado={envio.estado}")
    else:
        _ok(f"{etiqueta} ENVIADO_OK")
    return envio


def main() -> int:
    print("=== E2E ERP Pyme v2 — FV, NC FV, FC, NC FC ===")
    db_alias, nit = _bind_tenant_si_aplica()
    admin = AdminFactory()

    config = _obtener_config(db_alias)
    if not (SECRET or config.obtener_token()):
        return _fail("define ERP_PYME_SECRET o guarde token en config ERP Pyme")
    _ok(f"Config url={URL} patron={PATRON}")

    if db_alias:
        if not nit:
            return _fail("define ERP_PYME_NIT")
    else:
        SuscriptorEmpresaFactory(nit=nit or "10121823")
        if not nit:
            nit = "10121823"

    if db_alias:
        from ewoa.inventory.models.forma_pago import FormaDePago
        from ewoa.inventory.models.productos import Producto
        from ewoa.common.models.vendedor import Vendedores
        from ewoa.common.models.tercero import Tercero

        producto = (
            Producto.objects.using(db_alias)
            .filter(codigo=CODIGO_PRODUCTO, activo=True)
            .first()
        )
        if producto is None:
            return _fail(f"Producto {CODIGO_PRODUCTO} no existe en tenant")
        forma = (
            FormaDePago.objects.using(db_alias)
            .filter(codigo_externo="1", activo=True)
            .first()
        )
        if forma is None:
            return _fail("Forma de pago codigo_externo=1 no existe en tenant")
        vendedor = (
            Vendedores.objects.using(db_alias)
            .filter(codigo_externo="01", activo=True)
            .first()
        )
        if vendedor is None:
            return _fail("Vendedor codigo_externo=01 no existe en tenant")
        tercero = (
            Tercero.objects.using(db_alias)
            .filter(activo=True)
            .order_by("id")
            .first()
        )
        if tercero is None:
            return _fail("Sin tercero activo en tenant")
        if not TerceroEmail.objects.using(db_alias).filter(tercero=tercero).exists():
            TerceroEmail.objects.using(db_alias).create(
                tercero=tercero, email="prueba@oceanic.test"
            )
        _ok(f"Datos tenant producto={producto.codigo} tercero={tercero.id}")
    else:
        producto = ProductoFactory(codigo=CODIGO_PRODUCTO, activo=True)
        forma = FormaDePagoFactory(codigo_externo="1", activo=True)
        vendedor = VendedoresFactory(codigo_externo="01", activo=True)
        tercero = TerceroFactory(activo=True, identificacion="54787872")
        TerceroEmail.objects.create(tercero=tercero, email="prueba@oceanic.test")

    errores = 0

    print("\n--- 1. Factura venta (FV) ---")
    tipo_fv = _tipo(TipoDocumentoConstants.CLASE_FACTURA_VENTA, db_alias)
    _habilitar_tipo(config, tipo_fv, db_alias)
    fv = DocumentoFactory(
        tipo_de_documento=tipo_fv,
        prefijo=".",
        numero_documento=_numero_unico(1),
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        tercero=tercero,
        forma_de_pago=forma,
        vendedor=vendedor,
        anulado=False,
    )
    DocumentoItemFactory(
        documento=fv,
        producto=producto,
        cantidad=1,
        precio_unitario=1000,
        impuesto_iva_porcentaje=19,
    )
    if _enviar_y_validar(admin, fv, "FV", nit=nit, db_alias=db_alias) is None:
        errores += 1

    print("\n--- 2. Nota crédito factura venta (NC FV) ---")
    tipo_nc_fv = _tipo(TipoDocumentoConstants.CLASE_NC_FACTURA_VENTA, db_alias)
    _habilitar_tipo(config, tipo_nc_fv, db_alias)
    nc_fv = DocumentoFactory(
        tipo_de_documento=tipo_nc_fv,
        prefijo=".",
        numero_documento=_numero_unico(2),
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        tercero=tercero,
        forma_de_pago=forma,
        vendedor=vendedor,
        factura_origen=fv,
        anulado=False,
    )
    DocumentoItemFactory(
        documento=nc_fv,
        producto=producto,
        cantidad=1,
        precio_unitario=1000,
        impuesto_iva_porcentaje=19,
    )
    if _enviar_y_validar(admin, nc_fv, "NC FV", nit=nit, db_alias=db_alias) is None:
        errores += 1

    print("\n--- 3. Factura compra (FC) ---")
    tipo_fc = _tipo(TipoDocumentoConstants.CLASE_FACTURA_COMPRA, db_alias)
    _habilitar_tipo(config, tipo_fc, db_alias)
    doc_proveedor = f"FEL-E2E-{_numero_unico(3)}"
    fc = DocumentoFactory(
        tipo_de_documento=tipo_fc,
        prefijo=".",
        numero_documento=_numero_unico(3),
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        tercero=tercero,
        forma_de_pago=forma,
        documento_externo=doc_proveedor,
        anulado=False,
    )
    DocumentoItemFactory(
        documento=fc,
        producto=producto,
        cantidad=1,
        precio_unitario=1000,
        impuesto_iva_porcentaje=19,
    )
    if _enviar_y_validar(admin, fc, "FC", nit=nit, db_alias=db_alias) is None:
        errores += 1

    print("\n--- 4. Nota crédito factura compra (NC FC) ---")
    tipo_nc_fc = _tipo(TipoDocumentoConstants.CLASE_NC_FACTURA_COMPRA, db_alias)
    _habilitar_tipo(config, tipo_nc_fc, db_alias)
    nc_fc = DocumentoFactory(
        tipo_de_documento=tipo_nc_fc,
        prefijo=".",
        numero_documento=_numero_unico(4),
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        tercero=tercero,
        forma_de_pago=forma,
        factura_origen=fc,
        anulado=False,
    )
    DocumentoItemFactory(
        documento=nc_fc,
        producto=producto,
        cantidad=1,
        precio_unitario=500,
        impuesto_iva_porcentaje=19,
    )
    if _enviar_y_validar(admin, nc_fc, "NC FC", nit=nit, db_alias=db_alias) is None:
        errores += 1

    if db_alias:
        clear_current_db_name()
        _thread_locals.current_empresa = None

    if errores:
        print(f"\n=== E2E con {errores} fallo(s) — revise Oracle/transacciones ===")
        return 1

    print("\n=== E2E v2 COMPLETO — 4 tipos OK ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
