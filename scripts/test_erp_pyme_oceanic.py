#!/usr/bin/env python
"""Prueba integración sistext Oceanic.

Uso:
  ERP_PYME_SECRET=... ERP_PYME_NIT=10121823 python scripts/test_erp_pyme_oceanic.py
  ERP_PYME_SECRET=... ERP_PYME_NIT=10121823 python scripts/test_erp_pyme_oceanic.py --enviar
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time

import requests

if "/app" not in sys.path:
    sys.path.insert(0, "/app")

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.local")

import django

django.setup()

from ewoa.contabilidad.constants.erp_pyme_integracion import (
    ERP_PYME_ORIGEN_UNNO,
    ERP_PYME_URL_API_DEFAULT,
)
from ewoa.contabilidad.services.erp_pyme_api_client import ErpPymeApiClient
from ewoa.contabilidad.services.erp_pyme_firma_util import (
    generar_headers_get,
    generar_headers_post,
)

BASE_URL = os.environ.get("ERP_PYME_URL", ERP_PYME_URL_API_DEFAULT)
SECRET = os.environ.get("ERP_PYME_SECRET", "").strip()
NIT = os.environ.get("ERP_PYME_NIT", "").strip()


def _payload_fv_prueba() -> dict:
    numero = int(time.time()) % 900000000 + 100000000
    return {
        "tipo_documento": "fv",
        "prefijo": ".",
        "numero": numero,
        "fecha": "2026-09-09",
        "codigo_documento": os.environ.get("ERP_PYME_CODIGO_DOC", "FEP"),
        "patron_contable": os.environ.get("ERP_PYME_PATRON", "FEP"),
        "forma_de_pago": "1",
        "vendedor_codigo": os.environ.get("ERP_PYME_VENDEDOR", "01"),
        "tercero": {
            "nit": 54787872,
            "razon_social": "Cliente Prueba EWO",
            "email": "prueba@oceanic.test",
        },
        "documento_items": [
            {
                "codigo_externo": os.environ.get(
                    "ERP_PYME_CODIGO_EXTERNO", "EWO-TEST-001"
                ),
                "cantidad": 1,
                "precio_unitario": 1000,
                "porcentaje_iva": 19,
            }
        ],
        "origen": ERP_PYME_ORIGEN_UNNO,
        "info_json": {
            "sistema_origen": "UNNO",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--enviar", action="store_true", help="POST FV de prueba a pasarela"
    )
    args = parser.parse_args()

    if not SECRET:
        print("ERROR: define ERP_PYME_SECRET")
        return 1
    if not NIT:
        print("ERROR: define ERP_PYME_NIT")
        return 1

    print("=== 1. Firma HMAC ===")
    body_obj = [_payload_fv_prueba()]
    body_bytes = json.dumps(body_obj, ensure_ascii=False, separators=(",", ":")).encode(
        "utf-8"
    )
    post_h = generar_headers_post(NIT, body_bytes, SECRET)
    get_h = generar_headers_get(NIT, SECRET)
    print("URL base:", BASE_URL)
    print("NIT:", NIT)
    print("Firma POST length:", len(post_h["X-OC-Firma"]))

    print("\n=== 2. GET consulta (auth) ===")
    url_get = f"{BASE_URL.rstrip('/')}/sistext/consulta_documento/00000000000000000000000000000000/"
    r = requests.get(url_get, headers=get_h, timeout=20)
    print("HTTP", r.status_code, r.text[:300])

    client = ErpPymeApiClient(url_api=BASE_URL, token=SECRET, nit_empresa=NIT)

    if args.enviar:
        print("\n=== 3. POST documento FV prueba ===")
        doc = _payload_fv_prueba()
        print("numero:", doc["numero"])
        try:
            resp = client.enviar_documentos([doc])
            uuid_p = ErpPymeApiClient.extraer_uuid(resp)
            print("Respuesta:", json.dumps(resp, ensure_ascii=False)[:800])
            print("UUID:", uuid_p or "(vacío)")
            if uuid_p:
                print("\n=== 4. Consulta UUID ===")
                cons = client.consultar_documento(uuid_p)
                print(json.dumps(cons, ensure_ascii=False)[:800])
        except Exception as exc:
            print("Error envío:", exc)
            if getattr(exc, "payload", None):
                print("Payload:", exc.payload)
            return 2

    print("\n=== Config tenant ===")
    try:
        from ewoa.contabilidad.models.erp_pyme_integracion_config import (
            ErpPymeIntegracionConfig,
        )
        from ewoa.core.models.suscriptor import SuscriptorEmpresa

        print("ErpPymeIntegracionConfig:", ErpPymeIntegracionConfig.objects.count())
        print("SuscriptorEmpresa:", SuscriptorEmpresa.objects.count())
    except Exception as exc:
        print("BD:", type(exc).__name__, str(exc)[:200])

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
