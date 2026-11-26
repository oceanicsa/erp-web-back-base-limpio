# Servidor MCP Oceanic ERP — Plan de implementación, Fases 0 y 1

> **Para trabajadores agénticos:** SUB-SKILL REQUERIDA: usa `superpowers:subagent-driven-development`
> (recomendado) o `superpowers:executing-plans` para implementar este plan tarea por tarea.
> Los pasos usan sintaxis de casilla (`- [ ]`) para seguimiento.

**Objetivo:** Dejar en producción un servidor MCP de solo lectura al que ChatGPT y Claude
puedan conectarse por OAuth 2.1 y consultar el catálogo de productos de la empresa del
usuario, respetando sus permisos del ERP.

**Arquitectura:** App Django `ewoa/mcp/` dentro de `erp-web-back`, expuesta como `POST /mcp`
mediante una vista síncrona. La revisión `2026-07-28` del protocolo eliminó las sesiones y
el stream GET, así que cada petición es un POST JSON-RPC autocontenido que atraviesa el
middleware existente y hereda el enrutamiento a la base de datos de la empresa. El
Authorization Server vive en el mismo Django, escrito a medida sobre PyJWT porque la
revisión del protocolo exige registro dinámico de clientes, parámetro `iss` e indicador
de recurso, que ninguna biblioteca trae listos. La empresa queda fijada como claim del
access token.

**Stack:** Python 3.12, Django 4.2, DRF 3.14, PyJWT, Redis, pytest-django.

**Spec:** `docs/superpowers/specs/2026-08-13-servidor-mcp-oceanic-erp-design.md`

## Cómo ejecutar las pruebas

No hay entorno Python en el host; todo va dentro del contenedor, que monta el repositorio
en `/app`:

```bash
docker exec ewoa_testing_django pytest ewoa/mcp -v
```

Los tests que no tocan la base de datos pasan así sin más. Los de `test_endpoint.py` sí la
necesitan, porque `ATOMIC_REQUESTS` abre una transacción en cada petición, y ahí aparece un
problema del entorno que es **anterior a este trabajo**: el contenedor apunta por defecto a
un RDS compartido y esa base quedó con las tablas creadas pero el registro de migraciones
incompleto, así que el arranque falla con `relation "django_content_type" already exists`.
Afecta igual a tests ajenos como `ewoa/inventory/tests/test_subgrupo.py`.

Para ejecutarlos, hay que redirigir la base `default` al Postgres local que el compose ya
define y que nadie estaba usando:

```bash
docker exec ewoa_testing_django sh -c \
  'ADMIN_DATABASE_URL="postgres://$POSTGRES_USER:$POSTGRES_PASSWORD@postgres:5432/$POSTGRES_DB" \
   pytest ewoa/mcp --create-db'
```

Así pasan las 99 pruebas de la app, incluidas las del endpoint.

**Cuidado con `POSTGRES_HOST`: no basta y da falsa sensación de seguridad.**
`config/settings/base.py` evalúa antes `ADMIN_DATABASE_URL`, que en el contenedor apunta al
RDS compartido, así que exportar solo `POSTGRES_HOST=postgres` deja la base `default`
apuntando al RDS. Un `--create-db` en esas condiciones recrea `test_ewoa_test` **en el
servidor del equipo**. Hay que sobrescribir `ADMIN_DATABASE_URL`, que es lo que hace el
comando de arriba, y por eso construye la URL desde las variables del propio contenedor en
lugar de escribir credenciales en la línea de comandos.

Conviene tener claro el alcance de ese accidente si ocurre: `test_ewoa_test` es la base
efímera que pytest crea y destruye por diseño, no la base real `ewoa_test`. No se pierden
datos del ERP, pero sí se le rompe la corrida a cualquiera que esté ejecutando pruebas en
ese momento.

**Alcance de este plan:** Fases 0 y 1 del spec. Las fases 2 a 5 (resto de tools, resources,
movimientos, búsqueda inteligente y endurecimiento) se planifican en un documento aparte
cuando esta entrega esté validada contra clientes reales.

---

## Estructura de archivos

Archivos que se crean en este plan, con su única responsabilidad:

| Archivo | Responsabilidad |
|---|---|
| `ewoa/mcp/apps.py` | Registro de la app |
| `ewoa/mcp/constants.py` | Versión de protocolo y scopes soportados |
| `ewoa/mcp/protocol/errores.py` | Códigos JSON-RPC y excepción de dominio |
| `ewoa/mcp/protocol/envelope.py` | Construcción de respuestas JSON-RPC |
| `ewoa/mcp/protocol/headers.py` | Validación de headers exigidos por la revisión 2026-07-28 |
| `ewoa/mcp/protocol/dispatcher.py` | Enrutado de método JSON-RPC a manejador |
| `ewoa/mcp/registry/tools.py` | Catálogo de tools y sus esquemas |
| `ewoa/mcp/tools/base.py` | Contrato común de un tool |
| `ewoa/mcp/tools/productos.py` | Tool `buscar_productos` |
| `ewoa/mcp/selectors/productos.py` | Queryset de búsqueda de productos |
| `ewoa/mcp/models/cliente.py` | `McpClient` |
| `ewoa/mcp/models/conexion.py` | `McpConexion` |
| `ewoa/mcp/models/refresh.py` | `McpRefreshToken` |
| `ewoa/mcp/models/auditoria.py` | `McpAuditEntry` |
| `ewoa/mcp/oauth/jwt.py` | Firma y verificación RS256 |
| `ewoa/mcp/oauth/metadata.py` | RFC 8414 y RFC 9728 |
| `ewoa/mcp/oauth/registro.py` | RFC 7591 |
| `ewoa/mcp/oauth/autorizacion.py` | `/oauth/authorize` con PKCE |
| `ewoa/mcp/oauth/token.py` | `/oauth/token` |
| `ewoa/mcp/oauth/refresh.py` | Refresh rotativo con detección de reuso |
| `ewoa/mcp/oauth/revocacion.py` | Revocación y lista de `jti` en Redis |
| `ewoa/mcp/security/scopes.py` | Intersección scope OAuth × permiso Django |
| `ewoa/mcp/security/throttling.py` | Token bucket en Redis |
| `ewoa/mcp/context/ejecucion.py` | Activación de tenant y usuario |
| `ewoa/mcp/services/auditoria_service.py` | Registro de cada llamada |
| `ewoa/mcp/views.py` | `McpEndpointView` |
| `ewoa/mcp/urls.py` | Rutas de la app |

Archivos existentes que se modifican:

| Archivo | Cambio |
|---|---|
| `config/settings/base.py` | `INSTALLED_APPS`, configuración OAuth y MCP |
| `config/urls.py` | Montaje de `ewoa.mcp.urls` |
| `ewoa/core/routers.py` | Regla de enrutamiento para la app `mcp` |
| `requirements/base.txt` | Dependencias nuevas |
| `production.yml`, `testing.yml` | Servicio `mcp` |

---

# FASE 0 — Andamiaje y protocolo

Al terminar la Fase 0, un cliente MCP puede conectarse al endpoint y recibir una lista
vacía de tools sin error. Todavía no hay autenticación ni datos.

---

### Tarea 1: Crear la app y registrarla

**Archivos:**
- Crear: `ewoa/mcp/__init__.py`, `ewoa/mcp/apps.py`, `ewoa/mcp/constants.py`
- Crear: `ewoa/mcp/tests/__init__.py`
- Modificar: `config/settings/base.py`
- Test: `ewoa/mcp/tests/test_app.py`

- [ ] **Paso 1: Escribir el test que falla**

```python
# ewoa/mcp/tests/test_app.py
from django.apps import apps

from ewoa.mcp.constants import PROTOCOL_VERSION, VERSIONES_ACEPTADAS


def test_app_mcp_registrada():
    assert apps.is_installed("ewoa.mcp")


def test_version_de_protocolo_es_la_esperada():
    """Guardia deliberado contra subir la versión del protocolo sin revisarla.

    La versión determina qué headers se exigen y cómo se valida cada petición,
    así que cambiarla sin ajustar el validador de headers rompería el servidor
    en silencio. Este test obliga a que el cambio sea consciente.
    """
    assert PROTOCOL_VERSION == "2026-07-28"
    assert PROTOCOL_VERSION in VERSIONES_ACEPTADAS
```

`SCOPES_SOPORTADOS` no se prueba aquí: comparar la constante consigo misma no
verifica nada. Obtiene cobertura real en la Tarea 12, donde se comprueba que la
metadata de descubrimiento publica los cuatro ámbitos.

- [ ] **Paso 2: Ejecutar el test y verificar que falla**

Ejecutar: `pytest ewoa/mcp/tests/test_app.py -v`
Esperado: FALLA con `ModuleNotFoundError: No module named 'ewoa.mcp'`

- [ ] **Paso 3: Crear los archivos de la app**

```python
# ewoa/mcp/__init__.py
```

```python
# ewoa/mcp/apps.py
from django.apps import AppConfig


class McpConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "ewoa.mcp"
    verbose_name = "Servidor MCP"
```

```python
# ewoa/mcp/constants.py
"""Constantes del servidor MCP.

La versión del protocolo determina qué headers se exigen y qué forma tiene la
respuesta. Cambiarla implica revisar ``protocol/headers.py``.
"""

PROTOCOL_VERSION = "2026-07-28"

VERSIONES_ACEPTADAS = frozenset({PROTOCOL_VERSION})

SCOPES_SOPORTADOS = frozenset(
    {
        "erp:productos:read",
        "erp:terceros:read",
        "erp:movimientos:read",
        "erp:cartera:read",
    }
)

LIMITE_FILAS_POR_DEFECTO = 50
LIMITE_FILAS_MAXIMO = 500
```

```python
# ewoa/mcp/tests/__init__.py
```

- [ ] **Paso 4: Registrar la app en settings**

En `config/settings/base.py`, localizar la lista `LOCAL_APPS` y añadir la entrada
manteniendo el orden alfabético existente:

```python
    "ewoa.mcp.apps.McpConfig",
```

- [ ] **Paso 5: Ejecutar el test y verificar que pasa**

Ejecutar: `pytest ewoa/mcp/tests/test_app.py -v`
Esperado: PASA, 2 tests

- [ ] **Paso 6: Commit**

```bash
git add ewoa/mcp config/settings/base.py
git commit -m "feat(mcp): scaffold MCP app with protocol constants"
```

---

### Tarea 2: Errores JSON-RPC

**Archivos:**
- Crear: `ewoa/mcp/protocol/__init__.py`, `ewoa/mcp/protocol/errores.py`
- Test: `ewoa/mcp/tests/test_errores.py`

- [ ] **Paso 1: Escribir el test que falla**

```python
# ewoa/mcp/tests/test_errores.py
import pytest

from ewoa.mcp.protocol.errores import (
    CodigoError,
    ErrorMcp,
    ErrorPermisoFaltante,
    ErrorScopeFaltante,
)


def test_codigos_json_rpc_estandar():
    assert CodigoError.PARSE_ERROR == -32700
    assert CodigoError.PETICION_INVALIDA == -32600
    assert CodigoError.METODO_NO_ENCONTRADO == -32601
    assert CodigoError.PARAMETROS_INVALIDOS == -32602
    assert CodigoError.ERROR_INTERNO == -32603
    assert CodigoError.HEADERS_NO_COINCIDEN == -32020
    assert CodigoError.PERMISO_DENEGADO == -32001
    assert CodigoError.LIMITE_EXCEDIDO == -32002


def test_error_mcp_se_serializa_como_objeto_json_rpc():
    error = ErrorMcp(CodigoError.METODO_NO_ENCONTRADO, "No existe el método 'foo'")

    assert error.a_dict() == {
        "code": -32601,
        "message": "No existe el método 'foo'",
    }


def test_error_mcp_incluye_datos_cuando_se_proporcionan():
    error = ErrorMcp(
        CodigoError.PARAMETROS_INVALIDOS,
        "El parámetro 'limite' debe ser un entero",
        datos={"campo": "limite"},
    )

    assert error.a_dict()["data"] == {"campo": "limite"}


def test_error_de_scope_nombra_el_scope_faltante():
    error = ErrorScopeFaltante("erp:cartera:read")

    assert "erp:cartera:read" in error.mensaje
    assert error.codigo == CodigoError.PERMISO_DENEGADO
    assert error.datos == {"scope_faltante": "erp:cartera:read"}


def test_error_de_permiso_nombra_el_permiso_django_faltante():
    error = ErrorPermisoFaltante("inventory.view_producto_precios")

    assert "inventory.view_producto_precios" in error.mensaje
    assert error.datos == {"permiso_faltante": "inventory.view_producto_precios"}


def test_error_mcp_es_una_excepcion():
    with pytest.raises(ErrorMcp):
        raise ErrorMcp(CodigoError.ERROR_INTERNO, "boom")
```

- [ ] **Paso 2: Ejecutar el test y verificar que falla**

Ejecutar: `pytest ewoa/mcp/tests/test_errores.py -v`
Esperado: FALLA con `ModuleNotFoundError: No module named 'ewoa.mcp.protocol'`

- [ ] **Paso 3: Escribir la implementación**

```python
# ewoa/mcp/protocol/__init__.py
```

```python
# ewoa/mcp/protocol/errores.py
"""Errores del protocolo MCP.

Los códigos -32700 a -32600 son del estándar JSON-RPC 2.0. El rango -32000 a
-32099 lo reserva ese mismo estándar para errores propios de cada servidor, y
ahí caen ``PERMISO_DENEGADO`` y ``LIMITE_EXCEDIDO``. ``HEADERS_NO_COINCIDEN``
lo define la revisión 2026-07-28 del protocolo MCP.
"""

from __future__ import annotations

from typing import Any


class CodigoError:
    PARSE_ERROR = -32700
    PETICION_INVALIDA = -32600
    METODO_NO_ENCONTRADO = -32601
    PARAMETROS_INVALIDOS = -32602
    ERROR_INTERNO = -32603
    HEADERS_NO_COINCIDEN = -32020
    PERMISO_DENEGADO = -32001
    LIMITE_EXCEDIDO = -32002


class ErrorMcp(Exception):
    def __init__(
        self,
        codigo: int,
        mensaje: str,
        datos: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(mensaje)
        self.codigo = codigo
        self.mensaje = mensaje
        self.datos = datos

    def a_dict(self) -> dict[str, Any]:
        cuerpo: dict[str, Any] = {"code": self.codigo, "message": self.mensaje}
        if self.datos is not None:
            cuerpo["data"] = self.datos
        return cuerpo


class ErrorScopeFaltante(ErrorMcp):
    def __init__(self, scope: str) -> None:
        super().__init__(
            CodigoError.PERMISO_DENEGADO,
            (
                f"La conexión no tiene el ámbito '{scope}'. "
                "Vuelve a autorizar el asistente concediendo ese ámbito."
            ),
            datos={"scope_faltante": scope},
        )


class ErrorPermisoFaltante(ErrorMcp):
    def __init__(self, permiso: str) -> None:
        super().__init__(
            CodigoError.PERMISO_DENEGADO,
            (
                f"Tu usuario del ERP no tiene el permiso '{permiso}'. "
                "Solicítalo al administrador de tu empresa."
            ),
            datos={"permiso_faltante": permiso},
        )
```

- [ ] **Paso 4: Ejecutar el test y verificar que pasa**

Ejecutar: `pytest ewoa/mcp/tests/test_errores.py -v`
Esperado: PASA, 6 tests

- [ ] **Paso 5: Commit**

```bash
git add ewoa/mcp/protocol
git commit -m "feat(mcp): add JSON-RPC error codes and domain errors"
```

---

### Tarea 3: Sobres de respuesta JSON-RPC

**Archivos:**
- Crear: `ewoa/mcp/protocol/envelope.py`
- Test: `ewoa/mcp/tests/test_envelope.py`

- [ ] **Paso 1: Escribir el test que falla**

```python
# ewoa/mcp/tests/test_envelope.py
from ewoa.mcp.protocol.envelope import respuesta_error, respuesta_ok
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp


def test_respuesta_ok_tiene_forma_json_rpc():
    assert respuesta_ok(1, {"tools": []}) == {
        "jsonrpc": "2.0",
        "id": 1,
        "result": {"tools": []},
    }


def test_respuesta_error_tiene_forma_json_rpc():
    error = ErrorMcp(CodigoError.METODO_NO_ENCONTRADO, "No existe")

    assert respuesta_error(7, error) == {
        "jsonrpc": "2.0",
        "id": 7,
        "error": {"code": -32601, "message": "No existe"},
    }


def test_respuesta_error_admite_id_nulo_cuando_no_se_pudo_leer_la_peticion():
    error = ErrorMcp(CodigoError.PARSE_ERROR, "JSON inválido")

    assert respuesta_error(None, error)["id"] is None
```

- [ ] **Paso 2: Ejecutar el test y verificar que falla**

Ejecutar: `pytest ewoa/mcp/tests/test_envelope.py -v`
Esperado: FALLA con `ImportError: cannot import name 'respuesta_ok'`

- [ ] **Paso 3: Escribir la implementación**

```python
# ewoa/mcp/protocol/envelope.py
"""Construcción de respuestas JSON-RPC 2.0."""

from __future__ import annotations

from typing import Any

from ewoa.mcp.protocol.errores import ErrorMcp


def respuesta_ok(peticion_id: Any, resultado: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": peticion_id, "result": resultado}


def respuesta_error(peticion_id: Any, error: ErrorMcp) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": peticion_id, "error": error.a_dict()}
```

- [ ] **Paso 4: Ejecutar el test y verificar que pasa**

Ejecutar: `pytest ewoa/mcp/tests/test_envelope.py -v`
Esperado: PASA, 3 tests

- [ ] **Paso 5: Commit**

```bash
git add ewoa/mcp/protocol/envelope.py ewoa/mcp/tests/test_envelope.py
git commit -m "feat(mcp): add JSON-RPC response envelopes"
```

---

### Tarea 4: Validación de headers

Esta es la parte del protocolo que más cambió en la revisión `2026-07-28`. El cliente
manda `Mcp-Method` y `Mcp-Name` como headers espejo del cuerpo, para que un gateway pueda
enrutar sin abrir el JSON. Si no concuerdan, el servidor debe rechazar.

**Archivos:**
- Crear: `ewoa/mcp/protocol/headers.py`
- Test: `ewoa/mcp/tests/test_headers.py`

- [ ] **Paso 1: Escribir el test que falla**

```python
# ewoa/mcp/tests/test_headers.py
import pytest

from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.protocol.headers import (
    decodificar_valor_header,
    validar_headers,
    validar_origin,
)


def test_acepta_headers_que_coinciden_con_el_cuerpo():
    validar_headers(
        headers={
            "MCP-Protocol-Version": "2026-07-28",
            "Mcp-Method": "tools/call",
            "Mcp-Name": "buscar_productos",
        },
        metodo="tools/call",
        nombre="buscar_productos",
    )


def test_rechaza_cuando_falta_la_version_de_protocolo():
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={"Mcp-Method": "tools/list"},
            metodo="tools/list",
            nombre=None,
        )

    assert exc.value.codigo == CodigoError.PETICION_INVALIDA


def test_rechaza_version_de_protocolo_no_soportada():
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={
                "MCP-Protocol-Version": "1999-01-01",
                "Mcp-Method": "tools/list",
            },
            metodo="tools/list",
            nombre=None,
        )

    assert exc.value.codigo == CodigoError.PETICION_INVALIDA


def test_rechaza_cuando_el_header_de_metodo_no_coincide_con_el_cuerpo():
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={
                "MCP-Protocol-Version": "2026-07-28",
                "Mcp-Method": "tools/list",
            },
            metodo="tools/call",
            nombre="buscar_productos",
        )

    assert exc.value.codigo == CodigoError.HEADERS_NO_COINCIDEN


def test_rechaza_cuando_el_header_de_nombre_no_coincide_con_el_cuerpo():
    with pytest.raises(ErrorMcp) as exc:
        validar_headers(
            headers={
                "MCP-Protocol-Version": "2026-07-28",
                "Mcp-Method": "tools/call",
                "Mcp-Name": "otro_tool",
            },
            metodo="tools/call",
            nombre="buscar_productos",
        )

    assert exc.value.codigo == CodigoError.HEADERS_NO_COINCIDEN


def test_decodifica_nombre_codificado_en_base64():
    # La revisión 2026-07-28 permite =?base64?VALOR?= cuando el nombre no es ASCII.
    assert decodificar_valor_header("=?base64?YnVzY2FyX3Byb2R1Y3Rvcw==?=") == (
        "buscar_productos"
    )


def test_devuelve_el_valor_tal_cual_si_no_esta_codificado():
    assert decodificar_valor_header("tools/list") == "tools/list"


def test_origin_ausente_es_aceptado():
    validar_origin(None, permitidos=["https://chatgpt.com"])


def test_origin_permitido_es_aceptado():
    validar_origin("https://chatgpt.com", permitidos=["https://chatgpt.com"])


def test_origin_no_permitido_es_rechazado():
    with pytest.raises(ErrorMcp) as exc:
        validar_origin("https://malicioso.example", permitidos=["https://chatgpt.com"])

    assert exc.value.codigo == CodigoError.PETICION_INVALIDA
```

