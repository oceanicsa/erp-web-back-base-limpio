#!/usr/bin/env python3
"""
Prueba contabilización CxC/CxP vía API (mismo flujo que el front + reintento síncrono).

Uso:
  API_BASE=https://apiv2.oceanicunno.com/api \\
  API_USER=... API_PASSWORD=... NIT_EMPRESA=123147 \\
  python scripts/prueba_contabilizar_empresa_317_api.py
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar

API_BASE = os.environ.get("API_BASE", "https://apiv2.oceanicunno.com/api").rstrip(
    "/"
)
API_USER = os.environ.get("API_USER", "")
API_PASSWORD = os.environ.get("API_PASSWORD", "")
NIT = os.environ.get("NIT_EMPRESA", "123147")

ESTADO_IF_INTERFAZADO = 1
ESTADO_EVENTO_COMPLETADO = 3


class ApiClient:
    def __init__(self) -> None:
        self.jar = CookieJar()
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(self.jar)
        )
        self.bodega_id: int | None = None

    def request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        timeout: int = 120,
    ) -> tuple[int, dict | list | str]:
        url = f"{API_BASE}/{path.lstrip('/')}"
        data = None
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with self.opener.open(req, timeout=timeout) as resp:
                raw = resp.read().decode()
                code = resp.getcode()
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode()
            code = exc.code
        if not raw:
            return code, {}
        try:
            return code, json.loads(raw)
        except json.JSONDecodeError:
            return code, raw

    def login(self) -> None:
        if not API_USER or not API_PASSWORD:
            raise SystemExit("Defina API_USER y API_PASSWORD")
        code, data = self.request(
            "POST",
            "auth/login/",
            {
                "username": API_USER,
                "password": API_PASSWORD,
                "nit_empresa": NIT,
            },
        )
        if code != 200:
            raise SystemExit(f"Login falló HTTP {code}: {data}")
        if isinstance(data, dict):
            self.bodega_id = data.get("bodega_id") or data.get("bodega")


def unwrap_data(payload: dict | list) -> dict | list:
    if isinstance(payload, dict) and "data" in payload:
        return payload["data"]
    return payload


def _es_factura_saldo_inicial_cxc(fac: dict) -> bool:
    ext = (fac.get("documento_externo") or "").upper()
    if "IMPORTACION-CXC" in ext or "SICXC" in ext:
        return True
    return False


def _elegir_factura_cxc_operativa(facturas: list) -> dict | None:
    """Evita SICXC (saldo inicial): no se encola contabilización automática."""
    if not facturas:
        return None
    for fac in facturas:
        if not _es_factura_saldo_inicial_cxc(fac):
            return fac
    return None


def _es_obligacion_saldo_inicial_cxp(obl: dict) -> bool:
    ext = (obl.get("documento_externo") or "").upper()
    if "IMPORTACION-CXP" in ext or "SICXP" in ext:
        return True
    codigo = (obl.get("tipo_documento_codigo") or obl.get("codigo_tipo") or "").upper()
    return codigo == "SICXP"


def _elegir_obligacion_cxp_operativa(obligaciones: list) -> dict | None:
    for obl in obligaciones:
        if not _es_obligacion_saldo_inicial_cxp(obl):
            return obl
    return None


def _forma_pago_cobro_factura(fac: dict) -> int:
    fp = fac.get("forma_de_pago") or fac.get("forma_pago_id")
    if fp is not None:
        return int(fp)
    return 2


def main() -> int:
    api = ApiClient()
    api.login()
    print(f"[ok] login empresa NIT {NIT}")

    # --- Caso A: recibo nuevo con forma de pago ---
    code, facturas_resp = api.request(
        "GET", "cxc/facturas-con-saldo/?fecha=2026-10-21"
    )
    if code != 200:
        print(f"[fail] facturas-con-saldo HTTP {code}", facturas_resp)
        return 1
    facturas = unwrap_data(facturas_resp)
    if isinstance(facturas, dict):
        facturas = facturas.get("results", facturas.get("facturas", []))
    if not isinstance(facturas, list) or not facturas:
        print("[skip] caso FP: sin facturas con saldo")
    else:
        fac = _elegir_factura_cxc_operativa(facturas)
        if not fac:
            print("[skip] caso FP: sin factura elegible")
            fac = None
        if fac:
            fac_id = fac.get("id") or fac.get("factura") or fac.get("documento_cxc_id")
            tercero = fac.get("tercero") or fac.get("tercero_id")
            saldo = fac.get("saldo") or fac.get("saldo_pendiente") or "1000"
            bodega = fac.get("bodega") or fac.get("bodega_id") or api.bodega_id
            fp_cobro = _forma_pago_cobro_factura(fac)
            if not all([fac_id, tercero, bodega]):
                print("[skip] caso FP: factura sin ids", fac)
            else:
                pago = min(float(str(saldo).replace(",", "")), 5000.0)
                print(
                    f"[cxc-fp] factura cxc_id={fac_id} prefijo={fac.get('prefijo')} "
                    f"fp={fp_cobro}"
                )
                payload = {
                    "tipo_documento": "recibo",
                    "bodega": bodega,
                    "fecha": "2026-10-21",
                    "tercero": tercero,
                    "descripcion": "Prueba contab API forma pago",
                    "valor_cuenta_bancaria": [
                        {"forma_pago": fp_cobro, "valor_recibido": str(pago)}
                    ],
                    "facturas_pagadas": [
                        {
                            "factura": fac_id,
                            "valor_pagado": str(pago),
                            "valor_descuento": "0",
                            "valor_retefuente": "0",
                            "valor_reteica": "0",
                            "ajuste_al_peso": "0",
                        }
                    ],
                }
                code, created = api.request("POST", "cxc/recibo/", payload)
                if code not in (200, 201):
                    print(f"[fail] crear recibo FP HTTP {code}", created)
                    return 1
                data = unwrap_data(created)
                if isinstance(data, dict):
                    recibo_id = data.get("id")
                    ctb = data.get("contabilidad") or created.get("contabilidad")
                    print(
                        f"[cxc-fp] recibo_id={recibo_id} encolado="
                        f"{ctb.get('encolado') if isinstance(ctb, dict) else ctb}"
                    )
                    if not _procesar_evento_cxc(api, recibo_id):
                        return 1
                    if not _validar_recibo_interfazado(api, recibo_id):
                        return 1
                    print("[cxc-fp] OK DocumentoCt generado")

    # --- Caso B: recibo solo caja (debe fallar motor / evento error) ---
    code, facturas_resp = api.request(
        "GET", "cxc/facturas-con-saldo/?fecha=2026-10-21"
    )
    facturas = unwrap_data(facturas_resp)
    if isinstance(facturas, dict):
        facturas = facturas.get("results", facturas.get("facturas", []))
    code, cajas_resp = api.request("GET", "cxc/cuenta-bancaria-caja/?activo=true")
    cajas = unwrap_data(cajas_resp)
    if isinstance(cajas, dict):
        cajas = cajas.get("results", [])
    caja_id = cajas[0]["id"] if isinstance(cajas, list) and cajas else None
    fac_oper = (
        _elegir_factura_cxc_operativa(facturas)
        if isinstance(facturas, list)
        else None
    )
    if fac_oper and caja_id:
        fac = fac_oper
        fac_id = fac.get("id") or fac.get("factura")
        tercero = fac.get("tercero") or fac.get("tercero_id")
        bodega = fac.get("bodega") or fac.get("bodega_id")
        pago = 100.0
        payload = {
            "tipo_documento": "recibo",
            "bodega": bodega,
            "fecha": "2026-10-21",
            "tercero": tercero,
            "descripcion": "Prueba contab API solo caja",
            "valor_cuenta_bancaria": [
                {"cuenta_bancaria_caja": caja_id, "valor_recibido": "100"}
            ],
            "facturas_pagadas": [
                {
                    "factura": fac_id,
                    "valor_pagado": "100",
                    "valor_descuento": "0",
                    "valor_retefuente": "0",
                    "valor_reteica": "0",
                    "ajuste_al_peso": "0",
                }
            ],
        }
        code, created = api.request("POST", "cxc/recibo/", payload)
        if code not in (200, 201):
            print(f"[warn] crear recibo caja HTTP {code}", created)
        else:
            data = unwrap_data(created)
            recibo_id = data.get("id") if isinstance(data, dict) else None
            print(f"[cxc-caja] recibo_id={recibo_id} (esperado fallo contab)")
            _procesar_evento_cxc(api, recibo_id, esperar_fallo=True)

    # --- Caso C: recibo existente 39 (forma pago) si sigue sin interfazar ---
    code, r39 = api.request("GET", "cxc/recibo/39/")
    if code == 200:
        d = unwrap_data(r39)
        if isinstance(d, dict) and int(d.get("estado_interfaz_contabilidad", 0)) == 0:
            print("[cxc-39] sin interfazar — no hay evento (creado antes del puente)")
            print(
                "       Cree recibo nuevo o republique desde BD; "
                "la API no reencola en update."
            )
        elif isinstance(d, dict):
            print(
                f"[cxc-39] estado_if={d.get('estado_interfaz_contabilidad')}"
            )

    # --- CxP: crear egreso con forma de pago o reintentar existente ---
    code, obl_resp = api.request(
        "GET", "cxp/obligaciones-con-saldo/?fecha=2026-10-21"
    )
    egreso_id: int | None = None
    if code == 200:
        obligaciones = unwrap_data(obl_resp)
        if isinstance(obligaciones, dict):
            obligaciones = obligaciones.get("results", [])
        obl = (
            _elegir_obligacion_cxp_operativa(obligaciones)
            if isinstance(obligaciones, list)
            else None
        )
        if obl:
            obl_id = obl.get("id") or obl.get("obligacion")
            tercero = obl.get("tercero") or obl.get("tercero_id")
            bodega = obl.get("bodega") or obl.get("bodega_id") or api.bodega_id
            fp_pago = int(obl.get("forma_de_pago") or obl.get("forma_pago_id") or 2)
            pago = min(float(str(obl.get("saldo", "1000")).replace(",", "")), 5000.0)
            if obl_id and tercero and bodega:
                payload_eg = {
                    "tipo_documento": "comprobante-egreso",
                    "bodega": bodega,
                    "fecha": "2026-10-21",
                    "tercero": tercero,
                    "descripcion": "Prueba contab API CxP forma pago",
                    "valor_cuenta_bancaria": [
                        {"forma_pago": fp_pago, "valor_pagado": str(pago)}
                    ],
                    "obligaciones_pagadas": [
                        {
                            "obligacion": obl_id,
                            "valor_pagado": str(pago),
                            "valor_descuento": "0",
                            "valor_retefuente": "0",
                            "valor_reteica": "0",
                        }
                    ],
                }
                code, created = api.request(
                    "POST", "cxp/comprobante-egreso/", payload_eg
                )
                if code in (200, 201):
                    data = unwrap_data(created)
                    if isinstance(data, dict):
                        egreso_id = data.get("id")
                    ctb = (
                        (data or {}).get("contabilidad")
                        if isinstance(data, dict)
                        else None
                    )
                    print(
                        f"[cxp] egreso_id={egreso_id} encolado="
                        f"{ctb.get('encolado') if isinstance(ctb, dict) else ctb}"
                    )
                else:
                    print(f"[cxp] crear egreso HTTP {code}", created)

    if egreso_id:
        if _procesar_evento_cxp_ok(api, egreso_id):
            print("[cxp] OK contabilización")
        else:
            return 1

    print("\n=== Pruebas API finalizadas ===")
    return 0


def _buscar_evento(api: ApiClient, origen: str, ref_id: int) -> dict | None:
    code, resp = api.request(
        "GET",
        f"contabilidad/eventos-cola/?origen={origen}&referencia_id={ref_id}&limite=5",
    )
    if code != 200:
        return None
    data = unwrap_data(resp)
    if isinstance(data, dict):
        items = data.get("results", data.get("data", []))
    else:
        items = data
    if not isinstance(items, list) or not items:
        return None
    return items[0]


def _procesar_evento_cxc(
    api: ApiClient, recibo_id: int | None, esperar_fallo: bool = False
) -> bool:
    if not recibo_id:
        return False
    time.sleep(1.5)
    ev = _buscar_evento(api, "cxc", recibo_id)
    if not ev:
        print(f"[evento] no hay evento cxc ref={recibo_id}")
        return not esperar_fallo
    ev_id = ev.get("id")
    estado = ev.get("estado")
    print(f"[evento] id={ev_id} estado={estado} err={ev.get('ultimo_error','')[:120]}")
    if estado == ESTADO_EVENTO_COMPLETADO:
        return True
    code, out = api.request(
        "POST",
        f"contabilidad/eventos-cola/{ev_id}/reintentar-procesamiento/",
        {},
    )
    print(f"[reintento] HTTP {code}", json.dumps(out)[:300])
    if esperar_fallo:
        ev2 = _buscar_evento(api, "cxc", recibo_id)
        if ev2 and ev2.get("ultimo_error"):
            print("[cxc-caja] fallo esperado:", ev2.get("ultimo_error")[:200])
            return True
        return code != 200
    if code != 200:
        return False
    ev2 = _buscar_evento(api, "cxc", recibo_id)
    return bool(ev2 and ev2.get("estado") == ESTADO_EVENTO_COMPLETADO)


def _procesar_evento_cxp_ok(api: ApiClient, egreso_id: int) -> bool:
    time.sleep(1.5)
    ev = _buscar_evento(api, "cxp", egreso_id)
    if not ev:
        print(f"[cxp] sin evento para egreso {egreso_id}")
        return False
    ev_id = ev.get("id")
    estado = ev.get("estado")
    print(
        f"[cxp-evento] id={ev_id} estado={estado} "
        f"err={(ev.get('ultimo_error') or '')[:120]}"
    )
    if estado == ESTADO_EVENTO_COMPLETADO:
        return True
    code, out = api.request(
        "POST",
        f"contabilidad/eventos-cola/{ev_id}/reintentar-procesamiento/",
        {},
    )
    print(f"[cxp-reintento] HTTP {code}", json.dumps(out)[:300])
    if code != 200:
        return False
    ev2 = _buscar_evento(api, "cxp", egreso_id)
    return bool(ev2 and ev2.get("estado") == ESTADO_EVENTO_COMPLETADO)


def _validar_recibo_interfazado(api: ApiClient, recibo_id: int) -> bool:
    code, resp = api.request("GET", f"cxc/recibo/{recibo_id}/")
    if code != 200:
        return False
    d = unwrap_data(resp)
    if not isinstance(d, dict):
        return False
    estado = int(d.get("estado_interfaz_contabilidad", -1))
    code2, docs = api.request(
        "GET",
        f"contabilidad/documentos-ct/?recibo_origen_id={recibo_id}",
    )
    n = 0
    if code2 == 200:
        data = unwrap_data(docs)
        if isinstance(data, dict):
            n = len(data.get("results", []))
        elif isinstance(data, list):
            n = len(data)
    print(f"[validar] recibo {recibo_id} estado_if={estado} documentos_ct={n}")
    return estado == ESTADO_IF_INTERFAZADO and n > 0


if __name__ == "__main__":
    sys.exit(main())
