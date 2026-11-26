#!/usr/bin/env python
"""Prueba E2E ERP Web → Oceanic (servicios Django + API real).

Uso (docker testing.local.yml):
  ERP_PYME_SECRET=... ERP_PYME_NIT=10121823 \\
    python scripts/test_erp_pyme_e2e_flujo.py
"""
from __future__ import annotations

import os
import sys
import time

if "/app" not in sys.path:
    sys.path.insert(0, "/app")

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.test")

import django

django.setup()

from ewoa.contabilidad.constants.erp_pyme_integracion import (
    ENVIADO_OK,
    EN_PROCESO,
    ERP_PYME_URL_API_DEFAULT,
)
from ewoa.contabilidad.models.erp_pyme_envio import ErpPymeEnvio
from ewoa.contabilidad.models.erp_pyme_integracion_config import ErpPymeIntegracionConfig
from ewoa.contabilidad.services.erp_pyme_envio_service import ErpPymeEnvioService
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
NIT = os.environ.get("ERP_PYME_NIT", "10121823").strip()
URL = os.environ.get("ERP_PYME_URL", ERP_PYME_URL_API_DEFAULT).strip()
CODIGO_DOC = os.environ.get("ERP_PYME_CODIGO_DOC", "FEP")
PATRON = os.environ.get("ERP_PYME_PATRON", "FEP")
CODIGO_PRODUCTO = os.environ.get("ERP_PYME_CODIGO_EXTERNO", "EWO-TEST-001")


def _ok(msg: str) -> None:
    print(f"  OK  {msg}")


def _fail(msg: str) -> int:
    print(f"  FAIL {msg}")
    return 1


def main() -> int:
    if not SECRET:
        return _fail("define ERP_PYME_SECRET")

    print("=== E2E ERP Pyme — flujo primer documento ===")
    admin = AdminFactory()

    config = ErpPymeIntegracionConfig.objects.first()
    if config is None:
        config = ErpPymeIntegracionConfig.objects.create()
    config.activo = True
    config.url_api = URL
    config.codigo_documento_oceanic = CODIGO_DOC
    config.patron_contable_oceanic = PATRON
    config.establecer_token(SECRET)
    config.save()
    _ok(f"Config activa url={URL} doc={CODIGO_DOC} patron={PATRON}")

    SuscriptorEmpresaFactory(nit=NIT)
    _ok(f"Empresa NIT={NIT}")

    tipo = TipoDocumentoFactory(
        activo=True,
        codigo=CODIGO_DOC,
        clase_documento=TipoDocumentoConstants.CLASE_FACTURA_VENTA,
    )
    config.tipos_documento_habilitados.get_or_create(tipo_documento=tipo)
    _ok(f"Tipo documento habilitado id={tipo.id} codigo={tipo.codigo}")

    producto = ProductoFactory(codigo=CODIGO_PRODUCTO, activo=True)
    forma = FormaDePagoFactory(codigo_externo="1", activo=True)
    vendedor = VendedoresFactory(codigo_externo="01", activo=True)
    tercero = TerceroFactory(activo=True, identificacion="54787872")

    numero = int(time.time()) % 900000000 + 100000000
    documento = DocumentoFactory(
        tipo_de_documento=tipo,
        prefijo=".",
        numero_documento=numero,
        estado_edicion=EstadoEdicionChoices.EDICION_CERRADA,
        tercero=tercero,
        forma_de_pago=forma,
        vendedor=vendedor,
        anulado=False,
    )
    DocumentoItemFactory(
        documento=documento,
        producto=producto,
        cantidad=1,
        precio_unitario=1000,
        impuesto_iva_porcentaje=19,
    )
    _ok(f"Documento FV id={documento.id} numero={numero} producto={producto.codigo}")

    print("\n--- 1. Envío automático (ErpPymeEnvioService) ---")
    envio_result = ErpPymeEnvioService.enviar_documento_inventario_si_aplica(admin, documento)
    print(" ", envio_result)
    if not envio_result.get("enviado"):
        return _fail(f"envío no completado: {envio_result}")

    envio = ErpPymeEnvio.objects.get(pk=envio_result["envio_id"])
    _ok(f"Historial envio_id={envio.id} estado={envio.estado} uuid={envio.uuid_pasarela}")
    assert envio.estado == EN_PROCESO
    assert envio.uuid_pasarela

    payload_item = envio.respuesta_api or {}
    print("\n--- 2. Payload sistext (desde builder) ---")
    from ewoa.contabilidad.services.erp_pyme_payload_builder import ErpPymePayloadBuilder

    built = ErpPymePayloadBuilder.factura_venta_sistext(documento, config=config)
    item0 = built["documento_items"][0]
    _ok(f"codigo_externo={item0.get('codigo_externo')} codigo_documento={built.get('codigo_documento')}")

    print("\n--- 3. Consulta estado pasarela ---")
    consulta = ErpPymeEnvioService.consultar_estado_envio(admin, envio.id)
    print(" ", consulta)
    if not consulta.get("consultado"):
        return _fail(f"consulta falló: {consulta}")
    _ok(f"Consulta HTTP OK estado={consulta['estado']} resp={consulta.get('respuesta', {})}")

    print("\n--- 4. Webhook contabilizado (simula IPC) ---")
    wh = ErpPymeEnvioService.procesar_notificacion_webhook(
        {
            "uuid": envio.uuid_pasarela,
            "resultado": "ok",
            "nit": NIT,
            "numero_documento": f"{documento.prefijo}-{documento.numero_documento}",
            "documento_id": 12345,
        }
    )
    print(" ", wh)
    envio.refresh_from_db()
    if envio.estado != ENVIADO_OK:
        return _fail(f"webhook no marcó ENVIADO_OK: estado={envio.estado}")
    _ok("Estado ENVIADO_OK")

    print("\n--- 5. Bloqueo edición ---")
    from ewoa.inventory.errors.errores_documento import DocumentoEnviadoErpPymeError
    from ewoa.inventory.services.documento_services import DocumentoService

    try:
        DocumentoService._validar_documento_no_enviado_erp_pyme(documento, "editar")
        return _fail("debía bloquear edición tras ENVIADO_OK")
    except DocumentoEnviadoErpPymeError:
        _ok("Edición bloqueada correctamente")

    print("\n=== E2E COMPLETO — primer documento OK ===")
    print(f"UUID pasarela: {envio.uuid_pasarela}")
    print(f"Número documento: {numero}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