- [ ] **Paso 2: Ejecutar el test y verificar que falla**

Ejecutar: `pytest ewoa/mcp/tests/test_headers.py -v`
Esperado: FALLA con `ModuleNotFoundError: No module named 'ewoa.mcp.protocol.headers'`

- [ ] **Paso 3: Escribir la implementación**

```python
# ewoa/mcp/protocol/headers.py
"""Validación de los headers HTTP que exige la revisión 2026-07-28.

El cliente envía ``Mcp-Method`` y ``Mcp-Name`` como espejo del cuerpo JSON-RPC para
que gateways y limitadores puedan decidir sin analizar el cuerpo. Si el espejo no
coincide con el cuerpo, la petición se rechaza: aceptarla permitiría saltarse una
política aplicada en el borde.
"""

from __future__ import annotations

import base64
import binascii
from collections.abc import Mapping

from ewoa.mcp.constants import VERSIONES_ACEPTADAS
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp

_PREFIJO_BASE64 = "=?base64?"
_SUFIJO_BASE64 = "?="

_METODOS_QUE_EXIGEN_NOMBRE = frozenset({"tools/call", "resources/read", "prompts/get"})

_HEADERS_DEL_PROTOCOLO = frozenset({"mcp-protocol-version", "mcp-method", "mcp-name"})


def _normalizar_claves(headers: Mapping[str, str]) -> dict[str, str]:
    """Los nombres de header son insensibles a la caja en HTTP, pero un dict no.

    Si dos grafías de la misma clave del protocolo llegan juntas, no hay forma de
    saber cuál vio el gateway, así que se rechaza en vez de elegir una. La
    ambigüedad solo importa en los headers por los que el borde decide; un
    ``Content-Type`` repetido no debe tumbar una petición MCP válida.
    """
    normalizados: dict[str, str] = {}
    for clave, valor in headers.items():
        if not isinstance(clave, str) or not isinstance(valor, str):
            raise ErrorMcp(
                CodigoError.PETICION_INVALIDA,
                "Los nombres y valores de los headers deben ser texto.",
            )

        en_minuscula = clave.lower()
        if en_minuscula in normalizados and en_minuscula in _HEADERS_DEL_PROTOCOLO:
            raise ErrorMcp(
                CodigoError.PETICION_INVALIDA,
                f"El header '{en_minuscula}' llegó más de una vez con distinta caja.",
            )
        normalizados[en_minuscula] = valor
    return normalizados


def decodificar_valor_header(valor: str) -> str:
    if not valor.startswith(_PREFIJO_BASE64) or not valor.endswith(_SUFIJO_BASE64):
        return valor

    codificado = valor[len(_PREFIJO_BASE64) : -len(_SUFIJO_BASE64)]
    try:
        crudo = base64.b64decode(codificado, validate=True)
    except binascii.Error as exc:
        raise ErrorMcp(
            CodigoError.PETICION_INVALIDA,
            "El header viene codificado en base64 pero no se pudo decodificar.",
        ) from exc

    # Python descarta los bits sobrantes del último grupo, así que 'YQ==', 'YR=='
    # y 'YS==' decodifican los tres a "a". Un decodificador estricto de otro
    # lenguaje rechazaría dos de los tres, y ese desacuerdo entre el borde y el
    # servidor es el que abre el hueco.
    if base64.b64encode(crudo).decode("ascii") != codificado:
        raise ErrorMcp(
            CodigoError.PETICION_INVALIDA,
            "El header viene codificado en base64 no canónico.",
        )

    try:
        return crudo.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ErrorMcp(
            CodigoError.PETICION_INVALIDA,
            "El header viene codificado en base64 pero no se pudo decodificar.",
        ) from exc


def validar_headers(
    headers: Mapping[str, str],
    metodo: str,
    nombre: str | None,
) -> None:
    normalizados = _normalizar_claves(headers)

    version = normalizados.get("mcp-protocol-version")
    if not version:
        raise ErrorMcp(
            CodigoError.PETICION_INVALIDA,
            "Falta el header obligatorio 'MCP-Protocol-Version'.",
        )

    if version not in VERSIONES_ACEPTADAS:
        raise ErrorMcp(
            CodigoError.PETICION_INVALIDA,
            f"Versión de protocolo no soportada: '{version}'. "
            f"Soportadas: {', '.join(sorted(VERSIONES_ACEPTADAS))}.",
        )

    # No se decodifica base64: los nombres de método son ASCII y un conjunto
    # cerrado, así que admitir la codificación solo ampliaría la superficie de
    # desacuerdo justo en el header por el que filtra un gateway.
    metodo_header = normalizados.get("mcp-method")
    if not metodo_header:
        raise ErrorMcp(
            CodigoError.PETICION_INVALIDA,
            "Falta el header obligatorio 'Mcp-Method'.",
        )

    if metodo_header != metodo:
        raise ErrorMcp(
            CodigoError.HEADERS_NO_COINCIDEN,
            "El header 'Mcp-Method' no coincide con el método del cuerpo JSON-RPC.",
        )

    if metodo in _METODOS_QUE_EXIGEN_NOMBRE and not nombre:
        raise ErrorMcp(
            CodigoError.PETICION_INVALIDA,
            f"El método '{metodo}' exige 'name' o 'uri' en los parámetros.",
        )

    # Se decodifica antes de juzgar si llegó vacío, porque '=?base64?=' es otra
    # forma de escribir el vacío y debe dar la misma señal que un valor vacío.
    nombre_header = normalizados.get("mcp-name")
    nombre_en_header = decodificar_valor_header(nombre_header) if nombre_header else ""

    if not nombre:
        # Un espejo sin original es una contradicción, no algo que ignorar: el
        # borde pudo autorizar por ese header y aquí no correspondería a nada.
        if nombre_en_header:
            raise ErrorMcp(
                CodigoError.HEADERS_NO_COINCIDEN,
                "Llegó el header 'Mcp-Name' en un método que no declara nombre.",
            )
        return

    if not nombre_en_header:
        raise ErrorMcp(
            CodigoError.PETICION_INVALIDA,
            f"El método '{metodo}' exige el header 'Mcp-Name'.",
        )

    if nombre_en_header != nombre:
        raise ErrorMcp(
            CodigoError.HEADERS_NO_COINCIDEN,
            "El header 'Mcp-Name' no coincide con el nombre del cuerpo JSON-RPC.",
        )


def validar_origin(origin: str | None, permitidos: list[str]) -> None:
    # Los clientes que no son navegador no envían 'Origin', así que exigirlo
    # rompería a los clientes MCP legítimos.
    if origin is None:
        return

    if isinstance(permitidos, str):
        # 'in' sobre una cadena compara subcadenas, así que un origen de una sola
        # letra pasaría. Ocurre al leer la lista de una variable de entorno sin
        # partirla por comas.
        raise ErrorMcp(
            CodigoError.ERROR_INTERNO,
            "La lista de orígenes permitidos está mal configurada: llegó una "
            "cadena en vez de una lista.",
        )

    if origin not in permitidos:
        raise ErrorMcp(
            CodigoError.PETICION_INVALIDA,
            "Origen no permitido.",
        )
```


Este módulo es el que decide si una petición entra, así que falla cerrado en las
tres direcciones. Tres detalles no son opcionales. La decodificación base64 usa
`validate=True`, porque el modo laxo descarta en silencio los caracteres fuera
del alfabeto y haría que un gateway estricto y este servidor vieran nombres
distintos, que es exactamente el hueco que `-32020` existe para cerrar. Un
`Mcp-Name` que llega en un método que no declara nombre se rechaza en vez de
ignorarse, porque el borde pudo haber autorizado por ese header. Y un header
vacío se trata como ausente, no como discrepancia, para no ensuciar la señal de
`-32020`, que es la que conviene vigilar como intento de evasión.

- [ ] **Paso 4: Ejecutar el test y verificar que pasa**

Ejecutar: `pytest ewoa/mcp/tests/test_headers.py -v`
Esperado: PASA, 29 tests

- [ ] **Paso 5: Commit**

```bash
git add ewoa/mcp/protocol/headers.py ewoa/mcp/tests/test_headers.py
git commit -m "feat(mcp): validate protocol headers per 2026-07-28 revision"
```

---

### Tarea 5: Registro de tools y dispatcher

**Archivos:**
- Crear: `ewoa/mcp/registry/__init__.py`, `ewoa/mcp/registry/tools.py`
- Crear: `ewoa/mcp/tools/__init__.py`, `ewoa/mcp/tools/base.py`
- Crear: `ewoa/mcp/protocol/dispatcher.py`
- Test: `ewoa/mcp/tests/test_dispatcher.py`

- [ ] **Paso 1: Escribir el test que falla**

```python
# ewoa/mcp/tests/test_dispatcher.py
import pytest

from ewoa.mcp.protocol.dispatcher import despachar
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp


class _ContextoFalso:
    """Sustituto del contexto de ejecución; en Fase 0 aún no hay usuario."""

    scopes = frozenset()
    empresa_nombre = "Empresa de prueba"


def test_tools_list_devuelve_lista_de_tools():
    resultado = despachar("tools/list", {}, _ContextoFalso())

    assert "tools" in resultado
    assert isinstance(resultado["tools"], list)


def test_resources_list_devuelve_lista_de_resources():
    resultado = despachar("resources/list", {}, _ContextoFalso())

    assert resultado["resources"] == []


def test_prompts_list_devuelve_lista_de_prompts():
    resultado = despachar("prompts/list", {}, _ContextoFalso())

    assert resultado["prompts"] == []


def test_metodo_desconocido_lanza_error():
    with pytest.raises(ErrorMcp) as exc:
        despachar("metodo/inexistente", {}, _ContextoFalso())

    assert exc.value.codigo == CodigoError.METODO_NO_ENCONTRADO


def test_tools_call_de_tool_inexistente_lanza_error():
    with pytest.raises(ErrorMcp) as exc:
        despachar("tools/call", {"name": "no_existe"}, _ContextoFalso())

    assert exc.value.codigo == CodigoError.METODO_NO_ENCONTRADO
```

- [ ] **Paso 2: Ejecutar el test y verificar que falla**

Ejecutar: `pytest ewoa/mcp/tests/test_dispatcher.py -v`
Esperado: FALLA con `ModuleNotFoundError: No module named 'ewoa.mcp.protocol.dispatcher'`

- [ ] **Paso 3: Escribir el contrato de tool y el registro**

```python
# ewoa/mcp/tools/__init__.py
```

```python
# ewoa/mcp/tools/base.py
"""Contrato común de un tool MCP.

Un tool declara su nombre, su descripción para el modelo, el esquema de entrada y
los permisos que exige. La ejecución recibe el contexto ya resuelto: usuario,
empresa activa y scopes concedidos.
"""

from __future__ import annotations

import abc
from typing import Any


class McpTool(abc.ABC):
    nombre: str
    descripcion: str
    esquema_entrada: dict[str, Any]
    scope_requerido: str
    permisos_requeridos: tuple[str, ...] = ()

    @abc.abstractmethod
    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        """Devuelve un dict con las claves 'datos' y 'resumen'."""

    def a_declaracion(self) -> dict[str, Any]:
        return {
            "name": self.nombre,
            "description": self.descripcion,
            "inputSchema": self.esquema_entrada,
        }
```

```python
# ewoa/mcp/registry/__init__.py
```

```python
# ewoa/mcp/registry/tools.py
"""Catálogo de tools disponibles.

En Fase 0 el catálogo está vacío a propósito: sirve para verificar que un cliente
real completa la conexión antes de exponer ningún dato.
"""

from __future__ import annotations

from ewoa.mcp.tools.base import McpTool

_TOOLS: dict[str, McpTool] = {}


def registrar(tool: McpTool) -> None:
    if tool.nombre in _TOOLS:
        raise ValueError(f"Ya hay un tool registrado con el nombre '{tool.nombre}'.")
    _TOOLS[tool.nombre] = tool


def obtener(nombre: str) -> McpTool | None:
    return _TOOLS.get(nombre)


def listar_para(scopes: frozenset[str]) -> list[McpTool]:
    """Solo devuelve los tools cuyo scope fue concedido en el token."""
    if isinstance(scopes, str):
        # Sobre una cadena, 'in' compara subcadenas: un scope concedido como
        # "erp:productos:read,erp:terceros:read" daría por otorgado cualquiera
        # de los dos y expondría tools que nadie autorizó.
        raise TypeError("Los scopes deben ser un conjunto, no una cadena.")
    return [tool for tool in _TOOLS.values() if tool.scope_requerido in scopes]
```


- [ ] **Paso 4: Escribir el dispatcher**

```python
# ewoa/mcp/protocol/dispatcher.py
"""Enrutado de métodos JSON-RPC a sus manejadores."""

from __future__ import annotations

from typing import Any

from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.registry import tools as registro_tools


def _manejar_tools_list(_parametros: dict[str, Any], contexto: Any) -> dict[str, Any]:
    disponibles = registro_tools.listar_para(contexto.scopes)
    return {"tools": [tool.a_declaracion() for tool in disponibles]}


def _manejar_resources_list(
    _parametros: dict[str, Any], _contexto: Any
) -> dict[str, Any]:
    return {"resources": []}


def _manejar_prompts_list(
    _parametros: dict[str, Any], _contexto: Any
) -> dict[str, Any]:
    return {"prompts": []}


def _manejar_tools_call(parametros: dict[str, Any], contexto: Any) -> dict[str, Any]:
    nombre = parametros.get("name")
    tool = registro_tools.obtener(nombre) if nombre else None

    if tool is None:
        raise ErrorMcp(
            CodigoError.METODO_NO_ENCONTRADO,
            f"No existe el tool '{nombre}'.",
        )

    if tool.scope_requerido not in contexto.scopes:
        from ewoa.mcp.protocol.errores import ErrorScopeFaltante

        raise ErrorScopeFaltante(tool.scope_requerido)

    salida = tool.ejecutar(parametros.get("arguments") or {}, contexto)

    return {
        "content": [{"type": "text", "text": salida["resumen"]}],
        "structuredContent": salida["datos"],
        "isError": False,
    }


_MANEJADORES = {
    "tools/list": _manejar_tools_list,
    "tools/call": _manejar_tools_call,
    "resources/list": _manejar_resources_list,
    "prompts/list": _manejar_prompts_list,
}


def despachar(metodo: str, parametros: dict[str, Any], contexto: Any) -> dict[str, Any]:
    manejador = _MANEJADORES.get(metodo)

    if manejador is None:
        raise ErrorMcp(
            CodigoError.METODO_NO_ENCONTRADO,
            f"No existe el método '{metodo}'.",
        )

    return manejador(parametros, contexto)
```

- [ ] **Paso 5: Ejecutar el test y verificar que pasa**

Ejecutar: `pytest ewoa/mcp/tests/test_dispatcher.py -v`
Esperado: PASA, 5 tests

- [ ] **Paso 6: Commit**

```bash
git add ewoa/mcp/registry ewoa/mcp/tools ewoa/mcp/protocol/dispatcher.py ewoa/mcp/tests/test_dispatcher.py
git commit -m "feat(mcp): add tool registry and JSON-RPC dispatcher"
```

---

### Tarea 6: Endpoint HTTP

En Fase 0 el endpoint todavía no exige token. La Tarea 18 lo cierra. Para que no quede
expuesto sin autenticación ni siquiera un día, la ruta se monta detrás de la bandera
`MCP_PERMITIR_ANONIMO`, que solo vale `True` en el entorno local.

**Archivos:**
- Crear: `ewoa/mcp/views.py`, `ewoa/mcp/urls.py`
- Modificar: `config/urls.py`, `config/settings/base.py`
- Test: `ewoa/mcp/tests/test_endpoint.py`

- [ ] **Paso 1: Escribir el test que falla**

```python
# ewoa/mcp/tests/test_endpoint.py
import json

import pytest
from django.test import Client

pytestmark = pytest.mark.django_db


HEADERS_BASE = {
    "HTTP_MCP_PROTOCOL_VERSION": "2026-07-28",
    "CONTENT_TYPE": "application/json",
}


@pytest.fixture(autouse=True)
def _permitir_anonimo(settings):
    settings.MCP_PERMITIR_ANONIMO = True
    settings.MCP_ORIGENES_PERMITIDOS = ["https://chatgpt.com"]


def _post(client, cuerpo, **headers_extra):
    return client.post(
        "/mcp",
        data=json.dumps(cuerpo),
        **{**HEADERS_BASE, **headers_extra},
    )


def test_tools_list_responde_json_rpc():
    respuesta = _post(
        Client(),
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        HTTP_MCP_METHOD="tools/list",
    )

    assert respuesta.status_code == 200
    assert respuesta["Content-Type"] == "application/json"
    assert respuesta.json() == {"jsonrpc": "2.0", "id": 1, "result": {"tools": []}}


def test_json_malformado_devuelve_parse_error():
    respuesta = Client().post(
        "/mcp",
        data="{ esto no es json",
        **HEADERS_BASE,
        HTTP_MCP_METHOD="tools/list",
    )

    assert respuesta.status_code == 400
    assert respuesta.json()["error"]["code"] == -32700


def test_headers_que_no_coinciden_devuelven_32020():
    respuesta = _post(
        Client(),
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        HTTP_MCP_METHOD="resources/list",
    )

    assert respuesta.status_code == 400
    assert respuesta.json()["error"]["code"] == -32020


def test_origen_no_permitido_devuelve_403():
    respuesta = _post(
        Client(),
        {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
        HTTP_MCP_METHOD="tools/list",
        HTTP_ORIGIN="https://malicioso.example",
    )

    assert respuesta.status_code == 403


def test_metodo_get_no_esta_permitido():
    # La revisión 2026-07-28 eliminó el stream GET.
    respuesta = Client().get("/mcp")

    assert respuesta.status_code == 405
```

- [ ] **Paso 2: Ejecutar el test y verificar que falla**

Ejecutar: `pytest ewoa/mcp/tests/test_endpoint.py -v`
Esperado: FALLA con 404 en todas las peticiones, porque la ruta no existe

- [ ] **Paso 3: Escribir la vista**

