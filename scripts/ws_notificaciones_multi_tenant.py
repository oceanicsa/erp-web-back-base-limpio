#!/usr/bin/env python3
"""
Prueba automática de WebSocket de notificaciones con varias empresas.

1. Lee credenciales desde un JSON (ver ws_notificaciones_multi_tenant_config.example.json).
2. Por cada cuenta: GET /api/auth/csrf/, POST /api/auth/login/ (misma cookie jar que el navegador).
3. Abre ws://.../ws/notificaciones/ con la cabecera Cookie de esa sesión.
4. Desde cada sesión hace POST /api/notificaciones/prueba/ con un mensaje único.
5. Comprueba que solo el cliente de esa empresa recibió la NOTIFICACION con ese token.

Uso (en el host o dentro del contenedor django, donde existan requests y websockets):
  python scripts/ws_notificaciones_multi_tenant.py --config scripts/mi_secreto.json

Copiá el example a un archivo ignorado por git (p. ej. mi_secreto.json) y no lo subas al repo.

Dependencias: requests (ya en el proyecto), websockets (instalado con uvicorn[standard] en la imagen).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from typing import Any
from urllib.parse import urlparse

import requests

try:
    import websockets
except ImportError as e:  # pragma: no cover
    print(
        "Falta el paquete 'websockets'. Instálalo con: pip install websockets",
        file=sys.stderr,
    )
    raise SystemExit(1) from e


def _api_root(base_url: str) -> str:
    return base_url.rstrip("/")


def _ws_url_from_http_base(base_url: str) -> str:
    u = urlparse(base_url)
    scheme = "wss" if u.scheme == "https" else "ws"
    netloc = u.netloc
    path = (u.path or "").rstrip("/")
    if path.endswith("/api"):
        path = path[: -len("/api")]
    elif path.endswith("/api/"):
        path = path[: -len("/api/")].rstrip("/")
    prefix = path if path else ""
    return f"{scheme}://{netloc}{prefix}/ws/notificaciones/"


def _origin_from_base(base_url: str) -> str:
    p = urlparse(base_url)
    return f"{p.scheme}://{p.netloc}"


def _csrf_token(session: requests.Session) -> str | None:
    for c in session.cookies:
        if "csrf" in c.name.lower():
            return c.value
    return None


def login_account(
    session: requests.Session,
    base: str,
    username: str,
    password: str,
    nit_empresa: str | None,
) -> dict[str, Any]:
    api = _api_root(base)
    session.get(f"{api}/api/auth/csrf/", timeout=30)
    csrftoken = _csrf_token(session)
    headers = {
        "Content-Type": "application/json",
        "Referer": api + "/",
    }
    if csrftoken:
        headers["X-CSRFToken"] = csrftoken
    body: dict[str, Any] = {"username": username, "password": password}
    if nit_empresa:
        body["nit_empresa"] = str(nit_empresa).strip()
    r = session.post(f"{api}/api/auth/login/", json=body, headers=headers, timeout=60)
    if r.status_code != 200:
        raise RuntimeError(f"Login falló ({r.status_code}): {r.text[:500]}")
    data = r.json()
    empresa = data.get("empresa")
    empresa_id = None
    if isinstance(empresa, dict):
        empresa_id = empresa.get("id")
    return {"user": data, "empresa_id": empresa_id}


def cookie_header(session: requests.Session) -> str:
    parts = [f"{c.name}={c.value}" for c in session.cookies]
    return "; ".join(parts)


def post_notificacion_prueba(session: requests.Session, base: str, mensaje: str) -> requests.Response:
    api = _api_root(base)
    csrftoken = _csrf_token(session)
    headers = {
        "Content-Type": "application/json",
        "Referer": api + "/",
    }
    if csrftoken:
        headers["X-CSRFToken"] = csrftoken
    return session.post(
        f"{api}/api/notificaciones/prueba/",
        json={
            "titulo": "Probe multi-tenant",
            "mensaje": mensaje,
            "nivel": "info",
        },
        headers=headers,
        timeout=30,
    )


async def _listen_until_cancelled(
    ws_url: str,
    origin: str,
    cookie_hdr: str,
    out: list[dict[str, Any]],
) -> None:
    hdrs = {"Cookie": cookie_hdr, "Origin": origin}
    try:
        try:
            connect_cm = websockets.connect(ws_url, open_timeout=30, extra_headers=hdrs)
        except TypeError:
            connect_cm = websockets.connect(
                ws_url, open_timeout=30, additional_headers=hdrs
            )
        async with connect_cm as ws:
            while True:
                raw = await ws.recv()
                try:
                    out.append(json.loads(raw))
                except json.JSONDecodeError:
                    out.append({"_raw": raw})
    except asyncio.CancelledError:
        raise
    except Exception as e:  # pragma: no cover
        out.append({"_ws_error": str(e)})


def _mensajes_con_token(recibidos: list[dict[str, Any]], token: str) -> list[dict[str, Any]]:
    r: list[dict[str, Any]] = []
    for m in recibidos:
        if m.get("type") == "NOTIFICACION" and token in str(m.get("mensaje", "")):
            r.append(m)
    return r


async def run_probe(config_path: str) -> int:
    with open(config_path, encoding="utf-8") as f:
        cfg = json.load(f)
    base_url = str(cfg["base_url"]).strip()
    accounts: list[dict[str, Any]] = cfg["accounts"]
    if not accounts:
        print("El JSON debe incluir al menos una entrada en 'accounts'.", file=sys.stderr)
        return 2

    ws_url = _ws_url_from_http_base(base_url)
    origin = _origin_from_base(base_url)
    print(f"API base: {_api_root(base_url)}")
    print(f"WebSocket: {ws_url}")

    sessions: list[requests.Session] = []
    metas: list[dict[str, Any]] = []
    bufs: list[list[dict[str, Any]]] = []

    for acc in accounts:
        label = acc.get("label") or acc.get("username")
        sess = requests.Session()
        info = login_account(
            sess,
            base_url,
            str(acc["username"]),
            str(acc["password"]),
            (acc.get("nit_empresa") or "").strip() or None,
        )
        sessions.append(sess)
        metas.append({"label": label, "empresa_id": info["empresa_id"]})
        bufs.append([])
        print(
            f"  Login OK: {label!r} empresa_id={info['empresa_id']!r} "
            f"user={info['user'].get('username')!r}"
        )

    tasks: list[asyncio.Task[None]] = []
    for i, sess in enumerate(sessions):
        cookie_hdr = cookie_header(sess)
        tasks.append(
            asyncio.create_task(
                _listen_until_cancelled(ws_url, origin, cookie_hdr, bufs[i]),
                name=f"ws-{metas[i]['label']}",
            )
        )

    await asyncio.sleep(2.0)

    errores = 0
    for i, sess in enumerate(sessions):
        token = f"__PROBE_{uuid.uuid4().hex}__"
        label = metas[i]["label"]
        r = post_notificacion_prueba(sess, base_url, token)
        if r.status_code != 200:
            print(f"  ERROR POST prueba [{label}]: {r.status_code} {r.text[:300]}", file=sys.stderr)
            errores += 1
            continue
        await asyncio.sleep(1.5)

        for j, buf in enumerate(bufs):
            hits = _mensajes_con_token(buf, token)
            if j == i:
                if not hits:
                    print(
                        f"  FAIL: [{label}] no recibió su NOTIFICACION con token (empresa esperada).",
                        file=sys.stderr,
                    )
                    errores += 1
                else:
                    print(f"  OK: [{label}] recibió su notificación ({len(hits)} mensaje(s)).")
            else:
                other = metas[j]["label"]
                if hits:
                    print(
                        f"  FAIL: [{other}] recibió notificación de [{label}] "
                        f"(fuga entre empresas). hits={hits!r}",
                        file=sys.stderr,
                    )
                    errores += 1

    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)

    if errores:
        print(f"\nTerminó con {errores} error(es).", file=sys.stderr)
        return 1
    print("\nTodas las comprobaciones pasaron.")
    return 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--config",
        required=True,
        help="Ruta al JSON con base_url y accounts (ver .example.json)",
    )
    args = ap.parse_args()
    raise SystemExit(asyncio.run(run_probe(args.config)))


if __name__ == "__main__":
    main()
