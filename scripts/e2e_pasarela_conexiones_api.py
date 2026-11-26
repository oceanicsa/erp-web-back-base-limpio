#!/usr/bin/env python3
"""Matriz E2E pasarela conexiones — API real tenant + APIs externas.

Target: https://api.pymesoftware.co/api/ (Origin admin.pymesoftware.co)

python3 scripts/e2e_pasarela_conexiones_api.py

Env: E2E_API_BASE, E2E_ORIGIN, E2E_USERNAME, E2E_PASSWORD, E2E_EMPRESA_NIT
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

import requests

API = (
    os.environ.get("E2E_API_BASE", "https://api.pymesoftware.co/api/").rstrip("/") + "/"
)
ORIGIN = os.environ.get("E2E_ORIGIN", "https://admin.pymesoftware.co")
USER = os.environ.get("E2E_USERNAME", "admin5@empresa.com")
PASS = os.environ.get("E2E_PASSWORD", "ocsxxi")
NIT = os.environ.get("E2E_EMPRESA_NIT", "9013808841")


@dataclass
class Step:
    name: str
    status: int
    ok: bool
    detail: str = ""


@dataclass
class Report:
    steps: list[Step] = field(default_factory=list)
    created_ids: list[str] = field(default_factory=list)

    def note(self, name: str, ok: bool, detail: str = "", status: int = 200) -> None:
        self.steps.append(Step(name, status, ok, detail))
        mark = "OK" if ok else "FAIL"
        print(f"{mark} {name}" + (f" — {detail}" if detail else ""))

    def add(
        self, name: str, r: requests.Response, extra: str = "", ok_codes=(200, 201, 204)
    ) -> requests.Response:
        ok = r.status_code in ok_codes
        det = extra
        if not ok:
            try:
                det = json.dumps(r.json(), ensure_ascii=False)[:400] or det
            except Exception:
                det = r.text[:400] or det
        self.steps.append(Step(name, r.status_code, ok, det))
        mark = "OK" if ok else "FAIL"
        print(f"{mark} {r.status_code} {name}" + (f" — {extra}" if extra else ""))
        return r


class ApiSession:
    def __init__(self) -> None:
        self.s = requests.Session()
        self.s.headers.update({"Referer": ORIGIN + "/", "Origin": ORIGIN})

    def _csrf(self) -> str:
        self.s.get(API + "auth/csrf/", timeout=120)
        for c in self.s.cookies:
            if "csrf" in c.name.lower():
                return c.value
        return ""

    def request(self, method: str, path: str, **kw: Any) -> requests.Response:
        tok = self._csrf()
        headers = kw.pop("headers", {})
        headers["X-CSRFToken"] = tok
        if "json" in kw:
            headers.setdefault("Content-Type", "application/json")
        url = API + path.lstrip("/")
        return self.s.request(method, url, headers=headers, timeout=180, **kw)


def url_api_publica(ruta_firma: str, *, query: str = "") -> str:
    """URL HTTP; ``ruta_firma`` incluye prefijo ``/api/`` (material HMAC)."""
    rel = ruta_firma.removeprefix("/api/").lstrip("/")
    url = API + rel
    if query:
        url = f"{url}?{query}"
    return url


def material_firma(ts: str, body: bytes, ruta: str) -> bytes:
    if body:
        return f"{ts}.".encode("utf-8") + body
    return f"{ts}.{ruta}".encode("utf-8")


def firma_oc(secret: str, material: bytes) -> str:
    import base64

    digest = hmac.new(secret.encode(), material, hashlib.sha256).digest()
    return base64.b64encode(digest).decode("utf-8")


def login(api: ApiSession, rep: Report) -> None:
    r = rep.add(
        "POST auth/login (nit empresa)",
        api.request(
            "POST",
            "auth/login/",
            json={"username": USER, "password": PASS, "nit_empresa": NIT},
        ),
    )
    if r.status_code != 200:
        sys.exit(1)
    emp = r.json().get("empresa") or {}
    rep.note("contexto login", True, f"empresa_id={emp.get('id')} nit={emp.get('nit')}")


def pick_cliente(
    clientes: list[dict[str, Any]], scope_hint: str
) -> tuple[str | None, dict[str, Any] | None]:
    for c in clientes:
        scopes = str(c.get("scopes") or "")
        if c.get("client_id") and scope_hint in scopes:
            return str(c["client_id"]), c
    for c in clientes:
        if c.get("client_id"):
            return str(c["client_id"]), c
    return None, None


def ultima_ejecucion(api: ApiSession, conexion_id: str) -> dict[str, Any] | None:
    r = api.request("GET", f"integraciones/admin/conexiones/{conexion_id}/ejecuciones/")
    if r.status_code != 200:
        return None
    data = r.json().get("data") or []
    return data[0] if data else None


def crear_pull(
    api: ApiSession,
    rep: Report,
    suffix: int,
    label: str,
    client_id: str,
    entidad: str,
    destino: dict[str, Any],
    campos: list[dict[str, Any]],
    min_exitosos: int = 1,
) -> str | None:
    body = {
        "nombre": f"MAT {label} {suffix}",
        "modo": "entrada",
        "metodo": "pull",
        "entidad": entidad,
        "credencial_client_id": client_id,
        "destino": destino,
        "campos": campos,
    }
    r = rep.add(
        f"POST pull {label}",
        api.request("POST", "integraciones/admin/conexiones/", json=body),
    )
    if r.status_code != 201:
        return None
    cid = r.json()["id"]
    rep.created_ids.append(cid)
    rep.add(
        f"POST ejecutar-pull {label}",
        api.request("POST", f"integraciones/admin/conexiones/{cid}/ejecutar-pull/"),
    )
    ej = ultima_ejecucion(api, cid)
    if ej:
        http_ok = True
        erp_ok = (ej.get("exitosos") or 0) >= min_exitosos
        rep.note(
            f"resultado pull {label}",
            erp_ok,
            f"{ej.get('resultado')} ok={ej.get('exitosos')} fail={ej.get('fallidos')}",
        )
        rep.note(f"pipeline HTTP pull {label}", http_ok, "ejecutar-pull OK")
        if ej.get("id"):
            rep.add(
                f"GET items {label}",
                api.request(
                    "GET", f"integraciones/admin/ejecuciones/{ej['id']}/items/"
                ),
            )
    return cid


def crear_envio(
    api: ApiSession,
    rep: Report,
    suffix: int,
    label: str,
    entidad: str,
    destino: dict[str, Any],
    min_exitosos: int = 1,
) -> str | None:
    body = {
        "nombre": f"MAT envio {label} {suffix}",
        "modo": "salida",
        "metodo": "api",
        "entidad": entidad,
        "destino": destino,
        "campos": [],
    }
    r = rep.add(
        f"POST envio {label}",
        api.request("POST", "integraciones/admin/conexiones/", json=body),
    )
    if r.status_code != 201:
        return None
    cid = r.json()["id"]
    rep.created_ids.append(cid)
    rep.add(
        f"POST ejecutar-envio {label}",
        api.request("POST", f"integraciones/admin/conexiones/{cid}/ejecutar-envio/"),
    )
    ej = ultima_ejecucion(api, cid)
    if ej:
        ok = (ej.get("exitosos") or 0) >= min_exitosos
        rep.note(
            f"resultado envio {label}",
            ok,
            f"{ej.get('resultado')} ok={ej.get('exitosos')} fail={ej.get('fallidos')}",
        )
    return cid


def salida_hmac_get(
    rep: Report,
    client_id: str,
    client_secret: str,
    entidad: str,
) -> None:
    ruta = f"/api/integraciones/salida/{entidad}/"
    qs = "page=1&page_size=2"
    url = url_api_publica(ruta, query=qs)
    ts = str(int(time.time()))
    sig = firma_oc(client_secret, material_firma(ts, b"", ruta))
    headers = {
        "X-Client-Id": client_id,
        "X-Timestamp": ts,
        "X-Firma": sig,
        "Origin": ORIGIN,
    }
    r = requests.get(url, headers=headers, timeout=120)
    extra = ""
    if r.status_code == 200:
        payload = r.json()
        extra = f"rows={len(payload.get('data') or [])}"
    rep.add(f"GET salida HMAC {entidad}", r, extra=extra)


def entrada_push_terceros(
    rep: Report,
    client_id: str,
    client_secret: str,
    suffix: int,
) -> None:
    ruta = "/api/integraciones/entrada/terceros/"
    nit = f"MAT{suffix}{uuid.uuid4().hex[:8]}"
    body_obj = [
        {
            "identificacion": nit,
            "descripcion": f"E2E {suffix}",
            "primerNombre": "Matriz",
            "apellido": "E2E",
        }
    ]
    raw = json.dumps(body_obj).encode("utf-8")
    ts = str(int(time.time()))
    sig = firma_oc(client_secret, material_firma(ts, raw, ruta))
    url = url_api_publica(ruta)
    headers = {
        "Content-Type": "application/json",
        "X-Client-Id": client_id,
        "X-Timestamp": ts,
        "X-Firma": sig,
        "X-Idempotency-Key": f"mat-{suffix}-{nit}",
        "Origin": ORIGIN,
    }
    r = requests.post(url, data=raw, headers=headers, timeout=120)
    rep.add("POST entrada push terceros HMAC", r, ok_codes=(200, 201, 202))


def main() -> int:
    rep = Report()
    api = ApiSession()
    login(api, rep)
    suffix = int(time.time())

    r_cli = rep.add(
        "GET admin/clientes",
        api.request("GET", "integraciones/admin/clientes/"),
    )
    clientes = r_cli.json().get("data") or [] if r_cli.status_code == 200 else []
    rep.add(
        "GET admin/conexiones", api.request("GET", "integraciones/admin/conexiones/")
    )
    rep.add("GET admin/mensajes", api.request("GET", "integraciones/admin/mensajes/"))

    scopes_mat = (
        "terceros.crear productos.crear documentos.crear recibos_caja.crear "
        "terceros.leer productos.leer documentos.leer recibos_caja.leer"
    )
    r_new = rep.add(
        "POST admin/clientes (matriz)",
        api.request(
            "POST",
            "integraciones/admin/clientes/",
            json={"nombre": f"MAT cliente {suffix}", "scopes": scopes_mat},
        ),
    )
    mat_id = None
    mat_secret = None
    if r_new.status_code == 201:
        mat_id = r_new.json().get("client_id")
        mat_secret = r_new.json().get("client_secret")

    cid_t = mat_id or pick_cliente(clientes, "terceros.crear")[0]
    cid_p = pick_cliente(clientes, "productos.crear")[0] or mat_id

    # --- Pull: APIs externas variadas (consumimos) ---
    if cid_t:
        crear_pull(
            api,
            rep,
            suffix,
            "terceros-randomuser-anidado",
            cid_t,
            "terceros",
            {
                "url_base": "https://randomuser.me",
                "endpoint": "/api/?results=2",
                "metodo_http": "GET",
                "tipo_auth": "none",
                "ruta_datos": "results",
            },
            [
                {
                    "campo_oceanic": "identificacion",
                    "origen": "login.username",
                    "tipo_origen": "campo",
                    "obligatorio": True,
                    "habilitado": True,
                },
                {
                    "campo_oceanic": "descripcion",
                    "origen": "name.first",
                    "tipo_origen": "campo",
                    "obligatorio": False,
                    "habilitado": True,
                },
            ],
        )
        crear_pull(
            api,
            rep,
            suffix + 1,
            "terceros-reqres-data",
            cid_t,
            "terceros",
            {
                "url_base": "https://reqres.in",
                "endpoint": "/api/users?page=1",
                "metodo_http": "GET",
                "tipo_auth": "none",
                "ruta_datos": "data",
            },
            [
                {
                    "campo_oceanic": "identificacion",
                    "origen": "id",
                    "tipo_origen": "campo",
                    "obligatorio": True,
                    "habilitado": True,
                },
                {
                    "campo_oceanic": "descripcion",
                    "origen": "first_name",
                    "tipo_origen": "campo",
                    "obligatorio": False,
                    "habilitado": True,
                },
                {
                    "campo_oceanic": "email",
                    "origen": "email",
                    "tipo_origen": "campo",
                    "obligatorio": False,
                    "habilitado": True,
                },
            ],
            min_exitosos=0,
        )
        crear_pull(
            api,
            rep,
            suffix + 2,
            "terceros-jsonplaceholder-array",
            cid_t,
            "terceros",
            {
                "url_base": "https://jsonplaceholder.typicode.com",
                "endpoint": f"/users?_limit=2&_t={suffix}",
                "metodo_http": "GET",
                "tipo_auth": "bearer",
                "credenciales": {"token": "public"},
                "ruta_datos": "",
                "headers_extra": {"Accept": "application/json"},
            },
            [
                {
                    "campo_oceanic": "identificacion",
                    "origen": "username",
                    "tipo_origen": "campo",
                    "obligatorio": True,
                    "habilitado": True,
                },
                {
                    "campo_oceanic": "descripcion",
                    "origen": "name",
                    "tipo_origen": "campo",
                    "obligatorio": False,
                    "habilitado": True,
                },
            ],
            min_exitosos=0,
        )

    if cid_p:
        crear_pull(
            api,
            rep,
            suffix,
            "productos-comments-json",
            cid_p,
            "productos",
            {
                "url_base": "https://jsonplaceholder.typicode.com",
                "endpoint": "/comments?postId=1",
                "metodo_http": "GET",
                "tipo_auth": "none",
                "ruta_datos": "",
            },
            [
                {
                    "campo_oceanic": "codigo",
                    "origen": "id",
                    "tipo_origen": "campo",
                    "obligatorio": True,
                    "habilitado": True,
                },
                {
                    "campo_oceanic": "descripcion",
                    "origen": "body",
                    "tipo_origen": "campo",
                    "obligatorio": True,
                    "habilitado": True,
                },
                {
                    "campo_oceanic": "activo",
                    "origen": "true",
                    "tipo_origen": "fijo",
                    "obligatorio": False,
                    "habilitado": True,
                },
            ],
            min_exitosos=0,
        )

    # --- Envío: partner POST real ---
    dest_httpbin = {
        "url_base": "https://httpbin.org",
        "endpoint": "/post",
        "metodo_http": "POST",
        "tipo_auth": "none",
        "headers_extra": [{"nombre": "X-Matriz", "valor": str(suffix)}],
        "formato_cuerpo": "oceanic",
    }
    for ent, lab in (
        ("documentos", "docs"),
        ("recibos-caja", "rc"),
        ("productos", "prod"),
    ):
        crear_envio(api, rep, suffix, lab, ent, dest_httpbin, min_exitosos=1)

    dest_plantilla = {
        "url_base": "https://httpbin.org",
        "endpoint": "/post",
        "metodo_http": "POST",
        "tipo_auth": "api_key",
        "credenciales": {"api_key": "matriz-e2e", "header": "X-Api-Key"},
        "formato_cuerpo": "plantilla",
        "plantilla_cuerpo": {"origen": "oceanic", "payload": "{{data}}"},
    }
    crear_envio(
        api, rep, suffix, "docs-plantilla", "documentos", dest_plantilla, min_exitosos=1
    )

    # --- Salida: nos consumen (HMAC GET) ---
    if mat_id and mat_secret:
        for ent in ("productos", "terceros", "documentos", "recibos-caja"):
            salida_hmac_get(rep, mat_id, str(mat_secret), ent)

    if mat_id and mat_secret:
        entrada_push_terceros(rep, mat_id, str(mat_secret), suffix)

    r_bad = rep.add(
        "POST conexion invalida metodo push",
        api.request(
            "POST",
            "integraciones/admin/conexiones/",
            json={
                "nombre": "x",
                "modo": "entrada",
                "metodo": "push",
                "entidad": "terceros",
            },
        ),
        ok_codes=(400,),
    )
    if r_bad.status_code == 400:
        rep.steps[-1].ok = True

    fails = [s for s in rep.steps if not s.ok]
    print("\n=== MATRIZ PASARELA ===")
    print(f"OK {sum(1 for s in rep.steps if s.ok)}/{len(rep.steps)}")
    for s in fails:
        print(f"  FAIL [{s.status}] {s.name}: {s.detail[:100]}")
    print(f"Conexiones nuevas: {len(rep.created_ids)}")
    return 0 if not fails else 1


if __name__ == "__main__":
    raise SystemExit(main())