```python
# ewoa/mcp/views.py
"""Endpoint HTTP del servidor MCP.

La revisión 2026-07-28 eliminó las sesiones de protocolo y el stream GET, de modo
que cada petición es un POST autocontenido y puede resolverse con una vista
síncrona. Eso permite que atraviese el middleware de base de datos dinámica y
herede el enrutamiento al tenant sin trabajo adicional.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt

from ewoa.mcp.protocol import headers as protocolo_headers
from ewoa.mcp.protocol.dispatcher import despachar
from ewoa.mcp.protocol.envelope import respuesta_error, respuesta_ok
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp

logger = logging.getLogger(__name__)


class _SinAutenticar(Exception):
    pass


class _ContextoAnonimo:
    """Contexto sin usuario, solo para el entorno local antes de activar OAuth."""

    scopes = frozenset()
    empresa_nombre = "Sin empresa"


def _estado_http(codigo_error: int) -> int:
    if codigo_error == CodigoError.PERMISO_DENEGADO:
        return 403
    if codigo_error == CodigoError.LIMITE_EXCEDIDO:
        return 429
    if codigo_error == CodigoError.ERROR_INTERNO:
        return 500
    return 400


@method_decorator(csrf_exempt, name="dispatch")
class McpEndpointView(View):
    http_method_names = ["post"]

    def post(self, request: HttpRequest) -> HttpResponse:
        try:
            protocolo_headers.validar_origin(
                request.headers.get("Origin"),
                # Sin envolver en list(): esa llamada partía una cadena mal
                # configurada en caracteres y dejaba ciego al guardia que
                # justamente busca detectar ese error de despliegue.
                permitidos=getattr(settings, "MCP_ORIGENES_PERMITIDOS", []),
            )
        except ErrorMcp as error:
            # Una lista de orígenes mal configurada es culpa del servidor. Con un
            # 403 pasaría por un rechazo legítimo y el fallo quedaría escondido.
            estado = 500 if error.codigo == CodigoError.ERROR_INTERNO else 403
            return JsonResponse(respuesta_error(None, error), status=estado)

        try:
            cuerpo = json.loads(request.body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            error = ErrorMcp(CodigoError.PARSE_ERROR, "El cuerpo no es JSON válido.")
            return JsonResponse(respuesta_error(None, error), status=400)

        if not isinstance(cuerpo, dict):
            error = ErrorMcp(
                CodigoError.PETICION_INVALIDA,
                "El cuerpo debe ser un objeto JSON-RPC.",
            )
            return JsonResponse(respuesta_error(None, error), status=400)

        # Una petición sin 'id' es una notificación y el cliente no espera
        # respuesta. Se mira la clave y no su valor porque '"id": null' sí es una
        # petición y debe contestarse.
        es_notificacion = "id" not in cuerpo
        peticion_id = cuerpo.get("id")
        metodo = cuerpo.get("method")

        if not isinstance(metodo, str):
            return self._fallo(
                es_notificacion,
                peticion_id,
                ErrorMcp(
                    CodigoError.PETICION_INVALIDA,
                    "La petición no declara un método válido.",
                ),
                400,
            )

        parametros: Any = cuerpo.get("params") or {}

        if not isinstance(parametros, dict):
            return self._fallo(
                es_notificacion,
                peticion_id,
                ErrorMcp(
                    CodigoError.PARAMETROS_INVALIDOS,
                    "Este servidor solo admite 'params' como objeto, no como lista.",
                ),
                400,
            )

        nombre = parametros.get("name") or parametros.get("uri")

        try:
            protocolo_headers.validar_headers(
                dict(request.headers), metodo=metodo, nombre=nombre
            )
            contexto = self._construir_contexto(request)
            resultado = despachar(metodo, parametros, contexto)
        except _SinAutenticar:
            return self._fallo(
                es_notificacion,
                peticion_id,
                ErrorMcp(CodigoError.PERMISO_DENEGADO, "Se requiere autenticación."),
                403,
            )
        except ErrorMcp as error:
            return self._fallo(
                es_notificacion, peticion_id, error, _estado_http(error.codigo)
            )
        except Exception:
            logger.exception("Fallo no controlado atendiendo %s", metodo)
            return self._fallo(
                es_notificacion,
                peticion_id,
                ErrorMcp(
                    CodigoError.ERROR_INTERNO,
                    "Ocurrió un error interno atendiendo la solicitud.",
                ),
                500,
            )

        if es_notificacion:
            return HttpResponse(status=202)

        return JsonResponse(respuesta_ok(peticion_id, resultado))

    def _fallo(
        self,
        es_notificacion: bool,
        peticion_id: Any,
        error: ErrorMcp,
        estado: int,
    ) -> HttpResponse:
        """Traduce un error a respuesta, salvo que nadie esté esperándola.

        Una notificación que falla se queda en el log: devolverle el error
        obligaría al cliente a leer una respuesta que el protocolo dice que no
        habrá.
        """
        if es_notificacion:
            logger.warning(
                "Notificación descartada (%s): %s", error.codigo, error.mensaje
            )
            return HttpResponse(status=202)

        return JsonResponse(respuesta_error(peticion_id, error), status=estado)

    def _construir_contexto(self, request: HttpRequest) -> Any:
        # La Tarea 18 sustituye esto por la verificación del token OAuth.
        if getattr(settings, "MCP_PERMITIR_ANONIMO", False):
            return _ContextoAnonimo()

        raise _SinAutenticar()
```


```python
# ewoa/mcp/urls.py
from django.urls import re_path

from ewoa.mcp.views import McpEndpointView

app_name = "mcp"

# La barra final es opcional: APPEND_SLASH solo añade la barra, nunca la quita, así
# que sin esto '/mcp/' devolvería la página HTML de 404 en vez de un sobre JSON-RPC.
urlpatterns = [
    re_path(r"^mcp/?$", McpEndpointView.as_view(), name="endpoint"),
]
```


- [ ] **Paso 4: Montar la ruta y añadir las opciones de configuración**

En `config/urls.py`, dentro del bloque `urlpatterns += [...]` que ya monta la API,
añadir la línea:

```python
    path("", include("ewoa.mcp.urls")),
```

En `config/settings/base.py`, al final del archivo, añadir el bloque de configuración:

```python
# ------------------------------------------------------------------------------
# SERVIDOR MCP
# ------------------------------------------------------------------------------
MCP_PERMITIR_ANONIMO = env.bool("MCP_PERMITIR_ANONIMO", default=False)
MCP_ORIGENES_PERMITIDOS = env.list(
    "MCP_ORIGENES_PERMITIDOS",
    default=["https://chatgpt.com", "https://claude.ai"],
)
MCP_RESOURCE_URL = env("MCP_RESOURCE_URL", default="http://localhost:8085/mcp")
MCP_ISSUER_URL = env("MCP_ISSUER_URL", default="http://localhost:8085")
```

- [ ] **Paso 5: Ejecutar el test y verificar que pasa**

Ejecutar: `pytest ewoa/mcp/tests/test_endpoint.py -v`
Esperado: PASA, 5 tests

- [ ] **Paso 6: Ejecutar toda la batería de la app**

Ejecutar: `pytest ewoa/mcp -v`
Esperado: PASA, 31 tests

- [ ] **Paso 7: Commit**

```bash
git add ewoa/mcp/views.py ewoa/mcp/urls.py ewoa/mcp/tests/test_endpoint.py config/urls.py config/settings/base.py
git commit -m "feat(mcp): expose POST /mcp endpoint with header validation"
```

---

### Tarea 7: Negociación de versión y conformidad HTTP

Esta tarea nació de verificar contra los clientes reales antes de construir el OAuth.
Anthropic anunció el soporte de `2026-07-28` como "en despliegue", y la documentación de
conectores personalizados de Claude sigue listando `2025-03-26`, `2025-06-18` y
`2025-11-25`. Un servidor que solo acepte `2026-07-28` no conecta con Claude hoy.

Además, al releer la especificación aparecieron tres incumplimientos en lo ya construido.

**Qué cambia:**

1. **Tres revisiones aceptadas:** `2025-06-18`, `2025-11-25` y `2026-07-28`. No se admite
   `2025-03-26`, que es la única que no define el header `MCP-Protocol-Version` y
   obligaría a adivinar la versión de las peticiones que lo omiten.
2. **Los headers espejo solo se exigen desde `2026-07-28`.** `Mcp-Method` y `Mcp-Name` no
   existían antes, así que exigirlos rompería a los clientes de las revisiones previas. Si
   llegan en una revisión antigua, se validan igualmente cuando estén presentes: un espejo
   que contradice al cuerpo es una contradicción en cualquier versión.
3. **El header de versión debe coincidir con `_meta`.** Desde `2026-07-28` el cuerpo lleva
   `params._meta["io.modelcontextprotocol/protocolVersion"]`, y la especificación exige
   rechazar con `-32020` si no concuerda con el header. Es el mismo mecanismo de espejo,
   aplicado a la versión.
4. **`initialize` y `notifications/initialized` para las revisiones antiguas.** El
   handshake se eliminó en `2026-07-28`, pero las anteriores lo exigen. El servidor
   responde con la versión negociada y sus capacidades, y no emite `Mcp-Session-Id`:
   operar sin sesión es válido y mantiene el servidor sin estado en todas las versiones.
5. **`server/discover` para `2026-07-28`.** Es el sustituto opcional del handshake, para
   que un cliente consulte capacidades cuando las necesite.
6. **Un método inexistente devuelve HTTP 404, no 400.** La especificación lo pide
   explícitamente, y el cuerpo JSON-RPC con `-32601` es lo que distingue este caso del
   `404` de un servidor heredado que no expone el endpoint moderno.
7. **Una versión no soportada devuelve un error estructurado** que enumera las versiones
   admitidas, para que el cliente pueda renegociar en lugar de solo fallar.

**Archivos:**
- Modificar: `ewoa/mcp/constants.py`, `ewoa/mcp/protocol/headers.py`,
  `ewoa/mcp/protocol/dispatcher.py`, `ewoa/mcp/views.py`
- Crear: `ewoa/mcp/protocol/versiones.py`
- Test: `ewoa/mcp/tests/test_versiones.py`, y ampliar `test_headers.py` y `test_endpoint.py`

- [ ] **Paso 1: Escribir el test que falla**

```python
# ewoa/mcp/tests/test_versiones.py
import pytest

from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.protocol.versiones import (
    VERSION_SIN_HANDSHAKE,
    exige_headers_espejo,
    negociar_version,
    version_declarada_en_meta,
)


def test_las_tres_revisiones_estan_admitidas():
    for version in ("2025-06-18", "2025-11-25", "2026-07-28"):
        assert negociar_version(version) == version


def test_una_revision_desconocida_enumera_las_admitidas():
    with pytest.raises(ErrorMcp) as exc:
        negociar_version("2024-01-01")

    assert exc.value.codigo == CodigoError.PETICION_INVALIDA
    assert exc.value.datos["versiones_soportadas"] == [
        "2025-06-18",
        "2025-11-25",
        "2026-07-28",
    ]


def test_la_revision_mas_antigua_sin_header_de_version_no_se_admite():
    # 2025-03-26 es la única que no define MCP-Protocol-Version.
    with pytest.raises(ErrorMcp):
        negociar_version("2025-03-26")


def test_solo_la_revision_nueva_exige_los_headers_espejo():
    assert exige_headers_espejo("2026-07-28") is True
    assert exige_headers_espejo("2025-11-25") is False
    assert exige_headers_espejo("2025-06-18") is False


def test_la_constante_de_corte_es_la_revision_sin_handshake():
    assert VERSION_SIN_HANDSHAKE == "2026-07-28"


def test_lee_la_version_declarada_en_meta():
    parametros = {
        "_meta": {"io.modelcontextprotocol/protocolVersion": "2026-07-28"},
    }

    assert version_declarada_en_meta(parametros) == "2026-07-28"


def test_devuelve_none_cuando_no_hay_meta():
    assert version_declarada_en_meta({}) is None


def test_meta_que_no_es_diccionario_no_revienta():
    assert version_declarada_en_meta({"_meta": "cualquier cosa"}) is None
```

- [ ] **Paso 2: Ejecutar el test y verificar que falla**

Ejecutar: `docker exec ewoa_testing_django pytest ewoa/mcp/tests/test_versiones.py -v`
Esperado: FALLA con `ModuleNotFoundError: No module named 'ewoa.mcp.protocol.versiones'`

- [ ] **Paso 3: Escribir el módulo de versiones**

```python
# ewoa/mcp/protocol/versiones.py
"""Negociación de la revisión del protocolo.

Se admiten tres revisiones porque los clientes comerciales van por detrás de la
especificación: cuando esto se escribió, Claude todavía anunciaba soporte para
las de 2025 mientras la de 2026-07-28 estaba en despliegue.

La diferencia que importa entre ellas es el transporte. Hasta 2025-11-25 hay
handshake ``initialize`` y no existen los headers espejo. Desde 2026-07-28 no hay
handshake, el protocolo es sin estado y los headers espejo son obligatorios.
"""

from __future__ import annotations

from typing import Any

from ewoa.mcp.constants import VERSIONES_ACEPTADAS
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp

VERSION_SIN_HANDSHAKE = "2026-07-28"

CLAVE_VERSION_EN_META = "io.modelcontextprotocol/protocolVersion"


def versiones_soportadas() -> list[str]:
    return sorted(VERSIONES_ACEPTADAS)


def negociar_version(solicitada: str) -> str:
    if solicitada not in VERSIONES_ACEPTADAS:
        raise ErrorMcp(
            CodigoError.PETICION_INVALIDA,
            f"Versión de protocolo no soportada: '{solicitada}'.",
            datos={"versiones_soportadas": versiones_soportadas()},
        )
    return solicitada


def exige_headers_espejo(version: str) -> bool:
    """Los headers ``Mcp-Method`` y ``Mcp-Name`` nacieron con la revisión sin handshake."""
    return version >= VERSION_SIN_HANDSHAKE


def tiene_handshake(version: str) -> bool:
    return version < VERSION_SIN_HANDSHAKE


def version_declarada_en_meta(parametros: dict[str, Any]) -> str | None:
    meta = parametros.get("_meta")
    if not isinstance(meta, dict):
        return None

    declarada = meta.get(CLAVE_VERSION_EN_META)
    return declarada if isinstance(declarada, str) else None
```

Las comparaciones con `>=` y `<` funcionan porque las revisiones se nombran con fechas
ISO, que ordenan igual como texto que cronológicamente. Si alguna vez cambia ese esquema
de nombres, esta función es el único sitio a tocar.

- [ ] **Paso 4: Ampliar las constantes**

En `ewoa/mcp/constants.py`, sustituir la definición de versiones:

```python
PROTOCOL_VERSION = "2026-07-28"

VERSIONES_ACEPTADAS = frozenset({"2025-06-18", "2025-11-25", PROTOCOL_VERSION})
```

`PROTOCOL_VERSION` sigue siendo la revisión nativa, la que se anuncia y con la que se
responde a un handshake antiguo.

- [ ] **Paso 5: Hacer condicional la exigencia de los headers espejo**

En `ewoa/mcp/protocol/headers.py`, `validar_headers` pasa a recibir la versión ya
negociada y a decidir con ella. La regla es: en la revisión nueva los headers espejo son
obligatorios; en las antiguas son opcionales, pero si llegan se validan igual, porque un
espejo que contradice al cuerpo es una contradicción en cualquier versión.

```python
def validar_headers(
    headers: Mapping[str, str],
    metodo: str,
    nombre: str | None,
) -> str:
    """Valida los headers y devuelve la versión de protocolo negociada."""
    normalizados = _normalizar_claves(headers)

    version = negociar_version(normalizados.get("mcp-protocol-version") or "")
    espejo_obligatorio = exige_headers_espejo(version)

    metodo_header = normalizados.get("mcp-method")
    if not metodo_header:
        if espejo_obligatorio:
            raise ErrorMcp(
                CodigoError.PETICION_INVALIDA,
                "Falta el header obligatorio 'Mcp-Method'.",
            )
    elif metodo_header != metodo:
        raise ErrorMcp(
            CodigoError.HEADERS_NO_COINCIDEN,
            "El header 'Mcp-Method' no coincide con el método del cuerpo JSON-RPC.",
        )

    _validar_espejo_de_nombre(
        normalizados, metodo, nombre, espejo_obligatorio=espejo_obligatorio
    )

    return version
```

`negociar_version` sobre la cadena vacía ya produce el error de versión no soportada con
la lista de admitidas, así que la comprobación de "falta el header" queda cubierta por el
mismo camino. Extrae la lógica del nombre a `_validar_espejo_de_nombre`, conservando las
reglas que ya están probadas: contradicción si llega sin original, obligatorio si el
método lo exige, y comparación tras decodificar base64.

- [ ] **Paso 6: Comprobar que el header de versión coincide con `_meta`**

En `ewoa/mcp/views.py`, después de validar los headers:

```python
            version = protocolo_headers.validar_headers(
                request.headers, metodo=metodo, nombre=nombre
            )

            declarada = version_declarada_en_meta(parametros)
            if declarada is not None and declarada != version:
                raise ErrorMcp(
                    CodigoError.HEADERS_NO_COINCIDEN,
                    "El header 'MCP-Protocol-Version' no coincide con la versión "
                    "declarada en '_meta'.",
                )
```

- [ ] **Paso 7: Añadir `initialize`, `notifications/initialized` y `server/discover`**

En `ewoa/mcp/protocol/dispatcher.py`:

```python
def _capacidades() -> dict[str, Any]:
    return {
        "tools": {"listChanged": False},
        "resources": {"subscribe": False, "listChanged": False},
        "prompts": {"listChanged": False},
    }


def _informacion_del_servidor() -> dict[str, Any]:
    return {"name": "oceanic-erp", "title": "Oceanic ERP", "version": "1.0.0"}


def _manejar_initialize(parametros: dict[str, Any], _contexto: Any) -> dict[str, Any]:
    """Handshake de las revisiones anteriores a 2026-07-28.

    No se emite ``Mcp-Session-Id``: operar sin sesión es válido y mantiene el
    servidor sin estado también para los clientes antiguos.
    """
    solicitada = parametros.get("protocolVersion") or PROTOCOL_VERSION
    return {
        "protocolVersion": negociar_version(solicitada),
        "capabilities": _capacidades(),
        "serverInfo": _informacion_del_servidor(),
    }


def _manejar_server_discover(
    _parametros: dict[str, Any], _contexto: Any
) -> dict[str, Any]:
    """Sustituto opcional del handshake en la revisión sin estado."""
    return {
        "protocolVersion": PROTOCOL_VERSION,
        "capabilities": _capacidades(),
        "serverInfo": _informacion_del_servidor(),
    }
```

Regístralos en `_MANEJADORES` junto a los existentes, y añade
`"notifications/initialized"` apuntando a un manejador que devuelva `{}`: llega como
notificación, así que la vista responderá `202` sin cuerpo de todos modos.

- [ ] **Paso 8: Devolver 404 en método inexistente**

En `_estado_http` de `ewoa/mcp/views.py`:

```python
    if codigo_error == CodigoError.METODO_NO_ENCONTRADO:
        return 404
```

La especificación lo exige, y el cuerpo JSON-RPC con `-32601` es lo que distingue este
caso del `404` de un servidor heredado que no expone el endpoint moderno. Ajusta
`test_endpoint.py` y `test_dispatcher.py` donde esperen 400 para un método desconocido.

- [ ] **Paso 9: Tests de extremo a extremo de las tres revisiones**

Añade a `ewoa/mcp/tests/test_endpoint.py`:

```python
def test_cliente_de_2025_06_18_puede_hacer_handshake():
    respuesta = Client().post(
        "/mcp",
        data=json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2025-06-18"},
            }
        ),
        content_type="application/json",
        HTTP_MCP_PROTOCOL_VERSION="2025-06-18",
    )

    assert respuesta.status_code == 200
    assert respuesta.json()["result"]["protocolVersion"] == "2025-06-18"


def test_cliente_antiguo_no_necesita_los_headers_espejo():
    respuesta = Client().post(
        "/mcp",
        data=json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}),
        content_type="application/json",
        HTTP_MCP_PROTOCOL_VERSION="2025-11-25",
    )

    assert respuesta.status_code == 200


def test_cliente_nuevo_si_necesita_los_headers_espejo():
    respuesta = Client().post(
        "/mcp",
        data=json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/list"}),
        content_type="application/json",
        HTTP_MCP_PROTOCOL_VERSION="2026-07-28",
    )

    assert respuesta.status_code == 400
    assert respuesta.json()["error"]["code"] == -32600


def test_version_no_soportada_enumera_las_admitidas():
    respuesta = Client().post(
        "/mcp",
        data=json.dumps({"jsonrpc": "2.0", "id": 4, "method": "tools/list"}),
        content_type="application/json",
        HTTP_MCP_PROTOCOL_VERSION="2024-01-01",
        HTTP_MCP_METHOD="tools/list",
    )

    assert respuesta.status_code == 400
    assert respuesta.json()["error"]["data"]["versiones_soportadas"] == [
        "2025-06-18",
        "2025-11-25",
        "2026-07-28",
    ]


def test_meta_que_contradice_el_header_de_version_se_rechaza():
    respuesta = Client().post(
        "/mcp",
        data=json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/list",
                "params": {
                    "_meta": {
                        "io.modelcontextprotocol/protocolVersion": "2025-06-18"
                    }
                },
            }
        ),
        content_type="application/json",
        HTTP_MCP_PROTOCOL_VERSION="2026-07-28",
        HTTP_MCP_METHOD="tools/list",
    )

    assert respuesta.status_code == 400
    assert respuesta.json()["error"]["code"] == -32020


def test_metodo_desconocido_devuelve_404():
    respuesta = Client().post(
        "/mcp",
        data=json.dumps({"jsonrpc": "2.0", "id": 6, "method": "no/existe"}),
        content_type="application/json",
        HTTP_MCP_PROTOCOL_VERSION="2026-07-28",
        HTTP_MCP_METHOD="no/existe",
    )

    assert respuesta.status_code == 404
    assert respuesta.json()["error"]["code"] == -32601


def test_server_discover_anuncia_capacidades():
    respuesta = Client().post(
        "/mcp",
        data=json.dumps({"jsonrpc": "2.0", "id": 7, "method": "server/discover"}),
        content_type="application/json",
        HTTP_MCP_PROTOCOL_VERSION="2026-07-28",
        HTTP_MCP_METHOD="server/discover",
    )

    assert respuesta.status_code == 200
    resultado = respuesta.json()["result"]
    assert resultado["protocolVersion"] == "2026-07-28"
    assert resultado["serverInfo"]["name"] == "oceanic-erp"
```

Estos tests necesitan la fixture `_permitir_anonimo` que ya existe en el archivo.

- [ ] **Paso 10: Ejecutar toda la batería**

