#!/usr/bin/env python3
"""
Casos HU — recibos CxC, notas CxC y (referencia) NC/ND inventario.

Modos:
  --pytest     Ejecuta pruebas unitarias del motor (Docker testing.local.yml).
  --api        Crea recibos en la API y valida asientos (requiere credenciales).

Ejemplos:
  cd erp-web-back && python scripts/prueba_casos_contabilizacion_hu.py --pytest

  API_BASE=https://apiv2.oceanicunno.com/api \\
  API_USER=... API_PASSWORD=... NIT_EMPRESA=123147 \\
  python scripts/prueba_casos_contabilizacion_hu.py --api
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

_SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(_SCRIPT_DIR))

from prueba_contabilizar_empresa_317_api import (  # noqa: E402
    ESTADO_EVENTO_COMPLETADO,
    ESTADO_IF_INTERFAZADO,
    ApiClient,
    _buscar_evento,
    _elegir_factura_cxc_operativa,
    _es_factura_saldo_inicial_cxc,
    _forma_pago_cobro_factura,
    unwrap_data,
)

# Referencia pedagógica (PUC del documento HU; en API se validan cuentas reales
# parametrizadas en la empresa, no necesariamente estos códigos exactos).
HU_REFERENCIA = """
NC venta inventario (NCV): 4175 D / 130505 C — motor inventario + TI.
ND venta inventario (NDV): 130505 D / 4135 C — motor inventario + TI.
Recibos CxC: banco FP, cartera (forma pago factura), descuento, retenciones,
ajuste al peso, anticipo — motor cxc_v1 + parametrización hub.
NC/ND CxC (nota_credito/nota_debito en recibo): devoluciones/ingreso TI + cartera.
"""


@dataclass
class CasoReciboApi:
    codigo: str
    titulo: str
    base_factura: Decimal
    valor_pagado: Decimal
    valor_recibido: Decimal
    valor_descuento: Decimal = Decimal("0")
    valor_retefuente: Decimal = Decimal("0")
    valor_reteica: Decimal = Decimal("0")
    ajuste_al_peso: Decimal = Decimal("0")
    tipo_documento: str = "recibo"
    espera_tesoreria: bool = True


CASOS_RECIBO_API: tuple[CasoReciboApi, ...] = (
    CasoReciboApi(
        "RC-1",
        "Pago total factura (transferencia)",
        Decimal("1000000"),
        Decimal("1000000"),
        Decimal("1000000"),
    ),
    CasoReciboApi(
        "RC-2",
        "Pago con descuento comercial",
        Decimal("1000000"),
        Decimal("1000000"),
        Decimal("900000"),
        valor_descuento=Decimal("100000"),
    ),
    CasoReciboApi(
        "RC-3",
        "Retefuente + ReteICA",
        Decimal("1000000"),
        Decimal("1000000"),
        Decimal("965340"),
        valor_retefuente=Decimal("25000"),
        valor_reteica=Decimal("9660"),
    ),
    CasoReciboApi(
        "RC-4",
        "Descuento + retenciones sobre base neto",
        Decimal("1000000"),
        Decimal("1000000"),
        Decimal("868806"),
        valor_descuento=Decimal("100000"),
        valor_retefuente=Decimal("22500"),
        valor_reteica=Decimal("8694"),
    ),
    CasoReciboApi(
        "RC-5",
        "Excedente <= umbral ajuste al peso",
        Decimal("1000000"),
        Decimal("1000000"),
        Decimal("1000500"),
        ajuste_al_peso=Decimal("500"),
    ),
    CasoReciboApi(
        "RC-6",
        "Excedente > umbral anticipo cliente",
        Decimal("1000000"),
        Decimal("1000000"),
        Decimal("1005000"),
    ),
    CasoReciboApi(
        "CXC-NC",
        "Nota crédito CxC (devolución cartera)",
        Decimal("200000"),
        Decimal("200000"),
        Decimal("0"),
        tipo_documento="nota_credito",
        espera_tesoreria=False,
    ),
    CasoReciboApi(
        "CXC-ND",
        "Nota débito CxC (cargo adicional)",
        Decimal("200000"),
        Decimal("200000"),
        Decimal("0"),
        tipo_documento="nota_debito",
        espera_tesoreria=False,
    ),
)


def _run_pytest() -> int:
    repo = _SCRIPT_DIR.parent
    tests = [
        (
            "ewoa/contabilidad/tests/test_contabilizar_recibo_cxc_service.py"
            "::TestMotorReglasCxcV1"
        ),
        (
            "ewoa/contabilidad/tests/test_motor_tipo_inventario_notas_nc_nd.py"
        ),
    ]
    cmd = [
        "docker",
        "compose",
        "-f",
        "testing.local.yml",
        "exec",
        "-T",
        "django",
        "pytest",
        *tests,
        "-q",
        "--tb=short",
    ]
    print("[pytest] Motor CxC (recibos HU) + NC/ND inventario…")
    proc = subprocess.run(cmd, cwd=repo)
    return proc.returncode


def _saldo_factura(fac: dict) -> Decimal:
    raw = fac.get("saldo") or fac.get("saldo_pendiente") or "0"
    return Decimal(str(raw).replace(",", ""))


def _cargar_facturas(api: ApiClient, fecha: str) -> list[dict]:
    code, resp = api.request("GET", f"cxc/facturas-con-saldo/?fecha={fecha}")
    if code != 200:
        print(f"[fail] facturas-con-saldo HTTP {code}", resp)
        return []
    facturas = unwrap_data(resp)
    if isinstance(facturas, dict):
        facturas = facturas.get("results", facturas.get("facturas", []))
    if not isinstance(facturas, list):
        return []
    out: list[dict] = []
    for fac in facturas:
        if _es_factura_saldo_inicial_cxc(fac):
            continue
        if _saldo_factura(fac) <= 0:
            continue
        out.append(fac)
    return out


def _escala_caso(caso: CasoReciboApi, saldo: Decimal) -> CasoReciboApi:
    """Reduce montos si la factura no alcanza el millón del ejemplo HU."""
    if saldo >= caso.base_factura:
        return caso
    if saldo <= 0:
        return caso
    ratio = saldo / caso.base_factura
    return CasoReciboApi(
        codigo=caso.codigo,
        titulo=f"{caso.titulo} (escalado x{ratio:.4f})",
        base_factura=saldo,
        valor_pagado=min(caso.valor_pagado * ratio, saldo).quantize(Decimal("0.01")),
        valor_recibido=(caso.valor_recibido * ratio).quantize(Decimal("0.01")),
        valor_descuento=(caso.valor_descuento * ratio).quantize(Decimal("0.01")),
        valor_retefuente=(caso.valor_retefuente * ratio).quantize(Decimal("0.01")),
        valor_reteica=(caso.valor_reteica * ratio).quantize(Decimal("0.01")),
        ajuste_al_peso=(caso.ajuste_al_peso * ratio).quantize(Decimal("0.01")),
        tipo_documento=caso.tipo_documento,
        espera_tesoreria=caso.espera_tesoreria,
    )


def _crear_recibo(
    api: ApiClient,
    fac: dict,
    caso: CasoReciboApi,
) -> tuple[int | None, str]:
    fac_id = fac.get("id") or fac.get("factura") or fac.get("documento_cxc_id")
    tercero = fac.get("tercero") or fac.get("tercero_id")
    bodega = fac.get("bodega") or fac.get("bodega_id") or api.bodega_id
    fp_cobro = _forma_pago_cobro_factura(fac)
    if not all([fac_id, tercero, bodega]):
        return None, "factura sin ids"

    pagado = min(caso.valor_pagado, _saldo_factura(fac))
    payload: dict[str, Any] = {
        "tipo_documento": caso.tipo_documento,
        "bodega": bodega,
        "fecha": "2026-10-21",
        "tercero": tercero,
        "descripcion": f"HU {caso.codigo} — {caso.titulo}",
        "facturas_pagadas": [
            {
                "factura": fac_id,
                "valor_pagado": str(pagado),
                "valor_descuento": str(caso.valor_descuento),
                "valor_retefuente": str(caso.valor_retefuente),
                "valor_reteica": str(caso.valor_reteica),
                "ajuste_al_peso": str(caso.ajuste_al_peso),
            }
        ],
    }
    if caso.espera_tesoreria and caso.valor_recibido > 0:
        payload["valor_cuenta_bancaria"] = [
            {
                "forma_pago": fp_cobro,
                "valor_recibido": str(caso.valor_recibido),
            }
        ]

    code, created = api.request("POST", "cxc/recibo/", payload)
    if code not in (200, 201):
        return None, f"HTTP {code}: {json.dumps(created)[:400]}"
    data = unwrap_data(created)
    if not isinstance(data, dict):
        return None, "respuesta sin id"
    return int(data["id"]), ""


def _procesar_cxc(api: ApiClient, recibo_id: int) -> tuple[bool, str]:
    time.sleep(1.5)
    ev = _buscar_evento(api, "cxc", recibo_id)
    if not ev:
        return False, "sin evento en cola"
    ev_id = ev.get("id")
    if ev.get("estado") == ESTADO_EVENTO_COMPLETADO:
        return True, ""
    code, out = api.request(
        "POST",
        f"contabilidad/eventos-cola/{ev_id}/reintentar-procesamiento/",
        {},
    )
    if code != 200:
        return False, f"reintento HTTP {code}: {json.dumps(out)[:300]}"
    ev2 = _buscar_evento(api, "cxc", recibo_id)
    if ev2 and ev2.get("estado") == ESTADO_EVENTO_COMPLETADO:
        return True, ""
    err = (ev2 or ev).get("ultimo_error") or json.dumps(out)[:300]
    return False, str(err)[:500]


def _documento_ct_id(api: ApiClient, recibo_id: int) -> int | None:
    code, docs = api.request(
        "GET",
        f"contabilidad/documentos-ct/?recibo_origen_id={recibo_id}",
    )
    if code != 200:
        return None
    data = unwrap_data(docs)
    items = data.get("results", data) if isinstance(data, dict) else data
    if not isinstance(items, list) or not items:
        return None
    return int(items[0]["id"])


def _lineas_asiento(api: ApiClient, documento_ct_id: int) -> list[dict]:
    code, resp = api.request(
        "GET",
        f"contabilidad/items-documentos-ct/?documento_ct={documento_ct_id}",
    )
    if code != 200:
        code, resp = api.request(
            "GET",
            f"contabilidad/items-documentos-ct/?documento_ct_id={documento_ct_id}",
        )
    if code != 200:
        return []
    data = unwrap_data(resp)
    items = data.get("results", data) if isinstance(data, dict) else data
    return items if isinstance(items, list) else []


def _imprimir_asiento(lineas: list[dict]) -> tuple[Decimal, Decimal]:
    deb = Decimal("0")
    cred = Decimal("0")
    print("  Cuenta (código)          Naturaleza      Valor")
    for ln in lineas:
        cuenta = ln.get("cuenta_contable") or ln.get("cuenta") or {}
        if isinstance(cuenta, dict):
            codigo = cuenta.get("cuenta_contable") or cuenta.get("codigo") or "?"
            nombre = (cuenta.get("descripcion") or "")[:40]
        else:
            codigo = str(cuenta)
            nombre = ""
        nat = ln.get("debito_credito")
        nat_txt = "D" if nat in (0, "0", "debito", "D") else "C"
        val = Decimal(str(ln.get("valor_movimiento") or ln.get("valor") or "0"))
        if nat_txt == "D":
            deb += val
        else:
            cred += val
        print(f"  {str(codigo):<24} {nat_txt:>4}   {val:>14}")
        if nombre:
            print(f"    ({nombre})")
    print(f"  Totales D={deb} C={cred} cuadrado={deb == cred}")
    return deb, cred


def _validar_recibo(api: ApiClient, recibo_id: int) -> bool:
    code, resp = api.request("GET", f"cxc/recibo/{recibo_id}/")
    if code != 200:
        return False
    d = unwrap_data(resp)
    if not isinstance(d, dict):
        return False
    return int(d.get("estado_interfaz_contabilidad", -1)) == ESTADO_IF_INTERFAZADO


def _run_api(fecha: str) -> int:
    api = ApiClient()
    api.login()
    facturas = _cargar_facturas(api, fecha)
    if not facturas:
        print("[fail] No hay facturas CxC operativas con saldo.")
        return 1
    print(f"[ok] {len(facturas)} factura(s) elegibles\n")
    print(HU_REFERENCIA)

    fallos = 0
    idx_fac = 0
    for caso_tpl in CASOS_RECIBO_API:
        if idx_fac >= len(facturas):
            print(f"[skip] {caso_tpl.codigo}: sin más facturas")
            fallos += 1
            continue
        fac = facturas[idx_fac]
        saldo = _saldo_factura(fac)
        caso = _escala_caso(caso_tpl, saldo)
        print(f"\n=== {caso.codigo}: {caso.titulo} ===")
        print(
            f"  factura id={fac.get('id')} saldo={saldo} "
            f"tipo_doc={caso.tipo_documento}"
        )
        recibo_id, err = _crear_recibo(api, fac, caso)
        if not recibo_id:
            print(f"  [fail] crear recibo: {err}")
            fallos += 1
            continue
        ok_ev, err_ev = _procesar_cxc(api, recibo_id)
        if not ok_ev:
            print(f"  [fail] contabilizar: {err_ev}")
            fallos += 1
            idx_fac += 1
            continue
        if not _validar_recibo(api, recibo_id):
            print("  [fail] recibo no interfazado")
            fallos += 1
            idx_fac += 1
            continue
        doc_id = _documento_ct_id(api, recibo_id)
        if not doc_id:
            print("  [fail] sin DocumentoCt")
            fallos += 1
            idx_fac += 1
            continue
        lineas = _lineas_asiento(api, doc_id)
        if not lineas:
            print(f"  [warn] sin líneas vía API (doc_ct={doc_id})")
        else:
            _imprimir_asiento(lineas)
        print(f"  [ok] recibo_id={recibo_id} documento_ct_id={doc_id}")
        idx_fac += 1

    print(f"\n=== Resumen API: {len(CASOS_RECIBO_API) - fallos}/"
          f"{len(CASOS_RECIBO_API)} OK, {fallos} fallo(s) ===")
    print(
        "\nNC/ND venta inventario (4175/4135): usar --pytest o crear NCV/NDV "
        "en facturación + POST inventory/documentos/{id}/contabilizar/."
    )
    return 0 if fallos == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Casos HU contabilización")
    parser.add_argument(
        "--pytest",
        action="store_true",
        help="Motor en Docker (recibos + NC/ND inventario)",
    )
    parser.add_argument(
        "--api",
        action="store_true",
        help="Prueba contra API tenant (recibos + notas CxC)",
    )
    parser.add_argument(
        "--fecha",
        default="2026-10-21",
        help="Fecha para facturas-con-saldo (solo --api)",
    )
    args = parser.parse_args()
    if not args.pytest and not args.api:
        parser.print_help()
        print("\nIndique --pytest y/o --api")
        return 2
    rc = 0
    if args.pytest:
        rc = _run_pytest() or rc
    if args.api:
        rc = _run_api(args.fecha) or rc
    return rc


if __name__ == "__main__":
    sys.exit(main())