Ejecutar: `docker exec ewoa_testing_django pytest ewoa/mcp -v`
Esperado: todas en verde salvo los errores conocidos de la base de datos compartida

- [ ] **Paso 11: Commit**

```bash
git add ewoa/mcp/protocol/versiones.py ewoa/mcp/protocol/headers.py ewoa/mcp/protocol/dispatcher.py ewoa/mcp/views.py ewoa/mcp/constants.py ewoa/mcp/tests
git commit -m "feat(mcp): negotiate protocol version across three revisions"
```

---

### Tarea 8: Servicio de despliegue

El plan original suponía que Traefik se configuraba con etiquetas de Docker y enrutaba por
host. No es así: este proyecto lo configura por archivo, con `providers.file`, y en pruebas
enruta por prefijo de ruta. La tarea quedó adaptada a esa realidad.

**Dónde vive cada superficie.** El endpoint MCP va a su propio host y contenedor, porque
recibe tráfico automatizado y conviene que no compita por los workers que atienden a los
usuarios. El servidor de autorización, en cambio, **se queda en el host del ERP**: la
pantalla de consentimiento reutiliza la sesión Django del usuario, y su cookie no viajaría
a un dominio distinto. Ponerlo aparte obligaría a iniciar sesión otra vez solo para
autorizar el asistente.

**Archivos:**
- Modificar: `testing.yml`, `production.yml`
- Modificar: `compose/testing/traefik/traefik.yml`, `compose/production/traefik/traefik.yml`

- [x] **Paso 1: Añadir el servicio `mcp` a `testing.yml`**

Misma imagen y mismo código que `django`, con tres diferencias que importan: arranca
`uvicorn` directamente en el puerto 8086 en lugar del script `start`, para no repetir las
migraciones ni el `collectstatic` que ya hace el servicio principal; fija
`MCP_PERMITIR_ANONIMO=False`; y solo hace `expose`, sin publicar puerto al host, porque
todo su tráfico entra por Traefik.

- [x] **Paso 2: Añadir el router y el servicio a `compose/testing/traefik/traefik.yml`**

Un router con `Host(...)` y prioridad 20, por encima del `app-router` que captura
`PathPrefix(/)` con prioridad 1, más un middleware `mcp-ratelimit` propio de 10 peticiones
de media y 20 de ráfaga. Es más estricto que el del ERP porque este tráfico viene de
asistentes que reintentan solos; el límite fino por token y por empresa vive en la
aplicación y llega en la Tarea 19.

- [x] **Paso 3: Levantar y comprobar**

```bash
docker compose -p erp-web-back-dev -f testing.yml up -d --no-deps mcp
```

Los contenedores existentes pertenecen al proyecto compose `erp-web-back-dev`, así que hay
que pasar `-p` para que el servicio entre en la misma red en vez de crear una nueva.

Comprobación desde dentro de la red, con los resultados que se obtuvieron:

| Petición | Respuesta |
|---|---|
| `POST /mcp` sin token | `403` con `-32001` |
| `GET /mcp` | `405` |
| `POST /mcp` con versión `1999-01-01` | `400` enumerando las tres revisiones admitidas |
| `GET /.well-known/oauth-protected-resource` | `404`, correcto: llega en la Tarea 12 |

El `403` pasará a ser `401` con `WWW-Authenticate` en la Tarea 18, que es lo que dispara
el descubrimiento de OAuth en los clientes.

- [x] **Paso 4: Replicar en `production.yml` y su Traefik**

Mismo servicio con cuatro workers en lugar de dos, y dos routers, uno por cada punto de
entrada, con `certResolver: letsencrypt` en el seguro. El router MCP no lleva el middleware
`csrf` que sí llevan los del ERP, porque no usa formularios ni cookies: se autentica con un
token Bearer.

**Discrepancia de dominios, pendiente de confirmar.** El `traefik.yml` de producción apunta
hoy a `pruebasika.kostazul.com`, no a `pymesoftware.co`. Los routers MCP se escribieron con
`mcp.pymesoftware.co`, que fue el host acordado, pero el valor real debe confirmarse antes
de desplegar. Todo lo que la aplicación necesita saber viene de `MCP_RESOURCE_URL` y
`MCP_ISSUER_URL`, así que ajustar el host es cambiar esas dos variables y la regla del
router.

- [x] **Paso 5: Commit**

```bash
git add testing.yml production.yml compose/testing/traefik/traefik.yml compose/production/traefik/traefik.yml
git commit -m "feat(mcp): deploy MCP endpoint as its own container behind Traefik"
```

---

### Tarea 9: Dependencias

**Archivos:**
- Modificar: `requirements/base.txt`, `config/settings/base.py`

Solo se añade `PyJWT`. **No se usa `django-oauth-toolkit`**: la revisión `2026-07-28`
exige registro dinámico de clientes, el parámetro `iss` de RFC 9207 y la validación de
indicador de recurso de RFC 8707, y ninguna de las tres viene lista en esa biblioteca.
Habría que sobrescribir sus vistas de autorización y token de todos modos, así que se
paga el peso de la dependencia sin ahorrar trabajo. El flujo que necesitamos es uno solo
y se implementa completo en las Tareas 14 a 16.

- [x] **Paso 1: Fijar la versión de PyJWT**

`PyJWT 2.13.0` **ya estaba instalado** en la imagen, arrastrado como dependencia
transitiva de `google-auth`, junto con `cryptography 50.0.0`. Aun así hay que declararlo
en `requirements/base.txt`: dependemos de él directamente y, si el paquete que lo arrastra
deja de hacerlo en una actualización, el servidor de autorización se rompería sin que nada
lo anticipara.

```
PyJWT[crypto]==2.13.0  # https://github.com/jpadilla/pyjwt
```

Verificado que la firma RS256 funciona de extremo a extremo con esa versión y que un token
con audiencia ajena se rechaza, que es la garantía de RFC 8707 sobre la que se apoya el
resto del diseño.

- [ ] **Paso 2: Añadir la configuración OAuth**

En `config/settings/base.py`, junto al bloque MCP de la Tarea 6:

```python
# Par de claves RSA con el que se firman los access tokens. Sin valor por
# defecto a propósito: un servidor que arranque con una clave conocida emitiría
# tokens que cualquiera podría falsificar. La ausencia se detecta al emitir.
MCP_JWT_PRIVATE_KEY = env("MCP_JWT_PRIVATE_KEY", default="")
MCP_JWT_PUBLIC_KEY = env("MCP_JWT_PUBLIC_KEY", default="")
MCP_ACCESS_TOKEN_MINUTOS = env.int("MCP_ACCESS_TOKEN_MINUTOS", default=15)
MCP_REFRESH_TOKEN_DIAS = env.int("MCP_REFRESH_TOKEN_DIAS", default=30)
```

- [ ] **Paso 3: Generar el par de claves para el entorno local**

```bash
openssl genrsa -out /tmp/mcp_jwt_private.pem 2048
openssl rsa -in /tmp/mcp_jwt_private.pem -pubout -out /tmp/mcp_jwt_public.pem
```

Cargar el contenido en `.envs/.local/.django` como `MCP_JWT_PRIVATE_KEY` y
`MCP_JWT_PUBLIC_KEY`. **La clave privada no se versiona nunca.** En producción va al
gestor de secretos que ya usa el despliegue.

- [ ] **Paso 4: Verificar que el proyecto arranca**

Ejecutar: `python manage.py check`
Esperado: `System check identified no issues`

- [ ] **Paso 5: Commit**

```bash
git add requirements/base.txt config/settings/base.py
git commit -m "chore(mcp): add PyJWT dependency and OAuth settings"
```

---

### Tarea 10: Modelos y enrutamiento de base de datos

`McpClient` y `McpConexion` viven en la base `default`, porque referencian `users.User`.
`McpAuditEntry` vive en la base de la empresa, porque es dato operativo del tenant.

**Archivos:**
- Crear: `ewoa/mcp/models/__init__.py`, `cliente.py`, `conexion.py`, `auditoria.py`
- Modificar: `ewoa/core/routers.py`
- Test: `ewoa/mcp/tests/test_modelos.py`, `ewoa/mcp/tests/test_router.py`

- [ ] **Paso 1: Escribir los tests que fallan**

```python
# ewoa/mcp/tests/test_modelos.py
import pytest

from ewoa.mcp.models import McpAuditEntry, McpClient, McpConexion
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def test_cliente_se_representa_por_su_nombre():
    cliente = McpClient.objects.create(
        client_id="abc123",
        nombre="ChatGPT",
        redirect_uris="https://chatgpt.com/callback",
        application_type="web",
    )

    assert str(cliente) == "ChatGPT"


def test_conexion_vincula_usuario_cliente_y_empresa():
    usuario = UserFactory()
    cliente = McpClient.objects.create(
        client_id="abc123",
        nombre="Claude",
        redirect_uris="https://claude.ai/callback",
        application_type="web",
    )

    conexion = McpConexion.objects.create(
        usuario=usuario,
        cliente=cliente,
        empresa_id=42,
        scopes="erp:productos:read",
    )

    assert conexion.empresa_id == 42
    assert conexion.revocada_en is None


def test_conexion_expone_sus_scopes_como_conjunto():
    usuario = UserFactory()
    cliente = McpClient.objects.create(
        client_id="xyz",
        nombre="Gemini",
        redirect_uris="https://gemini.google.com/callback",
        application_type="web",
    )
    conexion = McpConexion.objects.create(
        usuario=usuario,
        cliente=cliente,
        empresa_id=1,
        scopes="erp:productos:read erp:terceros:read",
    )

    assert conexion.scopes_como_conjunto() == frozenset(
        {"erp:productos:read", "erp:terceros:read"}
    )


def test_refresh_token_nace_sin_consumir():
    import datetime as dt

    from django.utils import timezone

    from ewoa.mcp.models import McpRefreshToken

    usuario = UserFactory()
    cliente = McpClient.objects.create(
        client_id="refresh-1",
        nombre="ChatGPT",
        redirect_uris="https://chatgpt.com/callback",
        application_type="web",
    )
    conexion = McpConexion.objects.create(
        usuario=usuario,
        cliente=cliente,
        empresa_id=42,
        scopes="erp:productos:read",
    )

    refresh = McpRefreshToken.objects.create(
        conexion=conexion,
        token_hash="a" * 64,
        expira_en=timezone.now() + dt.timedelta(days=30),
    )

    assert refresh.fue_consumido is False
    assert refresh.reemplazado_por is None


def test_entrada_de_auditoria_guarda_la_metrica_de_la_llamada():
    entrada = McpAuditEntry.objects.create(
        usuario_id=1,
        empresa_id=42,
        client_id="abc123",
        tool="buscar_productos",
        argumentos={"texto": "coca"},
        filas_devueltas=3,
        duracion_ms=120,
        exitoso=True,
        jti="00000000-0000-0000-0000-000000000000",
    )

    assert entrada.exitoso is True
    assert entrada.filas_devueltas == 3
```

```python
# ewoa/mcp/tests/test_router.py
from ewoa.core.routers import DynamicDatabaseRouter


def test_los_modelos_globales_de_mcp_van_a_default():
    router = DynamicDatabaseRouter()

    assert router.db_for_read(_modelo_falso("mcp", "mcpclient")) == "default"
    assert router.db_for_read(_modelo_falso("mcp", "mcpconexion")) == "default"
    assert router.db_for_read(_modelo_falso("mcp", "mcprefreshtoken")) == "default"


def test_la_auditoria_mcp_no_se_fuerza_a_default():
    router = DynamicDatabaseRouter()

    assert router.db_for_read(_modelo_falso("mcp", "mcpauditentry")) != "default"


def _modelo_falso(app_label: str, model_name: str):
    class _Meta:
        pass

    _Meta.app_label = app_label
    _Meta.model_name = model_name

    class _Modelo:
        _meta = _Meta

    return _Modelo
```

- [ ] **Paso 2: Ejecutar los tests y verificar que fallan**

Ejecutar: `pytest ewoa/mcp/tests/test_modelos.py ewoa/mcp/tests/test_router.py -v`
Esperado: FALLA con `ModuleNotFoundError: No module named 'ewoa.mcp.models'`

- [ ] **Paso 3: Escribir los modelos**

```python
# ewoa/mcp/models/__init__.py
from ewoa.mcp.models.auditoria import McpAuditEntry
from ewoa.mcp.models.cliente import McpClient
from ewoa.mcp.models.conexion import McpConexion
from ewoa.mcp.models.refresh import McpRefreshToken

__all__ = ["McpAuditEntry", "McpClient", "McpConexion", "McpRefreshToken"]
```

```python
# ewoa/mcp/models/cliente.py
from django.db import models

from ewoa.core.models.mixins import CreateUpdateMixin


class McpClient(CreateUpdateMixin):
    """Cliente OAuth registrado, normalmente por registro dinámico."""

    client_id = models.CharField(max_length=100, unique=True)
    nombre = models.CharField(max_length=150)
    redirect_uris = models.TextField(help_text="URIs separadas por espacio")
    application_type = models.CharField(
        max_length=20,
        choices=[("web", "Web"), ("native", "Nativa")],
        default="web",
    )
    registrado_dinamicamente = models.BooleanField(default=True)
    activo = models.BooleanField(default=True)

    class Meta:
        db_table = "mcp_cliente"
        verbose_name = "Cliente MCP"
        verbose_name_plural = "Clientes MCP"

    def __str__(self) -> str:
        return self.nombre
```

```python
# ewoa/mcp/models/conexion.py
from django.conf import settings
from django.db import models

from ewoa.core.models.mixins import CreateUpdateMixin


class McpConexion(CreateUpdateMixin):
    """Consentimiento de un usuario para un cliente sobre una empresa concreta.

    La empresa se fija aquí y se copia al claim del token. Un usuario con acceso a
    varias empresas necesita una conexión por empresa.
    """

    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="conexiones_mcp",
    )
    cliente = models.ForeignKey(
        "mcp.McpClient",
        on_delete=models.CASCADE,
        related_name="conexiones",
    )
    empresa_id = models.IntegerField()
    scopes = models.TextField(help_text="Scopes separados por espacio")
    ultimo_uso = models.DateTimeField(null=True, blank=True)
    revocada_en = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "mcp_conexion"
        verbose_name = "Conexión MCP"
        verbose_name_plural = "Conexiones MCP"
        unique_together = ("usuario", "cliente", "empresa_id")

    def __str__(self) -> str:
        return f"{self.usuario} → {self.cliente} (empresa {self.empresa_id})"

    def scopes_como_conjunto(self) -> frozenset[str]:
        return frozenset(self.scopes.split())

    @property
    def esta_activa(self) -> bool:
        return self.revocada_en is None
```

```python
# ewoa/mcp/models/refresh.py
from django.db import models


class McpRefreshToken(models.Model):
    """Refresh token rotativo.

    Se guarda solo el hash: si la base se filtra, los tokens no son utilizables.
    Al rotar, el token consumido queda con ``reemplazado_por`` apuntando al nuevo.
    Si alguien presenta un token ya reemplazado es señal de robo, y la conexión
    entera se revoca.
    """

    conexion = models.ForeignKey(
        "mcp.McpConexion",
        on_delete=models.CASCADE,
        related_name="refresh_tokens",
    )
    token_hash = models.CharField(max_length=64, unique=True)
    creado_en = models.DateTimeField(auto_now_add=True)
    expira_en = models.DateTimeField()
    consumido_en = models.DateTimeField(null=True, blank=True)
    reemplazado_por = models.OneToOneField(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reemplaza_a",
    )

    class Meta:
        db_table = "mcp_refresh_token"
        verbose_name = "Refresh token MCP"
        verbose_name_plural = "Refresh tokens MCP"

    def __str__(self) -> str:
        return f"Refresh de {self.conexion_id} ({self.token_hash[:8]}…)"

    @property
    def fue_consumido(self) -> bool:
        return self.consumido_en is not None
```

```python
# ewoa/mcp/models/auditoria.py
from django.db import models


class McpAuditEntry(models.Model):
    """Bitácora de llamadas MCP. Vive en la base de datos de la empresa."""

    creado_en = models.DateTimeField(auto_now_add=True, db_index=True)
    usuario_id = models.IntegerField()
    empresa_id = models.IntegerField(db_index=True)
    client_id = models.CharField(max_length=100)
    tool = models.CharField(max_length=100, db_index=True)
    argumentos = models.JSONField(default=dict)
    filas_devueltas = models.IntegerField(default=0)
    duracion_ms = models.IntegerField(default=0)
    exitoso = models.BooleanField(default=True)
    mensaje_error = models.TextField(blank=True, default="")
    jti = models.CharField(max_length=64, db_index=True)

    class Meta:
        db_table = "mcp_auditoria"
        verbose_name = "Llamada MCP"
        verbose_name_plural = "Llamadas MCP"
        ordering = ("-creado_en",)

    def __str__(self) -> str:
        return f"{self.tool} @ {self.creado_en:%Y-%m-%d %H:%M}"
```

Confirmar que `CreateUpdateMixin` existe en `ewoa/core/models/mixins.py` y que aporta
`created_at` y `updated_at`. Si el nombre difiere, usar el que exista en el archivo.

- [ ] **Paso 4: Añadir la regla al router**

En `ewoa/core/routers.py`, dentro de `DynamicDatabaseRouter`, localizar el conjunto de
apps que se fuerzan a `default` y añadir la lógica al inicio de `db_for_read` y
`db_for_write`:

```python
        if modelo._meta.app_label == "mcp":
            # La auditoría es dato del tenant; el resto de la app es global.
            if modelo._meta.model_name == "mcpauditentry":
                return None
            return "default"
```

Aplicar el mismo bloque en `allow_migrate`, devolviendo `db == "default"` para los
modelos globales.

- [ ] **Paso 5: Crear y aplicar migraciones**

```bash
python manage.py makemigrations mcp
python manage.py migrate mcp
```

Esperado: se crea `ewoa/mcp/migrations/0001_initial.py` con cuatro modelos.

- [ ] **Paso 6: Ejecutar los tests y verificar que pasan**

Ejecutar: `pytest ewoa/mcp/tests/test_modelos.py ewoa/mcp/tests/test_router.py -v`
Esperado: PASA, 7 tests (5 de modelos, 2 de enrutamiento)

- [ ] **Paso 7: Commit**

```bash
git add ewoa/mcp/models ewoa/mcp/migrations ewoa/core/routers.py ewoa/mcp/tests/test_modelos.py ewoa/mcp/tests/test_router.py
git commit -m "feat(mcp): add client, connection and audit models with routing rules"
```

---

### Tarea 11: Emisión y verificación de JWT

**Archivos:**
- Crear: `ewoa/mcp/oauth/__init__.py`, `ewoa/mcp/oauth/jwt.py`
- Test: `ewoa/mcp/tests/test_jwt.py`

- [ ] **Paso 1: Escribir el test que falla**

```python
# ewoa/mcp/tests/test_jwt.py
import datetime as dt

import pytest

from ewoa.mcp.oauth.jwt import TokenInvalido, emitir_access_token, verificar_access_token

CLAVE_PRIVADA_PRUEBA = None  # se genera en el fixture


@pytest.fixture(autouse=True)
def _claves(settings):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    privada = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    settings.MCP_JWT_PRIVATE_KEY = privada.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()
    settings.MCP_JWT_PUBLIC_KEY = (
        privada.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode()
    )
    settings.MCP_ISSUER_URL = "https://auth.example.com"
    settings.MCP_RESOURCE_URL = "https://mcp.example.com/mcp"


def test_el_token_emitido_se_verifica_y_conserva_los_claims():
    token = emitir_access_token(
        usuario_id=7,
        empresa_id=42,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
    )

    claims = verificar_access_token(token)

    assert claims["sub"] == "7"
    assert claims["empresa_id"] == 42
    assert claims["scope"] == "erp:productos:read"
    assert claims["aud"] == "https://mcp.example.com/mcp"
    assert claims["iss"] == "https://auth.example.com"
    assert claims["jti"]


def test_rechaza_un_token_con_audiencia_ajena(settings):
    token = emitir_access_token(
        usuario_id=7,
        empresa_id=42,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
    )
    settings.MCP_RESOURCE_URL = "https://otro-servidor.example.com/mcp"

    with pytest.raises(TokenInvalido):
        verificar_access_token(token)


def test_rechaza_un_token_vencido():
    token = emitir_access_token(
        usuario_id=7,
        empresa_id=42,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        vigencia=dt.timedelta(seconds=-1),
    )

    with pytest.raises(TokenInvalido):
        verificar_access_token(token)


def test_rechaza_basura():
    with pytest.raises(TokenInvalido):
        verificar_access_token("esto-no-es-un-token")
```

- [ ] **Paso 2: Ejecutar el test y verificar que falla**

Ejecutar: `pytest ewoa/mcp/tests/test_jwt.py -v`
Esperado: FALLA con `ModuleNotFoundError: No module named 'ewoa.mcp.oauth'`

- [ ] **Paso 3: Escribir la implementación**

```python
# ewoa/mcp/oauth/__init__.py
```

```python
# ewoa/mcp/oauth/jwt.py
"""Emisión y verificación de access tokens.

El token es un JWT RS256 firmado por el Authorization Server. Se verifica sin
consultar la base de datos, salvo la lista de revocación en Redis, que consulta
``ewoa.mcp.oauth.revocacion``.

La audiencia se compara contra ``MCP_RESOURCE_URL``: un token emitido para otro
recurso no vale aquí, que es lo que exige RFC 8707 para evitar que un servidor
intermedio reutilice tokens ajenos.
"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

import jwt
from django.conf import settings

VIGENCIA_POR_DEFECTO = dt.timedelta(minutes=15)
_ALGORITMO = "RS256"


class TokenInvalido(Exception):
    pass


def emitir_access_token(
    usuario_id: int,
    empresa_id: int,
    client_id: str,
    scopes: frozenset[str],
    vigencia: dt.timedelta = VIGENCIA_POR_DEFECTO,
) -> str:
    ahora = dt.datetime.now(dt.timezone.utc)
    claims = {
        "iss": settings.MCP_ISSUER_URL,
        "sub": str(usuario_id),
        "aud": settings.MCP_RESOURCE_URL,
        "client_id": client_id,
        "empresa_id": empresa_id,
        "scope": " ".join(sorted(scopes)),
        "jti": str(uuid.uuid4()),
        "iat": ahora,
        "exp": ahora + vigencia,
    }
    return jwt.encode(claims, settings.MCP_JWT_PRIVATE_KEY, algorithm=_ALGORITMO)


def verificar_access_token(token: str) -> dict[str, Any]:
    try:
        return jwt.decode(
            token,
            settings.MCP_JWT_PUBLIC_KEY,
            algorithms=[_ALGORITMO],
            audience=settings.MCP_RESOURCE_URL,
            issuer=settings.MCP_ISSUER_URL,
            options={"require": ["exp", "iat", "sub", "aud", "iss", "jti"]},
        )
    except jwt.PyJWTError as exc:
        raise TokenInvalido(str(exc)) from exc
```

- [ ] **Paso 4: Ejecutar el test y verificar que pasa**

Ejecutar: `pytest ewoa/mcp/tests/test_jwt.py -v`
Esperado: PASA, 4 tests

- [ ] **Paso 5: Commit**

```bash
git add ewoa/mcp/oauth ewoa/mcp/tests/test_jwt.py
git commit -m "feat(mcp): issue and verify RS256 access tokens with audience binding"
```

---

### Tarea 12: Metadata de descubrimiento

Sin estos dos documentos, ningún cliente comercial encuentra cómo autenticarse.

**Archivos:**
- Crear: `ewoa/mcp/oauth/metadata.py`
- Modificar: `ewoa/mcp/urls.py`
- Test: `ewoa/mcp/tests/test_metadata.py`

- [ ] **Paso 1: Escribir el test que falla**

```python
# ewoa/mcp/tests/test_metadata.py
import pytest
from django.test import Client

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _urls(settings):
    settings.MCP_RESOURCE_URL = "https://mcp.example.com/mcp"
    settings.MCP_ISSUER_URL = "https://auth.example.com"


def test_metadata_de_recurso_protegido_rfc_9728():
    respuesta = Client().get("/.well-known/oauth-protected-resource")

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["resource"] == "https://mcp.example.com/mcp"
    assert cuerpo["authorization_servers"] == ["https://auth.example.com"]
    assert "erp:productos:read" in cuerpo["scopes_supported"]


def test_metadata_de_authorization_server_rfc_8414():
    respuesta = Client().get("/.well-known/oauth-authorization-server")

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["issuer"] == "https://auth.example.com"
    assert cuerpo["authorization_endpoint"].endswith("/oauth/authorize")
    assert cuerpo["token_endpoint"].endswith("/oauth/token")
    assert cuerpo["registration_endpoint"].endswith("/oauth/register")
    assert cuerpo["code_challenge_methods_supported"] == ["S256"]
    assert cuerpo["grant_types_supported"] == ["authorization_code", "refresh_token"]
    assert cuerpo["authorization_response_iss_parameter_supported"] is True
```

- [ ] **Paso 2: Ejecutar el test y verificar que falla**

Ejecutar: `pytest ewoa/mcp/tests/test_metadata.py -v`
Esperado: FALLA con 404 en ambas rutas

- [ ] **Paso 3: Escribir la implementación**

```python
# ewoa/mcp/oauth/metadata.py
"""Documentos de descubrimiento OAuth.

RFC 9728 le dice al cliente qué authorization server confía este recurso.
RFC 8414 le dice al cliente cómo hablar con ese authorization server.
``authorization_response_iss_parameter_supported`` anuncia el cumplimiento de
RFC 9207, que la revisión 2026-07-28 del protocolo MCP exige.
"""

from __future__ import annotations

from django.conf import settings
from django.http import JsonResponse

from ewoa.mcp.constants import SCOPES_SOPORTADOS


def recurso_protegido(_request) -> JsonResponse:
    return JsonResponse(
        {
            "resource": settings.MCP_RESOURCE_URL,
            "authorization_servers": [settings.MCP_ISSUER_URL],
            "scopes_supported": sorted(SCOPES_SOPORTADOS),
            "bearer_methods_supported": ["header"],
        }
    )


def authorization_server(_request) -> JsonResponse:
    emisor = settings.MCP_ISSUER_URL
    return JsonResponse(
        {
            "issuer": emisor,
            "authorization_endpoint": f"{emisor}/oauth/authorize",
            "token_endpoint": f"{emisor}/oauth/token",
            "registration_endpoint": f"{emisor}/oauth/register",
            "revocation_endpoint": f"{emisor}/oauth/revoke",
            "scopes_supported": sorted(SCOPES_SOPORTADOS),
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none", "client_secret_post"],
            "authorization_response_iss_parameter_supported": True,
        }
    )
```

- [ ] **Paso 4: Montar las rutas**

Reemplazar el contenido de `ewoa/mcp/urls.py`:

```python
from django.urls import path

from ewoa.mcp.oauth import metadata
from ewoa.mcp.views import McpEndpointView

app_name = "mcp"

urlpatterns = [
    path("mcp", McpEndpointView.as_view(), name="endpoint"),
    path(
        ".well-known/oauth-protected-resource",
        metadata.recurso_protegido,
        name="metadata-recurso",
    ),
    path(
        ".well-known/oauth-authorization-server",
        metadata.authorization_server,
        name="metadata-as",
    ),
]
```

- [ ] **Paso 5: Ejecutar el test y verificar que pasa**

Ejecutar: `pytest ewoa/mcp/tests/test_metadata.py -v`
Esperado: PASA, 2 tests

- [ ] **Paso 6: Commit**

```bash
git add ewoa/mcp/oauth/metadata.py ewoa/mcp/urls.py ewoa/mcp/tests/test_metadata.py
git commit -m "feat(mcp): publish RFC 9728 and RFC 8414 discovery metadata"
```

---

### Tarea 13: Registro dinámico de clientes

ChatGPT y Claude se registran solos la primera vez que un usuario añade el conector.

**Archivos:**
- Crear: `ewoa/mcp/oauth/registro.py`
- Modificar: `ewoa/mcp/urls.py`
- Test: `ewoa/mcp/tests/test_registro.py`

- [ ] **Paso 1: Escribir el test que falla**

```python
# ewoa/mcp/tests/test_registro.py
import json

import pytest
from django.test import Client

from ewoa.mcp.models import McpClient

pytestmark = pytest.mark.django_db


def _registrar(cuerpo):
    return Client().post(
        "/oauth/register",
        data=json.dumps(cuerpo),
        content_type="application/json",
    )


def test_registro_crea_el_cliente_y_devuelve_client_id():
    respuesta = _registrar(
        {
            "client_name": "ChatGPT",
            "redirect_uris": ["https://chatgpt.com/connector_platform_oauth_redirect"],
            "application_type": "web",
            "grant_types": ["authorization_code", "refresh_token"],
        }
    )

    assert respuesta.status_code == 201
    cuerpo = respuesta.json()
    assert cuerpo["client_id"]
    assert cuerpo["client_name"] == "ChatGPT"
    assert McpClient.objects.filter(client_id=cuerpo["client_id"]).exists()


def test_registro_acepta_application_type_native_con_redirect_localhost():
    respuesta = _registrar(
        {
            "client_name": "Cliente de escritorio",
            "redirect_uris": ["http://localhost:33418/callback"],
            "application_type": "native",
        }
    )

    assert respuesta.status_code == 201


def test_registro_rechaza_redirect_http_para_cliente_web():
    respuesta = _registrar(
        {
            "client_name": "Inseguro",
            "redirect_uris": ["http://inseguro.example/callback"],
            "application_type": "web",
        }
    )

    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "invalid_redirect_uri"


def test_registro_exige_al_menos_una_redirect_uri():
    respuesta = _registrar({"client_name": "Sin redirect", "redirect_uris": []})

    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "invalid_client_metadata"
```

- [ ] **Paso 2: Ejecutar el test y verificar que falla**

Ejecutar: `pytest ewoa/mcp/tests/test_registro.py -v`
Esperado: FALLA con 404

- [ ] **Paso 3: Escribir la implementación**

```python
# ewoa/mcp/oauth/registro.py
"""Registro dinámico de clientes (RFC 7591).

El protocolo MCP marcó DCR como obsoleto en favor de Client ID Metadata
Documents, pero los clientes comerciales todavía dependen de él, así que se
implementa mientras tanto.

Solo se aceptan redirecciones HTTPS, salvo para clientes nativos, que necesitan
localhost porque abren un servidor efímero en la máquina del usuario.
"""

from __future__ import annotations

import json
import secrets
from urllib.parse import urlparse

from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from ewoa.mcp.models import McpClient

_HOSTS_LOCALES = {"localhost", "127.0.0.1", "::1"}


def _error(codigo: str, descripcion: str, estado: int = 400) -> JsonResponse:
    return JsonResponse(
        {"error": codigo, "error_description": descripcion}, status=estado
    )


def _redireccion_es_valida(uri: str, application_type: str) -> bool:
    partes = urlparse(uri)

    if partes.scheme == "https":
        return True

    if application_type == "native" and partes.hostname in _HOSTS_LOCALES:
        return True

    return False


@csrf_exempt
@require_POST
def registrar_cliente(request: HttpRequest) -> JsonResponse:
    try:
        cuerpo = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return _error("invalid_client_metadata", "El cuerpo no es JSON válido.")

    nombre = (cuerpo.get("client_name") or "").strip()
    redirect_uris = cuerpo.get("redirect_uris") or []
    application_type = cuerpo.get("application_type") or "web"

    if not nombre or not redirect_uris:
        return _error(
            "invalid_client_metadata",
            "Se requieren 'client_name' y al menos una 'redirect_uris'.",
        )

    for uri in redirect_uris:
        if not _redireccion_es_valida(uri, application_type):
            return _error(
                "invalid_redirect_uri",
                f"La redirección '{uri}' no está permitida para un cliente "
                f"'{application_type}'.",
            )

    cliente = McpClient.objects.create(
        client_id=secrets.token_urlsafe(24),
        nombre=nombre[:150],
        redirect_uris=" ".join(redirect_uris),
        application_type=application_type,
    )

    return JsonResponse(
        {
            "client_id": cliente.client_id,
            "client_name": cliente.nombre,
            "redirect_uris": redirect_uris,
            "application_type": cliente.application_type,
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
        },
        status=201,
    )
```

- [ ] **Paso 4: Montar la ruta**

En `ewoa/mcp/urls.py`, añadir el import y la entrada:

```python
from ewoa.mcp.oauth import registro
```

```python
    path("oauth/register", registro.registrar_cliente, name="oauth-register"),
```

- [ ] **Paso 5: Ejecutar el test y verificar que pasa**

Ejecutar: `pytest ewoa/mcp/tests/test_registro.py -v`
Esperado: PASA, 4 tests

- [ ] **Paso 6: Commit**

```bash
git add ewoa/mcp/oauth/registro.py ewoa/mcp/urls.py ewoa/mcp/tests/test_registro.py
git commit -m "feat(mcp): implement RFC 7591 dynamic client registration"
```

---

### Tarea 14: Autorización con PKCE y selección de empresa

**Archivos:**
- Crear: `ewoa/mcp/oauth/autorizacion.py`
- Modificar: `ewoa/mcp/urls.py`
- Test: `ewoa/mcp/tests/test_autorizacion.py`

- [ ] **Paso 1: Escribir el test que falla**

```python
# ewoa/mcp/tests/test_autorizacion.py
from urllib.parse import parse_qs, urlparse

import pytest
from django.test import Client

from ewoa.mcp.models import McpClient
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

DESAFIO = "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"


@pytest.fixture
def cliente_oauth():
    return McpClient.objects.create(
        client_id="cliente-prueba",
        nombre="ChatGPT",
        redirect_uris="https://chatgpt.com/callback",
        application_type="web",
    )


@pytest.fixture(autouse=True)
def _urls(settings):
    settings.MCP_ISSUER_URL = "https://auth.example.com"
    settings.MCP_RESOURCE_URL = "https://mcp.example.com/mcp"


def _parametros(cliente_oauth, **extra):
    base = {
        "response_type": "code",
        "client_id": cliente_oauth.client_id,
        "redirect_uri": "https://chatgpt.com/callback",
        "scope": "erp:productos:read",
        "code_challenge": DESAFIO,
        "code_challenge_method": "S256",
        "state": "xyz",
        "resource": "https://mcp.example.com/mcp",
    }
    base.update(extra)
    return base


def test_usuario_sin_sesion_es_enviado_al_login(cliente_oauth):
    respuesta = Client().get("/oauth/authorize", _parametros(cliente_oauth))

    assert respuesta.status_code == 302
    assert "/login" in respuesta["Location"]


def test_usuario_con_sesion_ve_la_pantalla_de_consentimiento(cliente_oauth):
    usuario = UserFactory()
    client = Client()
    client.force_login(usuario)

    respuesta = client.get("/oauth/authorize", _parametros(cliente_oauth))

    assert respuesta.status_code == 200
    assert b"erp:productos:read" in respuesta.content


def test_rechaza_cuando_falta_pkce(cliente_oauth):
    usuario = UserFactory()
    client = Client()
    client.force_login(usuario)
    parametros = _parametros(cliente_oauth)
    del parametros["code_challenge"]

    respuesta = client.get("/oauth/authorize", parametros)

    assert respuesta.status_code == 400


def test_rechaza_metodo_de_desafio_distinto_de_s256(cliente_oauth):
    usuario = UserFactory()
    client = Client()
    client.force_login(usuario)

    respuesta = client.get(
        "/oauth/authorize",
        _parametros(cliente_oauth, code_challenge_method="plain"),
    )

    assert respuesta.status_code == 400


def test_rechaza_redirect_uri_no_registrada(cliente_oauth):
    usuario = UserFactory()
    client = Client()
    client.force_login(usuario)

    respuesta = client.get(
        "/oauth/authorize",
        _parametros(cliente_oauth, redirect_uri="https://atacante.example/callback"),
    )

    assert respuesta.status_code == 400


def test_aceptar_redirige_con_codigo_state_e_iss(cliente_oauth):
    usuario = UserFactory()
    client = Client()
    client.force_login(usuario)

    respuesta = client.post(
        "/oauth/authorize",
        {**_parametros(cliente_oauth), "decision": "aceptar", "empresa_id": "42"},
    )

    assert respuesta.status_code == 302
    consulta = parse_qs(urlparse(respuesta["Location"]).query)
    assert consulta["state"] == ["xyz"]
    assert consulta["iss"] == ["https://auth.example.com"]
    assert consulta["code"]


def test_rechazar_redirige_con_access_denied(cliente_oauth):
    usuario = UserFactory()
    client = Client()
    client.force_login(usuario)

    respuesta = client.post(
        "/oauth/authorize",
        {**_parametros(cliente_oauth), "decision": "rechazar"},
    )

    consulta = parse_qs(urlparse(respuesta["Location"]).query)
    assert consulta["error"] == ["access_denied"]
```

- [ ] **Paso 2: Ejecutar el test y verificar que falla**

Ejecutar: `pytest ewoa/mcp/tests/test_autorizacion.py -v`
Esperado: FALLA con 404

- [ ] **Paso 3: Escribir la implementación**

```python
# ewoa/mcp/oauth/autorizacion.py
"""Endpoint de autorización.

Exige PKCE con S256 y devuelve el parámetro ``iss`` en la redirección, como pide
RFC 9207. El código de autorización guarda la empresa elegida: el tenant queda
fijado en la concesión y no puede cambiarse después desde el cliente.
"""

from __future__ import annotations

import secrets
from urllib.parse import urlencode

from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import render

from ewoa.mcp.constants import SCOPES_SOPORTADOS
from ewoa.mcp.models import McpClient

PREFIJO_CACHE_CODIGO = "mcp:codigo:"
VIGENCIA_CODIGO_SEGUNDOS = 60


def _error(descripcion: str) -> JsonResponse:
    return JsonResponse(
        {"error": "invalid_request", "error_description": descripcion}, status=400
    )


def _validar_peticion(datos) -> tuple[McpClient, list[str]] | JsonResponse:
    client_id = datos.get("client_id")
    cliente = McpClient.objects.filter(client_id=client_id, activo=True).first()
    if cliente is None:
        return _error("El cliente no está registrado.")

    redirect_uri = datos.get("redirect_uri")
    if redirect_uri not in cliente.redirect_uris.split():
        return _error("La redirección no coincide con las registradas.")

    if datos.get("response_type") != "code":
        return _error("Solo se admite response_type=code.")

    if not datos.get("code_challenge"):
        return _error("PKCE es obligatorio: falta 'code_challenge'.")

    if datos.get("code_challenge_method") != "S256":
        return _error("El único 'code_challenge_method' admitido es S256.")

    solicitados = (datos.get("scope") or "").split()
    desconocidos = [s for s in solicitados if s not in SCOPES_SOPORTADOS]
    if not solicitados or desconocidos:
        return _error(f"Ámbitos no reconocidos: {', '.join(desconocidos) or 'ninguno'}.")

    return cliente, solicitados


def _empresas_del_usuario(usuario) -> list[dict]:
    """Empresas a las que el usuario puede conectar el asistente."""
    if usuario.empresa_id is None:
        return []
    return [{"id": usuario.empresa_id, "nombre": str(usuario.empresa)}]


def autorizar(request: HttpRequest) -> HttpResponse:
    if not request.user.is_authenticated:
        destino = f"/login?next={request.get_full_path()}"
        return HttpResponseRedirect(destino)

    datos = request.POST if request.method == "POST" else request.GET
    validacion = _validar_peticion(datos)
    if isinstance(validacion, JsonResponse):
        return validacion

    cliente, scopes = validacion
    redirect_uri = datos["redirect_uri"]
    state = datos.get("state", "")

    if request.method == "GET":
        return render(
            request,
            "mcp/consentimiento.html",
            {
                "cliente": cliente,
                "scopes": scopes,
                "empresas": _empresas_del_usuario(request.user),
                "parametros": datos.dict(),
            },
        )

    if datos.get("decision") != "aceptar":
        salida = {"error": "access_denied", "state": state, "iss": settings.MCP_ISSUER_URL}
        return HttpResponseRedirect(f"{redirect_uri}?{urlencode(salida)}")

    codigo = secrets.token_urlsafe(32)
    cache.set(
        f"{PREFIJO_CACHE_CODIGO}{codigo}",
        {
            "usuario_id": request.user.id,
            "client_id": cliente.client_id,
            "empresa_id": int(datos.get("empresa_id") or request.user.empresa_id),
            "scopes": scopes,
            "code_challenge": datos["code_challenge"],
            "redirect_uri": redirect_uri,
            "resource": datos.get("resource"),
        },
        timeout=VIGENCIA_CODIGO_SEGUNDOS,
    )

    salida = {"code": codigo, "state": state, "iss": settings.MCP_ISSUER_URL}
    return HttpResponseRedirect(f"{redirect_uri}?{urlencode(salida)}")
```

- [ ] **Paso 4: Crear la plantilla de consentimiento**

```html
<!-- ewoa/mcp/templates/mcp/consentimiento.html -->
<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <title>Autorizar acceso a Oceanic ERP</title>
</head>
<body>
  <h1>{{ cliente.nombre }} solicita acceso a tu cuenta</h1>

  <p>
    Al autorizar, la información que consultes desde ese asistente saldrá de Oceanic ERP
    hacia su proveedor. Autoriza solo asistentes en los que confíes.
  </p>

  <h2>Permisos solicitados</h2>
  <ul>
    {% for scope in scopes %}<li>{{ scope }}</li>{% endfor %}
  </ul>

  <form method="post">
    {% csrf_token %}
    {% for clave, valor in parametros.items %}
      <input type="hidden" name="{{ clave }}" value="{{ valor }}">
    {% endfor %}

    {% if empresas %}
      <label for="empresa_id">Empresa</label>
      <select name="empresa_id" id="empresa_id">
        {% for empresa in empresas %}
          <option value="{{ empresa.id }}">{{ empresa.nombre }}</option>
        {% endfor %}
      </select>
    {% endif %}

    <button type="submit" name="decision" value="aceptar">Autorizar</button>
    <button type="submit" name="decision" value="rechazar">Cancelar</button>
  </form>
</body>
</html>
```

Esta plantilla es funcional y suficiente para la Fase 1. La Fase 4 la sustituye por la
pantalla Vue del front.

- [ ] **Paso 5: Montar la ruta**

En `ewoa/mcp/urls.py`:

```python
from ewoa.mcp.oauth import autorizacion
```

```python
    path("oauth/authorize", autorizacion.autorizar, name="oauth-authorize"),
```

- [ ] **Paso 6: Ejecutar el test y verificar que pasa**

Ejecutar: `pytest ewoa/mcp/tests/test_autorizacion.py -v`
Esperado: PASA, 7 tests

- [ ] **Paso 7: Commit**

```bash
git add ewoa/mcp/oauth/autorizacion.py ewoa/mcp/templates ewoa/mcp/urls.py ewoa/mcp/tests/test_autorizacion.py
git commit -m "feat(mcp): add PKCE authorization endpoint with company selection"
```

---

### Tarea 15: Canje de código por token

**Archivos:**
- Crear: `ewoa/mcp/oauth/token.py`
- Modificar: `ewoa/mcp/urls.py`
- Test: `ewoa/mcp/tests/test_token.py`

- [ ] **Paso 1: Escribir el test que falla**

```python
# ewoa/mcp/tests/test_token.py
import base64
import hashlib

import pytest
from django.core.cache import cache
from django.test import Client

from ewoa.mcp.models import McpClient, McpConexion
from ewoa.mcp.oauth.autorizacion import PREFIJO_CACHE_CODIGO
from ewoa.mcp.oauth.jwt import verificar_access_token
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db

VERIFICADOR = "verificador-de-prueba-con-longitud-suficiente-1234567890"


def _desafio(verificador: str) -> str:
    resumen = hashlib.sha256(verificador.encode("ascii")).digest()
    return base64.urlsafe_b64encode(resumen).decode("ascii").rstrip("=")


@pytest.fixture(autouse=True)
def _config(settings):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    privada = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    settings.MCP_JWT_PRIVATE_KEY = privada.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()
    settings.MCP_JWT_PUBLIC_KEY = (
        privada.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode()
    )
    settings.MCP_ISSUER_URL = "https://auth.example.com"
    settings.MCP_RESOURCE_URL = "https://mcp.example.com/mcp"


@pytest.fixture
def concesion():
    usuario = UserFactory()
    cliente = McpClient.objects.create(
        client_id="cliente-prueba",
        nombre="ChatGPT",
        redirect_uris="https://chatgpt.com/callback",
        application_type="web",
    )
    codigo = "codigo-de-prueba"
    cache.set(
        f"{PREFIJO_CACHE_CODIGO}{codigo}",
        {
            "usuario_id": usuario.id,
            "client_id": cliente.client_id,
            "empresa_id": 42,
            "scopes": ["erp:productos:read"],
            "code_challenge": _desafio(VERIFICADOR),
            "redirect_uri": "https://chatgpt.com/callback",
            "resource": "https://mcp.example.com/mcp",
        },
        timeout=60,
    )
    return usuario, cliente, codigo


def test_canje_valido_devuelve_access_token_con_la_empresa(concesion):
    usuario, cliente, codigo = concesion

    respuesta = Client().post(
        "/oauth/token",
        {
            "grant_type": "authorization_code",
            "code": codigo,
            "client_id": cliente.client_id,
            "redirect_uri": "https://chatgpt.com/callback",
            "code_verifier": VERIFICADOR,
            "resource": "https://mcp.example.com/mcp",
        },
    )

    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["token_type"] == "Bearer"
    assert cuerpo["expires_in"] == 900

    claims = verificar_access_token(cuerpo["access_token"])
    assert claims["empresa_id"] == 42
    assert claims["sub"] == str(usuario.id)


def test_canje_valido_registra_la_conexion(concesion):
    usuario, cliente, codigo = concesion

    Client().post(
        "/oauth/token",
        {
            "grant_type": "authorization_code",
            "code": codigo,
            "client_id": cliente.client_id,
            "redirect_uri": "https://chatgpt.com/callback",
            "code_verifier": VERIFICADOR,
        },
    )

    conexion = McpConexion.objects.get(usuario=usuario, cliente=cliente)
    assert conexion.empresa_id == 42
    assert conexion.esta_activa


def test_verificador_incorrecto_es_rechazado(concesion):
    _, cliente, codigo = concesion

    respuesta = Client().post(
        "/oauth/token",
        {
            "grant_type": "authorization_code",
            "code": codigo,
            "client_id": cliente.client_id,
            "redirect_uri": "https://chatgpt.com/callback",
            "code_verifier": "verificador-equivocado-pero-largo-1234567890",
        },
    )

    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "invalid_grant"


def test_el_codigo_solo_se_puede_canjear_una_vez(concesion):
    _, cliente, codigo = concesion
    datos = {
        "grant_type": "authorization_code",
        "code": codigo,
        "client_id": cliente.client_id,
        "redirect_uri": "https://chatgpt.com/callback",
        "code_verifier": VERIFICADOR,
    }
    client = Client()

    assert client.post("/oauth/token", datos).status_code == 200
    assert client.post("/oauth/token", datos).status_code == 400


def test_resource_ajeno_es_rechazado(concesion):
    _, cliente, codigo = concesion

    respuesta = Client().post(
        "/oauth/token",
        {
            "grant_type": "authorization_code",
            "code": codigo,
            "client_id": cliente.client_id,
            "redirect_uri": "https://chatgpt.com/callback",
            "code_verifier": VERIFICADOR,
            "resource": "https://otro.example/mcp",
        },
    )

    assert respuesta.status_code == 400
    assert respuesta.json()["error"] == "invalid_target"
```

- [ ] **Paso 2: Ejecutar el test y verificar que falla**

Ejecutar: `pytest ewoa/mcp/tests/test_token.py -v`
Esperado: FALLA con 404

- [ ] **Paso 3: Escribir la implementación**

```python
# ewoa/mcp/oauth/token.py
"""Canje del código de autorización por un access token.

Valida el verificador PKCE y el indicador de recurso (RFC 8707). El código se
borra de la caché en el primer canje: reutilizarlo es señal de robo.
"""

from __future__ import annotations

import base64
import hashlib

from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest, JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from ewoa.mcp.models import McpClient, McpConexion
from ewoa.mcp.oauth.autorizacion import PREFIJO_CACHE_CODIGO
from ewoa.mcp.oauth.jwt import VIGENCIA_POR_DEFECTO, emitir_access_token


def _error(codigo: str, descripcion: str) -> JsonResponse:
    return JsonResponse(
        {"error": codigo, "error_description": descripcion}, status=400
    )


def _desafio_de(verificador: str) -> str:
    resumen = hashlib.sha256(verificador.encode("ascii")).digest()
    return base64.urlsafe_b64encode(resumen).decode("ascii").rstrip("=")


@csrf_exempt
@require_POST
def emitir_token(request: HttpRequest) -> JsonResponse:
    if request.POST.get("grant_type") != "authorization_code":
        return _error(
            "unsupported_grant_type",
            "Solo se admite grant_type=authorization_code.",
        )

    codigo = request.POST.get("code", "")
    clave = f"{PREFIJO_CACHE_CODIGO}{codigo}"
    concesion = cache.get(clave)

    if concesion is None:
        return _error("invalid_grant", "El código no existe o ya venció.")

    cache.delete(clave)

    if concesion["client_id"] != request.POST.get("client_id"):
        return _error("invalid_grant", "El código pertenece a otro cliente.")

    if concesion["redirect_uri"] != request.POST.get("redirect_uri"):
        return _error("invalid_grant", "La redirección no coincide con la autorizada.")

    verificador = request.POST.get("code_verifier", "")
    if _desafio_de(verificador) != concesion["code_challenge"]:
        return _error("invalid_grant", "El verificador PKCE no es correcto.")

    recurso = request.POST.get("resource")
    if recurso and recurso != settings.MCP_RESOURCE_URL:
        return _error("invalid_target", "El recurso solicitado no es este servidor.")

    cliente = McpClient.objects.get(client_id=concesion["client_id"])
    scopes = frozenset(concesion["scopes"])

    McpConexion.objects.update_or_create(
        usuario_id=concesion["usuario_id"],
        cliente=cliente,
        empresa_id=concesion["empresa_id"],
        defaults={
            "scopes": " ".join(sorted(scopes)),
            "ultimo_uso": timezone.now(),
            "revocada_en": None,
        },
    )

    access_token = emitir_access_token(
        usuario_id=concesion["usuario_id"],
        empresa_id=concesion["empresa_id"],
        client_id=cliente.client_id,
        scopes=scopes,
    )

    return JsonResponse(
        {
            "access_token": access_token,
            "token_type": "Bearer",
            "expires_in": int(VIGENCIA_POR_DEFECTO.total_seconds()),
            "scope": " ".join(sorted(scopes)),
        }
    )
```

- [ ] **Paso 4: Montar la ruta**

En `ewoa/mcp/urls.py`:

```python
from ewoa.mcp.oauth import token as oauth_token
```

```python
    path("oauth/token", oauth_token.emitir_token, name="oauth-token"),
```

- [ ] **Paso 5: Ejecutar el test y verificar que pasa**

Ejecutar: `pytest ewoa/mcp/tests/test_token.py -v`
Esperado: PASA, 5 tests

- [ ] **Paso 6: Commit**

```bash
git add ewoa/mcp/oauth/token.py ewoa/mcp/urls.py ewoa/mcp/tests/test_token.py
git commit -m "feat(mcp): exchange authorization code for scoped access token"
```

---

### Tarea 16: Refresh token rotativo

**Revocar debe invalidar los tokens vivos, no solo suspenderlos.** Al implementar los
modelos salió a la luz que la revocación es un borrado lógico (`revocada_en`) y que
reconectar usa `update_or_create`, que hace UPDATE sobre la misma fila y devuelve
`revocada_en` a nulo. Como los refresh tokens cuelgan de esa fila con `CASCADE`, y CASCADE
solo actúa ante un DELETE que nunca ocurre, **los tokens emitidos antes de revocar
sobreviven y vuelven a ser utilizables al reconectar**, posiblemente con unos ámbitos
distintos de aquellos con los que se emitieron, porque el UPDATE sobrescribe `scopes`.

Al revocar hay que marcar como consumidos todos los refresh tokens vivos de la conexión, y
la prueba que lo fija debe ser explícita: revocar, reconectar, y comprobar que un token
anterior a la revocación ya no sirve.

Sin esto el usuario tendría que reautorizar el asistente cada quince minutos. La rotación
con detección de reuso es lo que convierte un token de treinta días en algo aceptable: si
alguien roba un refresh y lo usa, el legítimo deja de funcionar y el robo queda registrado.

**Archivos:**
- Crear: `ewoa/mcp/oauth/refresh.py`
- Modificar: `ewoa/mcp/oauth/token.py`
- Test: `ewoa/mcp/tests/test_refresh.py`

- [ ] **Paso 1: Escribir el test que falla**

```python
# ewoa/mcp/tests/test_refresh.py
import datetime as dt

import pytest
from django.utils import timezone

from ewoa.mcp.models import McpClient, McpConexion, McpRefreshToken
from ewoa.mcp.oauth.refresh import (
    RefreshInvalido,
    canjear_refresh_token,
    emitir_refresh_token,
)
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def conexion():
    usuario = UserFactory()
    cliente = McpClient.objects.create(
        client_id="cliente-refresh",
        nombre="ChatGPT",
        redirect_uris="https://chatgpt.com/callback",
        application_type="web",
    )
    return McpConexion.objects.create(
        usuario=usuario,
        cliente=cliente,
        empresa_id=42,
        scopes="erp:productos:read",
    )


def test_emitir_devuelve_el_token_en_claro_y_guarda_solo_el_hash(conexion):
    en_claro = emitir_refresh_token(conexion)

    guardado = McpRefreshToken.objects.get()
    assert guardado.token_hash != en_claro
    assert len(guardado.token_hash) == 64


def test_canjear_devuelve_la_conexion_y_rota_el_token(conexion):
    original = emitir_refresh_token(conexion)

    conexion_devuelta, nuevo = canjear_refresh_token(original)

    assert conexion_devuelta.id == conexion.id
    assert nuevo != original
    assert McpRefreshToken.objects.count() == 2


def test_el_token_original_queda_marcado_como_consumido(conexion):
    original = emitir_refresh_token(conexion)

    canjear_refresh_token(original)

    consumido = McpRefreshToken.objects.order_by("creado_en").first()
    assert consumido.fue_consumido is True
    assert consumido.reemplazado_por is not None


def test_reusar_un_token_ya_canjeado_revoca_la_conexion(conexion):
    original = emitir_refresh_token(conexion)
    canjear_refresh_token(original)

    with pytest.raises(RefreshInvalido):
        canjear_refresh_token(original)

    conexion.refresh_from_db()
    assert conexion.esta_activa is False


def test_token_vencido_es_rechazado(conexion):
    en_claro = emitir_refresh_token(conexion)
    McpRefreshToken.objects.update(expira_en=timezone.now() - dt.timedelta(seconds=1))

    with pytest.raises(RefreshInvalido):
        canjear_refresh_token(en_claro)


def test_token_de_conexion_revocada_es_rechazado(conexion):
    en_claro = emitir_refresh_token(conexion)
    conexion.revocada_en = timezone.now()
    conexion.save(update_fields=["revocada_en"])

    with pytest.raises(RefreshInvalido):
        canjear_refresh_token(en_claro)


def test_token_inexistente_es_rechazado():
    with pytest.raises(RefreshInvalido):
        canjear_refresh_token("token-que-nunca-existio")
```

- [ ] **Paso 2: Ejecutar el test y verificar que falla**

Ejecutar: `pytest ewoa/mcp/tests/test_refresh.py -v`
Esperado: FALLA con `ModuleNotFoundError: No module named 'ewoa.mcp.oauth.refresh'`

- [ ] **Paso 3: Escribir la implementación**

```python
# ewoa/mcp/oauth/refresh.py
"""Refresh tokens rotativos con detección de reuso.

Se guarda el hash SHA-256, nunca el valor en claro. Cada canje invalida el token
presentado y emite uno nuevo. Si llega un token ya consumido, se asume que fue
robado: se revoca la conexión completa, porque no hay forma de distinguir al
legítimo del atacante.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import secrets

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from ewoa.mcp.models import McpConexion, McpRefreshToken


class RefreshInvalido(Exception):
    pass


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _vigencia() -> dt.timedelta:
    return dt.timedelta(days=getattr(settings, "MCP_REFRESH_TOKEN_DIAS", 30))


def emitir_refresh_token(conexion: McpConexion) -> str:
    en_claro = secrets.token_urlsafe(48)

    McpRefreshToken.objects.create(
        conexion=conexion,
        token_hash=_hash(en_claro),
        expira_en=timezone.now() + _vigencia(),
    )

    return en_claro


@transaction.atomic
def canjear_refresh_token(en_claro: str) -> tuple[McpConexion, str]:
    registro = (
        McpRefreshToken.objects.select_for_update()
        .select_related("conexion")
        .filter(token_hash=_hash(en_claro))
        .first()
    )

    if registro is None:
        raise RefreshInvalido("El refresh token no existe.")

    conexion = registro.conexion

    if registro.fue_consumido:
        conexion.revocada_en = timezone.now()
        conexion.save(update_fields=["revocada_en"])
        raise RefreshInvalido(
            "El refresh token ya fue usado. La conexión se revocó por seguridad."
        )

    if not conexion.esta_activa:
        raise RefreshInvalido("La conexión fue revocada.")

    if registro.expira_en <= timezone.now():
        raise RefreshInvalido("El refresh token venció.")

    nuevo_en_claro = secrets.token_urlsafe(48)
    nuevo = McpRefreshToken.objects.create(
        conexion=conexion,
        token_hash=_hash(nuevo_en_claro),
        expira_en=timezone.now() + _vigencia(),
    )

    registro.consumido_en = timezone.now()
    registro.reemplazado_por = nuevo
    registro.save(update_fields=["consumido_en", "reemplazado_por"])

    conexion.ultimo_uso = timezone.now()
    conexion.save(update_fields=["ultimo_uso"])

    return conexion, nuevo_en_claro
```

- [ ] **Paso 4: Ejecutar el test y verificar que pasa**

Ejecutar: `pytest ewoa/mcp/tests/test_refresh.py -v`
Esperado: PASA, 7 tests

- [ ] **Paso 5: Escribir el test del canje por HTTP**

```python
# añadir al final de ewoa/mcp/tests/test_token.py
def test_el_canje_inicial_tambien_devuelve_refresh_token(concesion):
    _, cliente, codigo = concesion

    respuesta = Client().post(
        "/oauth/token",
        {
            "grant_type": "authorization_code",
            "code": codigo,
            "client_id": cliente.client_id,
            "redirect_uri": "https://chatgpt.com/callback",
            "code_verifier": VERIFICADOR,
        },
    )

    assert respuesta.json()["refresh_token"]


def test_grant_refresh_token_devuelve_un_access_token_nuevo(concesion):
    _, cliente, codigo = concesion
    client = Client()
    primera = client.post(
        "/oauth/token",
        {
            "grant_type": "authorization_code",
            "code": codigo,
            "client_id": cliente.client_id,
            "redirect_uri": "https://chatgpt.com/callback",
            "code_verifier": VERIFICADOR,
        },
    ).json()

    segunda = client.post(
        "/oauth/token",
        {
            "grant_type": "refresh_token",
            "refresh_token": primera["refresh_token"],
            "client_id": cliente.client_id,
        },
    )

    assert segunda.status_code == 200
    cuerpo = segunda.json()
    assert cuerpo["access_token"] != primera["access_token"]
    assert cuerpo["refresh_token"] != primera["refresh_token"]


def test_reusar_el_refresh_token_devuelve_invalid_grant(concesion):
    _, cliente, codigo = concesion
    client = Client()
    primera = client.post(
        "/oauth/token",
        {
            "grant_type": "authorization_code",
            "code": codigo,
            "client_id": cliente.client_id,
            "redirect_uri": "https://chatgpt.com/callback",
            "code_verifier": VERIFICADOR,
        },
    ).json()
    datos = {
        "grant_type": "refresh_token",
        "refresh_token": primera["refresh_token"],
        "client_id": cliente.client_id,
    }

    assert client.post("/oauth/token", datos).status_code == 200
    assert client.post("/oauth/token", datos).status_code == 400
```

- [ ] **Paso 6: Ejecutar y verificar que falla**

Ejecutar: `pytest ewoa/mcp/tests/test_token.py -v`
Esperado: FALLAN los tres tests nuevos; `refresh_token` no está en la respuesta

- [ ] **Paso 7: Conectar el refresh al endpoint de token**

En `ewoa/mcp/oauth/token.py`, añadir los imports:

```python
from ewoa.mcp.oauth.refresh import (
    RefreshInvalido,
    canjear_refresh_token,
    emitir_refresh_token,
)
```

Sustituir la comprobación inicial de `grant_type` por un desvío según el tipo:

```python
@csrf_exempt
@require_POST
def emitir_token(request: HttpRequest) -> JsonResponse:
    grant_type = request.POST.get("grant_type")

    if grant_type == "refresh_token":
        return _canjear_refresh(request)

    if grant_type != "authorization_code":
        return _error(
            "unsupported_grant_type",
            "Se admiten grant_type=authorization_code y grant_type=refresh_token.",
        )
```

Añadir la función del canje por refresh y la construcción compartida de la respuesta:

```python
def _canjear_refresh(request: HttpRequest) -> JsonResponse:
    try:
        conexion, nuevo_refresh = canjear_refresh_token(
            request.POST.get("refresh_token", "")
        )
    except RefreshInvalido as exc:
        return _error("invalid_grant", str(exc))

    if conexion.cliente.client_id != request.POST.get("client_id"):
        return _error("invalid_grant", "El refresh token pertenece a otro cliente.")

    return _respuesta_de_token(
        usuario_id=conexion.usuario_id,
        empresa_id=conexion.empresa_id,
        client_id=conexion.cliente.client_id,
        scopes=conexion.scopes_como_conjunto(),
        refresh_token=nuevo_refresh,
    )


def _respuesta_de_token(
    usuario_id: int,
    empresa_id: int,
    client_id: str,
    scopes: frozenset[str],
    refresh_token: str,
) -> JsonResponse:
    access_token = emitir_access_token(
        usuario_id=usuario_id,
        empresa_id=empresa_id,
        client_id=client_id,
        scopes=scopes,
    )

    return JsonResponse(
        {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "Bearer",
            "expires_in": int(VIGENCIA_POR_DEFECTO.total_seconds()),
            "scope": " ".join(sorted(scopes)),
        }
    )
```

Reemplazar el bloque final de `emitir_token`, el que hoy construye la respuesta a mano,
por la emisión del refresh y la llamada compartida:

```python
    conexion, _ = McpConexion.objects.update_or_create(
        usuario_id=concesion["usuario_id"],
        cliente=cliente,
        empresa_id=concesion["empresa_id"],
        defaults={
            "scopes": " ".join(sorted(scopes)),
            "ultimo_uso": timezone.now(),
            "revocada_en": None,
        },
    )

    return _respuesta_de_token(
        usuario_id=concesion["usuario_id"],
        empresa_id=concesion["empresa_id"],
        client_id=cliente.client_id,
        scopes=scopes,
        refresh_token=emitir_refresh_token(conexion),
    )
```

- [ ] **Paso 8: Ejecutar los tests y verificar que pasan**

Ejecutar: `pytest ewoa/mcp/tests/test_token.py ewoa/mcp/tests/test_refresh.py -v`
Esperado: PASA, 15 tests

- [ ] **Paso 9: Commit**

```bash
git add ewoa/mcp/oauth/refresh.py ewoa/mcp/oauth/token.py ewoa/mcp/tests/test_refresh.py ewoa/mcp/tests/test_token.py
git commit -m "feat(mcp): add rotating refresh tokens with reuse detection"
```

---

### Tarea 17: Contexto de ejecución con tenant y permisos

Esta es la pieza que conecta el token con el ERP: convierte los claims en un usuario
real, activa la base de datos de su empresa y expone los permisos.

**Archivos:**
- Crear: `ewoa/mcp/context/__init__.py`, `ewoa/mcp/context/ejecucion.py`
- Crear: `ewoa/mcp/security/__init__.py`, `ewoa/mcp/security/scopes.py`
- Test: `ewoa/mcp/tests/test_contexto.py`

- [ ] **Paso 1: Escribir el test que falla**

```python
# ewoa/mcp/tests/test_contexto.py
import pytest

from ewoa.mcp.context.ejecucion import McpExecutionContext
from ewoa.mcp.protocol.errores import ErrorPermisoFaltante, ErrorScopeFaltante
from ewoa.users.tests.factories import AdminFactory, UserFactory

pytestmark = pytest.mark.django_db


def test_el_contexto_expone_los_scopes_del_token():
    usuario = UserFactory()
    contexto = McpExecutionContext(
        usuario=usuario,
        empresa_id=42,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        jti="j-1",
    )

    assert contexto.scopes == frozenset({"erp:productos:read"})


def test_exigir_scope_pasa_cuando_esta_concedido():
    usuario = UserFactory()
    contexto = McpExecutionContext(
        usuario=usuario,
        empresa_id=42,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        jti="j-1",
    )

    contexto.exigir_scope("erp:productos:read")


def test_exigir_scope_falla_cuando_no_esta_concedido():
    usuario = UserFactory()
    contexto = McpExecutionContext(
        usuario=usuario,
        empresa_id=42,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        jti="j-1",
    )

    with pytest.raises(ErrorScopeFaltante):
        contexto.exigir_scope("erp:cartera:read")


def test_exigir_permiso_falla_para_usuario_sin_el_permiso():
    usuario = UserFactory()
    contexto = McpExecutionContext(
        usuario=usuario,
        empresa_id=42,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        jti="j-1",
    )

    with pytest.raises(ErrorPermisoFaltante):
        contexto.exigir_permiso("inventory.view_producto")


def test_exigir_permiso_pasa_para_un_administrador():
    contexto = McpExecutionContext(
        usuario=AdminFactory(),
        empresa_id=42,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        jti="j-1",
    )

    contexto.exigir_permiso("inventory.view_producto")


def test_tiene_permiso_no_lanza_y_devuelve_booleano():
    usuario = UserFactory()
    contexto = McpExecutionContext(
        usuario=usuario,
        empresa_id=42,
        client_id="abc",
        scopes=frozenset(),
        jti="j-1",
    )

    assert contexto.tiene_permiso("inventory.view_producto_precios") is False
```

- [ ] **Paso 2: Ejecutar el test y verificar que falla**

Ejecutar: `pytest ewoa/mcp/tests/test_contexto.py -v`
Esperado: FALLA con `ModuleNotFoundError: No module named 'ewoa.mcp.context'`

- [ ] **Paso 3: Escribir la implementación**

```python
# ewoa/mcp/context/__init__.py
```

```python
# ewoa/mcp/security/__init__.py
```

```python
# ewoa/mcp/context/ejecucion.py
"""Contexto de una llamada MCP.

Reúne el usuario del ERP, la empresa fijada en el token y los ámbitos concedidos.
El acceso efectivo a cualquier dato es la intersección del ámbito OAuth con el
permiso Django del usuario: el ámbito no otorga nada que el usuario no tuviera ya.
"""

from __future__ import annotations

from dataclasses import dataclass

from ewoa.mcp.protocol.errores import ErrorPermisoFaltante, ErrorScopeFaltante


@dataclass(frozen=True)
class McpExecutionContext:
    usuario: object
    empresa_id: int
    client_id: str
    scopes: frozenset[str]
    jti: str

    @property
    def empresa_nombre(self) -> str:
        empresa = getattr(self.usuario, "empresa", None)
        return str(empresa) if empresa is not None else f"Empresa {self.empresa_id}"

    def exigir_scope(self, scope: str) -> None:
        if scope not in self.scopes:
            raise ErrorScopeFaltante(scope)

    def tiene_permiso(self, permiso: str) -> bool:
        return bool(self.usuario.has_perm(permiso))

    def exigir_permiso(self, permiso: str) -> None:
        if not self.tiene_permiso(permiso):
            raise ErrorPermisoFaltante(permiso)
```

```python
# ewoa/mcp/security/scopes.py
"""Traducción de claims del token a un contexto de ejecución.

Además de construir el contexto, activa la base de datos de la empresa. Sin esta
activación las consultas irían a la base ``default``, que no tiene datos
operativos.
"""

from __future__ import annotations

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.routers import ensure_company_database
from ewoa.mcp.context.ejecucion import McpExecutionContext
from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.users.models import User


def construir_contexto(claims: dict) -> McpExecutionContext:
    usuario = User.objects.filter(id=int(claims["sub"]), is_active=True).first()
    if usuario is None:
        raise ErrorMcp(
            CodigoError.PERMISO_DENEGADO,
            "El usuario de la conexión ya no está activo.",
        )

    empresa_id = int(claims["empresa_id"])
    if usuario.empresa_id != empresa_id:
        raise ErrorMcp(
            CodigoError.PERMISO_DENEGADO,
            "La conexión apunta a una empresa que ya no corresponde al usuario.",
        )

    empresa = SuscriptorEmpresa.objects.filter(id=empresa_id).first()
    if empresa is None:
        raise ErrorMcp(
            CodigoError.PERMISO_DENEGADO,
            "La empresa de la conexión no existe.",
        )

    ensure_company_database(empresa)

    return McpExecutionContext(
        usuario=usuario,
        empresa_id=empresa_id,
        client_id=claims.get("client_id", ""),
        scopes=frozenset((claims.get("scope") or "").split()),
        jti=claims["jti"],
    )
```

Confirmar la ruta de importación de `SuscriptorEmpresa` contra
`ewoa/core/models/suscriptor.py` y la firma de `ensure_company_database` en
`ewoa/core/routers.py:126` antes de dar la tarea por terminada.

- [ ] **Paso 4: Ejecutar el test y verificar que pasa**

Ejecutar: `pytest ewoa/mcp/tests/test_contexto.py -v`
Esperado: PASA, 6 tests

- [ ] **Paso 5: Commit**

```bash
git add ewoa/mcp/context ewoa/mcp/security ewoa/mcp/tests/test_contexto.py
git commit -m "feat(mcp): build execution context binding tenant, user and scopes"
```

---

### Tarea 18: Exigir el token en el endpoint

**El rechazo debe ser `401`, no `403`.** Hoy la vista devuelve `403` cuando falta el token,
y eso deja al cliente sin salida: lo que dispara el descubrimiento de OAuth en un cliente
MCP es un `401` con la cabecera `WWW-Authenticate` apuntando a la metadata del recurso
protegido. Con un `403` el cliente concluye que no tiene permiso y se rinde, en lugar de ir
a buscar el Authorization Server. Esto afecta también a `initialize` y `server/discover`:
no hace falta hacerlos públicos, basta con que su rechazo sea el correcto.

**Archivos:**
- Modificar: `ewoa/mcp/views.py`
- Crear: `ewoa/mcp/oauth/revocacion.py`
- Test: `ewoa/mcp/tests/test_endpoint_autenticado.py`

- [ ] **Paso 1: Escribir el test que falla**

```python
# ewoa/mcp/tests/test_endpoint_autenticado.py
import json

import pytest
from django.test import Client

from ewoa.mcp.oauth.jwt import emitir_access_token
from ewoa.mcp.oauth.revocacion import revocar_jti, verificar_access_token
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _config(settings):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    privada = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    settings.MCP_JWT_PRIVATE_KEY = privada.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()
    settings.MCP_JWT_PUBLIC_KEY = (
        privada.public_key()
        .public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        .decode()
    )
    settings.MCP_ISSUER_URL = "https://auth.example.com"
    settings.MCP_RESOURCE_URL = "https://mcp.example.com/mcp"
    settings.MCP_PERMITIR_ANONIMO = False


def _llamar(token=None):
    cabeceras = {
        "HTTP_MCP_PROTOCOL_VERSION": "2026-07-28",
        "HTTP_MCP_METHOD": "tools/list",
        "CONTENT_TYPE": "application/json",
    }
    if token:
        cabeceras["HTTP_AUTHORIZATION"] = f"Bearer {token}"

    return Client().post(
        "/mcp",
        data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}),
        **cabeceras,
    )


def test_sin_token_responde_401_apuntando_a_la_metadata():
    respuesta = _llamar()

    assert respuesta.status_code == 401
    assert "oauth-protected-resource" in respuesta["WWW-Authenticate"]


def test_token_invalido_responde_401():
    assert _llamar("token-falso").status_code == 401


def test_token_revocado_responde_401():
    usuario = UserFactory()
    token = emitir_access_token(
        usuario_id=usuario.id,
        empresa_id=usuario.empresa_id,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
    )
    revocar_jti(verificar_access_token(token)["jti"])

    assert _llamar(token).status_code == 401
```

- [ ] **Paso 2: Ejecutar el test y verificar que falla**

Ejecutar: `pytest ewoa/mcp/tests/test_endpoint_autenticado.py -v`
Esperado: FALLA con `ModuleNotFoundError: No module named 'ewoa.mcp.oauth.revocacion'`

- [ ] **Paso 3: Escribir la revocación**

```python
# ewoa/mcp/oauth/revocacion.py
"""Lista de tokens revocados.

El access token se verifica sin tocar la base de datos, así que la revocación
inmediata necesita una lista aparte. Se guarda en la caché de Redis con la misma
vigencia máxima del token: pasado ese punto el token expira solo.
"""

from __future__ import annotations

from typing import Any

from django.core.cache import cache

from ewoa.mcp.oauth.jwt import VIGENCIA_POR_DEFECTO, TokenInvalido
from ewoa.mcp.oauth.jwt import verificar_access_token as _verificar_firma

PREFIJO_REVOCADO = "mcp:revocado:"


def revocar_jti(jti: str) -> None:
    cache.set(
        f"{PREFIJO_REVOCADO}{jti}",
        True,
        timeout=int(VIGENCIA_POR_DEFECTO.total_seconds()),
    )


def esta_revocado(jti: str) -> bool:
    return bool(cache.get(f"{PREFIJO_REVOCADO}{jti}"))


def verificar_access_token(token: str) -> dict[str, Any]:
    """Verifica la firma y además que el token no esté revocado."""
    claims = _verificar_firma(token)

    if esta_revocado(claims["jti"]):
        raise TokenInvalido("El token fue revocado.")

    return claims
```

- [ ] **Paso 4: Exigir el token en la vista**

En `ewoa/mcp/views.py`, añadir los imports:

```python
from ewoa.mcp.oauth.jwt import TokenInvalido
from ewoa.mcp.oauth.revocacion import verificar_access_token
from ewoa.mcp.security.scopes import construir_contexto
```

Reemplazar el método `_construir_contexto` por:

```python
    def _construir_contexto(self, request: HttpRequest) -> Any:
        cabecera = request.META.get("HTTP_AUTHORIZATION", "")

        if not cabecera.startswith("Bearer "):
            if getattr(settings, "MCP_PERMITIR_ANONIMO", False):
                return _ContextoAnonimo()
            raise _SinAutenticar()

        try:
            claims = verificar_access_token(cabecera[len("Bearer ") :])
        except TokenInvalido as exc:
            raise _SinAutenticar() from exc

        return construir_contexto(claims)
```

Añadir la excepción y su manejo. Antes de la clase de la vista:

```python
class _SinAutenticar(Exception):
    pass
```

Y dentro de `post`, envolver la construcción del contexto capturando la excepción antes
del bloque `except ErrorMcp`:

```python
        except _SinAutenticar:
            respuesta = JsonResponse(
                respuesta_error(
                    peticion_id,
                    ErrorMcp(
                        CodigoError.PERMISO_DENEGADO,
                        "Se requiere un access token válido.",
                    ),
                ),
                status=401,
            )
            recurso = settings.MCP_RESOURCE_URL
            respuesta["WWW-Authenticate"] = (
                'Bearer realm="oceanic-erp", '
                f'resource_metadata="{recurso.rsplit("/mcp", 1)[0]}'
                '/.well-known/oauth-protected-resource"'
            )
            return respuesta
```

- [ ] **Paso 5: Ejecutar los tests y verificar que pasan**

Ejecutar: `pytest ewoa/mcp/tests/test_endpoint_autenticado.py ewoa/mcp/tests/test_endpoint.py -v`
Esperado: PASA, 8 tests

- [ ] **Paso 6: Commit**

```bash
git add ewoa/mcp/views.py ewoa/mcp/oauth/revocacion.py ewoa/mcp/tests/test_endpoint_autenticado.py
git commit -m "feat(mcp): require bearer token and honor revocation list"
```

---

### Tarea 19: Límite de uso

**Archivos:**
- Crear: `ewoa/mcp/security/throttling.py`
- Modificar: `ewoa/mcp/views.py`
- Test: `ewoa/mcp/tests/test_throttling.py`

- [ ] **Paso 1: Escribir el test que falla**

```python
# ewoa/mcp/tests/test_throttling.py
import pytest

from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp
from ewoa.mcp.security.throttling import consumir_cupo

pytestmark = pytest.mark.django_db


def test_permite_hasta_el_limite():
    for _ in range(5):
        consumir_cupo("prueba-a", limite=5, ventana_segundos=60)


def test_bloquea_al_superar_el_limite():
    for _ in range(5):
        consumir_cupo("prueba-b", limite=5, ventana_segundos=60)

    with pytest.raises(ErrorMcp) as exc:
        consumir_cupo("prueba-b", limite=5, ventana_segundos=60)

    assert exc.value.codigo == CodigoError.LIMITE_EXCEDIDO


def test_las_claves_son_independientes():
    for _ in range(5):
        consumir_cupo("prueba-c", limite=5, ventana_segundos=60)

    consumir_cupo("prueba-d", limite=5, ventana_segundos=60)
```

- [ ] **Paso 2: Ejecutar el test y verificar que falla**

Ejecutar: `pytest ewoa/mcp/tests/test_throttling.py -v`
Esperado: FALLA con `ModuleNotFoundError: No module named 'ewoa.mcp.security.throttling'`

- [ ] **Paso 3: Escribir la implementación**

```python
# ewoa/mcp/security/throttling.py
"""Contador de ventana fija sobre la caché de Redis.

Una ventana fija basta para lo que se busca: frenar bucles de reintento de un
asistente. No pretende ser un limitador exacto bajo concurrencia extrema.
"""

from __future__ import annotations

from django.core.cache import cache

from ewoa.mcp.protocol.errores import CodigoError, ErrorMcp

PREFIJO = "mcp:cupo:"

LIMITE_POR_TOKEN = 60
LIMITE_POR_EMPRESA = 600
VENTANA_SEGUNDOS = 60


def consumir_cupo(clave: str, limite: int, ventana_segundos: int) -> None:
    clave_completa = f"{PREFIJO}{clave}"
    cache.add(clave_completa, 0, timeout=ventana_segundos)

    try:
        usado = cache.incr(clave_completa)
    except ValueError:
        cache.set(clave_completa, 1, timeout=ventana_segundos)
        usado = 1

    if usado > limite:
        raise ErrorMcp(
            CodigoError.LIMITE_EXCEDIDO,
            f"Se superó el límite de {limite} solicitudes por "
            f"{ventana_segundos} segundos. Espera antes de reintentar.",
            datos={"reintentar_en_segundos": ventana_segundos},
        )
```

- [ ] **Paso 4: Aplicar el límite en la vista**

En `ewoa/mcp/views.py`, tras construir el contexto y antes de despachar:

```python
            if not isinstance(contexto, _ContextoAnonimo):
                consumir_cupo(
                    f"token:{contexto.jti}",
                    limite=LIMITE_POR_TOKEN,
                    ventana_segundos=VENTANA_SEGUNDOS,
                )
                consumir_cupo(
                    f"empresa:{contexto.empresa_id}",
                    limite=LIMITE_POR_EMPRESA,
                    ventana_segundos=VENTANA_SEGUNDOS,
                )
```

Con el import correspondiente:

```python
from ewoa.mcp.security.throttling import (
    LIMITE_POR_EMPRESA,
    LIMITE_POR_TOKEN,
    VENTANA_SEGUNDOS,
    consumir_cupo,
)
```

En `_estado_http`, el código `LIMITE_EXCEDIDO` ya devuelve 429. Añadir el header
`Retry-After` en la respuesta de error cuando el código sea ese:

```python
        except ErrorMcp as error:
            respuesta = JsonResponse(
                respuesta_error(peticion_id, error),
                status=_estado_http(error.codigo),
            )
            if error.codigo == CodigoError.LIMITE_EXCEDIDO:
                respuesta["Retry-After"] = str(VENTANA_SEGUNDOS)
            return respuesta
```

- [ ] **Paso 5: Ejecutar el test y verificar que pasa**

Ejecutar: `pytest ewoa/mcp/tests/test_throttling.py -v`
Esperado: PASA, 3 tests

- [ ] **Paso 6: Commit**

```bash
git add ewoa/mcp/security/throttling.py ewoa/mcp/views.py ewoa/mcp/tests/test_throttling.py
git commit -m "feat(mcp): rate limit calls per token and per company"
```

---

### Tarea 20: Selector y tool de productos

**Archivos:**
- Crear: `ewoa/mcp/selectors/__init__.py`, `ewoa/mcp/selectors/productos.py`
- Crear: `ewoa/mcp/tools/productos.py`
- Modificar: `ewoa/mcp/apps.py`
- Test: `ewoa/mcp/tests/test_tool_productos.py`

- [ ] **Paso 1: Escribir el test que falla**

```python
# ewoa/mcp/tests/test_tool_productos.py
import pytest

from ewoa.inventory.tests.factories import ProductoFactory
from ewoa.mcp.context.ejecucion import McpExecutionContext
from ewoa.mcp.tools.productos import BuscarProductos
from ewoa.users.tests.factories import AdminFactory

pytestmark = pytest.mark.django_db


@pytest.fixture
def contexto_admin():
    admin = AdminFactory()
    return McpExecutionContext(
        usuario=admin,
        empresa_id=getattr(admin, "empresa_id", 1) or 1,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        jti="j-1",
    )


def test_encuentra_por_fragmento_de_descripcion(contexto_admin):
    ProductoFactory(codigo="P001", descripcion="Coca Cola 350ml")
    ProductoFactory(codigo="P002", descripcion="Agua sin gas")

    salida = BuscarProductos().ejecutar({"texto": "coca"}, contexto_admin)

    assert len(salida["datos"]["productos"]) == 1
    assert salida["datos"]["productos"][0]["codigo"] == "P001"


def test_encuentra_por_codigo(contexto_admin):
    ProductoFactory(codigo="ABC123", descripcion="Producto cualquiera")

    salida = BuscarProductos().ejecutar({"texto": "ABC123"}, contexto_admin)

    assert len(salida["datos"]["productos"]) == 1


def test_el_resumen_menciona_la_empresa_y_el_conteo(contexto_admin):
    ProductoFactory(codigo="P001", descripcion="Coca Cola 350ml")

    salida = BuscarProductos().ejecutar({"texto": "coca"}, contexto_admin)

    assert "1" in salida["resumen"]
    assert contexto_admin.empresa_nombre in salida["resumen"]


def test_respeta_el_limite_maximo(contexto_admin):
    for indice in range(10):
        ProductoFactory(codigo=f"P{indice:03d}", descripcion=f"Producto {indice}")

    salida = BuscarProductos().ejecutar(
        {"texto": "Producto", "limite": 3}, contexto_admin
    )

    assert len(salida["datos"]["productos"]) == 3
    assert salida["datos"]["hay_mas"] is True


def test_oculta_precios_sin_el_permiso_de_precios():
    from ewoa.users.tests.factories import UserFactory
    from django.contrib.auth.models import Permission

    usuario = UserFactory()
    usuario.user_permissions.add(
        Permission.objects.get(codename="view_producto", content_type__app_label="inventory")
    )
    contexto = McpExecutionContext(
        usuario=usuario,
        empresa_id=1,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        jti="j-1",
    )
    ProductoFactory(codigo="P001", descripcion="Coca Cola 350ml")

    salida = BuscarProductos().ejecutar({"texto": "coca"}, contexto)

    assert "precio" not in salida["datos"]["productos"][0]
    assert salida["datos"]["precios_ocultos"] is True


def test_falla_sin_el_permiso_de_ver_productos():
    from ewoa.mcp.protocol.errores import ErrorPermisoFaltante
    from ewoa.users.tests.factories import UserFactory

    contexto = McpExecutionContext(
        usuario=UserFactory(),
        empresa_id=1,
        client_id="abc",
        scopes=frozenset({"erp:productos:read"}),
        jti="j-1",
    )

    with pytest.raises(ErrorPermisoFaltante):
        BuscarProductos().ejecutar({"texto": "coca"}, contexto)
```

- [ ] **Paso 2: Ejecutar el test y verificar que falla**

Ejecutar: `pytest ewoa/mcp/tests/test_tool_productos.py -v`
Esperado: FALLA con `ModuleNotFoundError: No module named 'ewoa.mcp.tools.productos'`

Antes de continuar, confirmar que `ProductoFactory` existe en
`ewoa/inventory/tests/factories.py` y qué campos obligatorios exige. Si requiere
`tarifa_iva` o `unidad_medida`, usar las factories correspondientes en el test.

- [ ] **Paso 3: Escribir el selector**

```python
# ewoa/mcp/selectors/__init__.py
```

```python
# ewoa/mcp/selectors/productos.py
"""Consultas de solo lectura sobre el catálogo de productos."""

from __future__ import annotations

from django.db.models import Q, QuerySet

from ewoa.inventory.models.productos import Producto


def buscar(texto: str, solo_activos: bool = True) -> QuerySet[Producto]:
    consulta = Producto.objects.select_related("unidad_medida", "tarifa_iva")

    if solo_activos:
        consulta = consulta.filter(activo=True)

    if texto:
        consulta = consulta.filter(
            Q(descripcion__unaccent__icontains=texto)
            | Q(codigo__icontains=texto)
            | Q(referencia__icontains=texto)
        )

    return consulta.order_by("descripcion")
```

Si la extensión `unaccent` no está habilitada en las bases de empresa, sustituir
`descripcion__unaccent__icontains` por `descripcion__icontains`. Comprobarlo mirando cómo
lo resuelve `SearchableMixin` en `ewoa/core/models/mixins.py:183`.

- [ ] **Paso 4: Escribir el tool**

```python
# ewoa/mcp/tools/productos.py
"""Tools de consulta del catálogo de productos."""

from __future__ import annotations

from typing import Any

from ewoa.mcp.constants import LIMITE_FILAS_MAXIMO, LIMITE_FILAS_POR_DEFECTO
from ewoa.mcp.selectors import productos as selector_productos
from ewoa.mcp.tools.base import McpTool

PERMISO_VER_PRODUCTOS = "inventory.view_producto"
PERMISO_VER_PRECIOS = "inventory.view_producto_precios"


class BuscarProductos(McpTool):
    nombre = "buscar_productos"
    descripcion = (
        "Busca productos del catálogo por nombre, código o referencia. "
        "Devuelve código, descripción, unidad de medida y, si el usuario tiene "
        "permiso, el precio de venta. Úsalo cuando el usuario pregunte por un "
        "producto sin dar su código exacto."
    )
    scope_requerido = "erp:productos:read"
    permisos_requeridos = (PERMISO_VER_PRODUCTOS,)
    esquema_entrada = {
        "type": "object",
        "properties": {
            "texto": {
                "type": "string",
                "description": "Fragmento del nombre, código o referencia.",
            },
            "solo_activos": {"type": "boolean", "default": True},
            "limite": {
                "type": "integer",
                "minimum": 1,
                "maximum": LIMITE_FILAS_MAXIMO,
                "default": LIMITE_FILAS_POR_DEFECTO,
            },
        },
        "required": ["texto"],
        "additionalProperties": False,
    }

    def ejecutar(self, argumentos: dict[str, Any], contexto: Any) -> dict[str, Any]:
        contexto.exigir_permiso(PERMISO_VER_PRODUCTOS)

        texto = (argumentos.get("texto") or "").strip()
        limite = min(
            int(argumentos.get("limite") or LIMITE_FILAS_POR_DEFECTO),
            LIMITE_FILAS_MAXIMO,
        )
        puede_ver_precios = contexto.tiene_permiso(PERMISO_VER_PRECIOS)

        consulta = selector_productos.buscar(
            texto, solo_activos=argumentos.get("solo_activos", True)
        )
        encontrados = list(consulta[: limite + 1])
        hay_mas = len(encontrados) > limite
        encontrados = encontrados[:limite]

        productos = [
            self._serializar(producto, puede_ver_precios) for producto in encontrados
        ]

        return {
            "datos": {
                "productos": productos,
                "hay_mas": hay_mas,
                "precios_ocultos": not puede_ver_precios,
            },
            "resumen": self._resumen(len(productos), texto, hay_mas, contexto),
        }

    def _serializar(self, producto: Any, puede_ver_precios: bool) -> dict[str, Any]:
        fila = {
            "id": producto.id,
            "codigo": producto.codigo,
            "descripcion": producto.descripcion,
            "referencia": producto.referencia or "",
            "unidad_medida": (
                producto.unidad_medida.descripcion if producto.unidad_medida else ""
            ),
            "maneja_existencias": producto.maneja_existencias,
        }

        if puede_ver_precios:
            primer_precio = (
                producto.precios.filter(activo=True).order_by("numero_precio").first()
                if hasattr(producto, "precios")
                else None
            )
            fila["precio"] = float(primer_precio.precio) if primer_precio else None

        return fila

    def _resumen(self, cantidad: int, texto: str, hay_mas: bool, contexto: Any) -> str:
        if cantidad == 0:
            return (
                f"No se encontraron productos que coincidan con '{texto}' "
                f"en {contexto.empresa_nombre}."
            )

        sufijo = " Hay más resultados disponibles." if hay_mas else ""
        return (
            f"Se encontraron {cantidad} productos que coinciden con '{texto}' "
            f"en {contexto.empresa_nombre}.{sufijo}"
        )
```

Confirmar el `related_name` real de `ProductoPrecio` hacia `Producto` en
`ewoa/inventory/models/productos.py`. Si no es `precios`, ajustar `_serializar`.

- [ ] **Paso 5: Registrar el tool al arrancar la app**

En `ewoa/mcp/apps.py`, añadir el método `ready`:

```python
    def ready(self) -> None:
        from ewoa.mcp.registry import tools as registro
        from ewoa.mcp.tools.productos import BuscarProductos

        registro.registrar(BuscarProductos())
```

- [ ] **Paso 6: Ejecutar los tests y verificar que pasan**

Ejecutar: `pytest ewoa/mcp/tests/test_tool_productos.py -v`
Esperado: PASA, 6 tests

- [ ] **Paso 7: Commit**

```bash
git add ewoa/mcp/selectors ewoa/mcp/tools/productos.py ewoa/mcp/apps.py ewoa/mcp/tests/test_tool_productos.py
git commit -m "feat(mcp): add buscar_productos tool with permission-aware pricing"
```

---

### Tarea 21: Auditoría de cada llamada

**Archivos:**
- Crear: `ewoa/mcp/services/__init__.py`, `ewoa/mcp/services/auditoria_service.py`
- Modificar: `ewoa/mcp/views.py`
- Test: `ewoa/mcp/tests/test_auditoria.py`

- [ ] **Paso 1: Escribir el test que falla**

```python
# ewoa/mcp/tests/test_auditoria.py
import pytest

from ewoa.mcp.models import McpAuditEntry
from ewoa.mcp.services.auditoria_service import registrar_llamada
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def test_registra_una_llamada_exitosa():
    usuario = UserFactory()

    registrar_llamada(
        usuario_id=usuario.id,
        empresa_id=42,
        client_id="abc",
        tool="buscar_productos",
        argumentos={"texto": "coca"},
        filas_devueltas=3,
        duracion_ms=87,
        exitoso=True,
        jti="j-1",
    )

    entrada = McpAuditEntry.objects.get()
    assert entrada.tool == "buscar_productos"
    assert entrada.filas_devueltas == 3
    assert entrada.exitoso is True


def test_registra_un_fallo_con_su_mensaje():
    registrar_llamada(
        usuario_id=1,
        empresa_id=42,
        client_id="abc",
        tool="buscar_productos",
        argumentos={},
        filas_devueltas=0,
        duracion_ms=5,
        exitoso=False,
        jti="j-2",
        mensaje_error="Permiso faltante",
    )

    assert McpAuditEntry.objects.get().mensaje_error == "Permiso faltante"


def test_los_argumentos_sensibles_no_se_guardan_en_claro():
    registrar_llamada(
        usuario_id=1,
        empresa_id=42,
        client_id="abc",
        tool="buscar_productos",
        argumentos={"texto": "coca", "password": "secreto"},
        filas_devueltas=0,
        duracion_ms=5,
        exitoso=True,
        jti="j-3",
    )

    guardados = McpAuditEntry.objects.get().argumentos
    assert guardados["texto"] == "coca"
    assert guardados["password"] == "***"
```

- [ ] **Paso 2: Ejecutar el test y verificar que falla**

Ejecutar: `pytest ewoa/mcp/tests/test_auditoria.py -v`
Esperado: FALLA con `ModuleNotFoundError: No module named 'ewoa.mcp.services'`

- [ ] **Paso 3: Escribir la implementación**

```python
# ewoa/mcp/services/__init__.py
```

```python
# ewoa/mcp/services/auditoria_service.py
"""Registro de llamadas MCP en la bitácora de la empresa."""

from __future__ import annotations

import logging
from typing import Any

from ewoa.mcp.models import McpAuditEntry

logger = logging.getLogger(__name__)

_CLAVES_SENSIBLES = frozenset({"password", "token", "secret", "authorization"})


def _sanear(argumentos: dict[str, Any]) -> dict[str, Any]:
    return {
        clave: ("***" if clave.lower() in _CLAVES_SENSIBLES else valor)
        for clave, valor in argumentos.items()
    }


def registrar_llamada(
    usuario_id: int,
    empresa_id: int,
    client_id: str,
    tool: str,
    argumentos: dict[str, Any],
    filas_devueltas: int,
    duracion_ms: int,
    exitoso: bool,
    jti: str,
    mensaje_error: str = "",
) -> None:
    try:
        McpAuditEntry.objects.create(
            usuario_id=usuario_id,
            empresa_id=empresa_id,
            client_id=client_id,
            tool=tool,
            argumentos=_sanear(argumentos),
            filas_devueltas=filas_devueltas,
            duracion_ms=duracion_ms,
            exitoso=exitoso,
            mensaje_error=mensaje_error[:2000],
            jti=jti,
        )
    except Exception:
        # La bitácora nunca debe tumbar la respuesta al usuario.
        logger.exception("No se pudo registrar la llamada MCP a %s", tool)
```

- [ ] **Paso 4: Invocar la auditoría desde la vista**

En `ewoa/mcp/views.py`, envolver el despacho de `tools/call` midiendo el tiempo. Añadir
los imports:

```python
import time

from ewoa.mcp.services.auditoria_service import registrar_llamada
```

Sustituir la llamada a `despachar` dentro del bloque `try` por:

```python
            inicio = time.monotonic()
            try:
                resultado = despachar(metodo, parametros, contexto)
            except ErrorMcp as error:
                if metodo == "tools/call" and not isinstance(
                    contexto, _ContextoAnonimo
                ):
                    registrar_llamada(
                        usuario_id=contexto.usuario.id,
                        empresa_id=contexto.empresa_id,
                        client_id=contexto.client_id,
                        tool=str(parametros.get("name") or ""),
                        argumentos=parametros.get("arguments") or {},
                        filas_devueltas=0,
                        duracion_ms=int((time.monotonic() - inicio) * 1000),
                        exitoso=False,
                        jti=contexto.jti,
                        mensaje_error=error.mensaje,
                    )
                raise

            if metodo == "tools/call" and not isinstance(contexto, _ContextoAnonimo):
                estructurado = resultado.get("structuredContent") or {}
                primera_lista = next(
                    (v for v in estructurado.values() if isinstance(v, list)), []
                )
                registrar_llamada(
                    usuario_id=contexto.usuario.id,
                    empresa_id=contexto.empresa_id,
                    client_id=contexto.client_id,
                    tool=str(parametros.get("name") or ""),
                    argumentos=parametros.get("arguments") or {},
                    filas_devueltas=len(primera_lista),
                    duracion_ms=int((time.monotonic() - inicio) * 1000),
                    exitoso=True,
                    jti=contexto.jti,
                )
```

- [ ] **Paso 5: Ejecutar los tests y verificar que pasan**

Ejecutar: `pytest ewoa/mcp/tests/test_auditoria.py -v`
Esperado: PASA, 3 tests

- [ ] **Paso 6: Commit**

```bash
git add ewoa/mcp/services ewoa/mcp/views.py ewoa/mcp/tests/test_auditoria.py
git commit -m "feat(mcp): audit every tool call with duration and row count"
```

---

### Tarea 22: Prueba de aislamiento entre empresas

Es la prueba que decide si el servicio puede salir a internet. Debe existir antes del
despliegue público.

**Archivos:**
- Test: `ewoa/mcp/tests/test_aislamiento_tenant.py`

- [ ] **Paso 1: Escribir la prueba**

```python
# ewoa/mcp/tests/test_aislamiento_tenant.py
"""El tenant vive en el token y no en los parámetros.

Estas pruebas verifican que ningún camino de entrada permite que una conexión
autorizada para una empresa lea datos de otra.
"""

import pytest

from ewoa.mcp.protocol.errores import ErrorMcp
from ewoa.mcp.security.scopes import construir_contexto
from ewoa.users.tests.factories import UserFactory

pytestmark = pytest.mark.django_db


def test_rechaza_un_token_cuya_empresa_no_es_la_del_usuario():
    usuario = UserFactory()
    claims = {
        "sub": str(usuario.id),
        "empresa_id": (usuario.empresa_id or 0) + 999,
        "scope": "erp:productos:read",
        "jti": "j-1",
        "client_id": "abc",
    }

    with pytest.raises(ErrorMcp):
        construir_contexto(claims)


def test_rechaza_un_token_de_usuario_desactivado():
    usuario = UserFactory(is_active=False)
    claims = {
        "sub": str(usuario.id),
        "empresa_id": usuario.empresa_id,
        "scope": "erp:productos:read",
        "jti": "j-1",
        "client_id": "abc",
    }

    with pytest.raises(ErrorMcp):
        construir_contexto(claims)


def test_ningun_tool_acepta_empresa_como_parametro():
    """La empresa no puede ser influenciable desde el prompt."""
    from ewoa.mcp.registry import tools as registro

    for tool in registro.listar_para(
        frozenset(
            {
                "erp:productos:read",
                "erp:terceros:read",
                "erp:movimientos:read",
                "erp:cartera:read",
            }
        )
    ):
        propiedades = tool.esquema_entrada.get("properties", {})
        assert "empresa_id" not in propiedades, (
            f"El tool '{tool.nombre}' expone 'empresa_id' como parámetro; "
            "el tenant debe venir solo del token."
        )
        assert "empresa" not in propiedades, (
            f"El tool '{tool.nombre}' expone 'empresa' como parámetro."
        )
```

- [ ] **Paso 2: Ejecutar y verificar que pasa**

Ejecutar: `pytest ewoa/mcp/tests/test_aislamiento_tenant.py -v`
Esperado: PASA, 3 tests

Si alguna falla, **no continuar**: corregir el código antes de seguir.

- [ ] **Paso 3: Ejecutar toda la batería de la app**

Ejecutar: `pytest ewoa/mcp -v`
Esperado: todas en verde, sin fallos ni errores

- [ ] **Paso 4: Commit**

```bash
git add ewoa/mcp/tests/test_aislamiento_tenant.py
git commit -m "test(mcp): assert tenant isolation cannot be bypassed via tool params"
```

---

### Tarea 23: Validación contra clientes reales

Ninguna prueba automática sustituye conectar el conector de verdad.

**Archivos:** ninguno; es verificación manual con evidencia.

- [ ] **Paso 1: Desplegar en el entorno de pruebas**

```bash
docker compose -f testing.yml up -d --build mcp
```

- [ ] **Paso 2: Comprobar el descubrimiento**

```bash
curl -sS https://mcp-testing.pymesoftware.co/.well-known/oauth-protected-resource | jq
curl -sS https://auth-testing.pymesoftware.co/.well-known/oauth-authorization-server | jq
```

Esperado: ambos devuelven JSON con `resource`, `authorization_servers` e `issuer`
apuntando a los dominios de pruebas, no a localhost.

- [ ] **Paso 3: Comprobar el reto de autenticación**

```bash
curl -sS -i -X POST https://mcp-testing.pymesoftware.co/mcp \
  -H 'Content-Type: application/json' \
  -H 'MCP-Protocol-Version: 2026-07-28' \
  -H 'Mcp-Method: tools/list' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

Esperado: `HTTP/1.1 401` con header `WWW-Authenticate` que contiene
`resource_metadata="https://mcp-testing.pymesoftware.co/.well-known/oauth-protected-resource"`.

- [ ] **Paso 4: Conectar Claude**

En Claude, añadir un conector personalizado apuntando a
`https://mcp-testing.pymesoftware.co/mcp`. Completar el flujo de autorización con un
usuario de pruebas del ERP y preguntar: *"¿Qué productos tienes que contengan 'coca'?"*

Esperado: Claude invoca `buscar_productos` y responde con productos de la empresa del
usuario de pruebas.

- [ ] **Paso 5: Conectar ChatGPT**

Repetir con un conector en ChatGPT sobre la misma URL.

Esperado: mismo comportamiento. Si el registro dinámico falla, revisar el cuerpo que envía
el cliente al endpoint `/oauth/register` en los logs del contenedor y ajustar la
validación de `redirect_uris`.

- [ ] **Paso 6: Verificar la bitácora**

Consultar `mcp_auditoria` en la base de datos de la empresa de pruebas.

Esperado: una fila por cada consulta hecha desde los asistentes, con el `client_id`
correcto y `filas_devueltas` distinto de cero.

- [ ] **Paso 7: Verificar la revocación**

Revocar la conexión y repetir la pregunta desde el asistente.

Esperado: el asistente informa que perdió el acceso; el token deja de servir en menos de
15 minutos, o de inmediato si su `jti` está en la lista de revocación.

- [ ] **Paso 8: Registrar la evidencia**

Anotar los resultados en `docs/superpowers/plans/2026-08-13-servidor-mcp-fase-0-1.md`
bajo un apartado "Evidencia de validación", con fecha y cliente probado.

---

## Cierre de la Fase 1

Al completar la Tarea 21, existe un servidor MCP en pruebas al que ChatGPT y Claude se
conectan por OAuth y consultan productos con los permisos del usuario. El siguiente plan
cubre las Fases 2 a 5: el resto de tools de productos y terceros, los resources, los
movimientos con sus agregaciones, la búsqueda inteligente y la interfaz en el front.
