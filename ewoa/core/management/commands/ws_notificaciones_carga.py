"""
Prueba de carga **in-process** del WebSocket de notificaciones (Django Channels).

Qué hace
    Crea N usuarios de prueba (o reutiliza una empresa existente), abre N conexiones
    ``WebsocketCommunicator`` contra ``NotificationConsumer``, y en bucle envía
    mensajes al grupo ``empresa_<id>`` vía ``channel_layer.group_send`` (igual que
    en producción). Mide tiempos de conexión, broadcast y recepciones OK.

Qué **no** hace
    No sustituye un test E2E con navegador ni herramientas externas (k6, etc.) contra
    Traefik/nginx: todo corre en el mismo proceso Python que Django.

Front y mismo stack Docker
    Las notificaciones que ve el navegador llegan por el **mismo** Redis/Channels y
    la **misma** base de datos que use el contenedor ``django`` donde ejecutas este
    comando. Si el front apunta a ``testing_2.yml`` (proyecto ``erp-web-back-dev-2``),
    el comando debe lanzarse **en ese compose**, no en otro stack paralelo; si no,
    el usuario conectado por WS en el front no comparte ``channel_layer`` ni
    ``empresa_id`` y no verás (o verás de forma inconsistente) las notificaciones
    de la carga.

Ejemplo actual de pruebas (Docker Compose)
    Ajusta el fichero compose y el ``-p`` si tu entorno difiere::

        docker compose -f testing_2.yml -p erp-web-back-dev-2 exec -T django \\
          python manage.py ws_notificaciones_carga \\
            --empresa-id 12 \\
            --conexiones 300 \\
            --rondas 222 \\
            --paralelo 40

Parámetros del comando (resumen)
    --empresa-id
        PK de ``SuscriptorEmpresa`` **ya existente** (p. ej. creada en admin). Los
        usuarios de carga se asocian a esa empresa; el broadcast va al grupo
        ``empresa_<este_id>``. Si omites este flag, el comando crea empresa de
        prueba con factory (requiere config BD o ``--sembrar-config``).

    --conexiones
        Cuántos clientes WebSocket simultáneos se abren (uno por usuario de prueba
        creado para la ejecución).

    --rondas
        Cuántas veces se hace ``group_send`` al grupo; en cada ronda **todas** las
        conexiones deberían recibir un mensaje. Más rondas = más estrés sostenido.

    --paralelo
        Máximo de handshakes WS en vuelo a la vez (semáforo asyncio). Valores altos
        aceleran la fase de conexión pero cargan CPU/Redis; si hay timeouts al
        conectar, baja ``--paralelo`` o sube ``--timeout-connect``.

    --timeout-connect / --timeout-recv
        Segundos máximos por handshake y por esperar un mensaje tras cada broadcast.
        Si ``recibidos_ok`` < ``enviados``, suele ser falta de tiempo, saturación o
        Redis lento.

    --repeticiones
        Repite toda la fase (conectar + rondas + desconectar) N veces e imprime
        estadísticas p50/p95 de tiempos.

    --sembrar-config
        Si faltan filas de host/puerto BD en configuración general, créalas desde
        ``POSTGRES_*`` / ``COMPANY_DB_*`` (solo relevante cuando **no** usas
        ``--empresa-id`` y hace falta factory de suscriptor).

    --limpiar
        Al final borra solo los usuarios creados en esa ejecución (por PK), no la
        empresa existente si usaste ``--empresa-id``.

Uso sin Docker (referencia)
    python manage.py migrate --noinput
    python manage.py ws_notificaciones_carga --sembrar-config --conexiones 80 --rondas 40 --paralelo 30
    python manage.py ws_notificaciones_carga --conexiones 50 --limpiar
    python manage.py ws_notificaciones_carga --empresa-id 128 --conexiones 200 --limpiar
"""

from __future__ import annotations

import asyncio
import os
import statistics
import time
import uuid
from typing import List, Optional
from unittest.mock import patch

from channels.layers import get_channel_layer
from channels.testing import WebsocketCommunicator
from django.core.management.base import BaseCommand, CommandError

from ewoa.core.consumers import NotificationConsumer
from ewoa.core.models.configuracion_general import (
    ConfiguracionGeneral,
    ConfiguracionGeneralOpciones,
)
from ewoa.core.models.suscriptor import Suscriptor, SuscriptorEmpresa
from ewoa.core.tests.factories import SuscriptorEmpresaFactory
from ewoa.users.tests.factories import UserFactory


def _default_host_port() -> tuple[str, str]:
    """Host y puerto Postgres para ``--sembrar-config`` (variables de entorno del contenedor)."""
    host = os.environ.get("COMPANY_DB_HOST") or os.environ.get("POSTGRES_HOST")
    port = os.environ.get("COMPANY_DB_PORT") or os.environ.get("POSTGRES_PORT")
    if not host:
        host = "postgres"
    if not port:
        port = "5432"
    return str(host), str(port)


def _ensure_config_bd(sembrar: bool) -> None:
    """
    Comprueba que existan host/puerto BD en configuración general.

    Si faltan y ``sembrar`` es True, los rellena con ``_default_host_port``.
    Si faltan y ``sembrar`` es False, lanza ``CommandError``.
    """
    from django.db import ProgrammingError

    try:
        host = (
            ConfiguracionGeneral.objects.filter(
                configuracion=ConfiguracionGeneralOpciones.DBHost.value
            )
            .values_list("valor_texto", flat=True)
            .first()
        )
        port = (
            ConfiguracionGeneral.objects.filter(
                configuracion=ConfiguracionGeneralOpciones.DBPort.value
            )
            .values_list("valor_texto", flat=True)
            .first()
        )
    except ProgrammingError as e:
        raise CommandError(
            "La tabla de configuración general no existe en esta base de datos. "
            "Ejecuta migraciones contra la BD configurada en settings, p. ej.: "
            f"python manage.py migrate --noinput (detalle: {e})"
        ) from e

    if host and port:
        return

    if not sembrar:
        raise CommandError(
            "Faltan filas en configuración general: "
            f"{ConfiguracionGeneralOpciones.DBHost.value} y/o "
            f"{ConfiguracionGeneralOpciones.DBPort.value}. "
            "Créalas a mano o ejecuta de nuevo con --sembrar-config."
        )

    h, p = _default_host_port()
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=ConfiguracionGeneralOpciones.DBHost.value,
        defaults={"valor_texto": h},
    )
    ConfiguracionGeneral.objects.update_or_create(
        configuracion=ConfiguracionGeneralOpciones.DBPort.value,
        defaults={"valor_texto": p},
    )


async def _safe_disconnect(comm: WebsocketCommunicator, timeout_s: float = 5.0) -> None:
    """Evita que ``disconnect()`` tras un ``connect`` fallido tumbe el comando (CancelledError)."""
    try:
        await asyncio.wait_for(comm.disconnect(), timeout=timeout_s)
    except (asyncio.TimeoutError, asyncio.CancelledError, Exception):
        pass


async def _connect_one(
    user,
    sem: asyncio.Semaphore,
    timeout_s: float,
) -> Optional[WebsocketCommunicator]:
    """
    Abre un cliente WS de prueba autenticado como ``user`` (``scope['user']``).

    Respeta ``sem`` para limitar conexiones simultáneas. Devuelve ``None`` si
    timeout, rechazo o error (tras intentar desconectar de forma segura).
    """
    async with sem:
        comm = WebsocketCommunicator(
            NotificationConsumer.as_asgi(),
            "/ws/notificaciones/",
        )
        comm.scope["user"] = user
        try:
            connected, _ = await asyncio.wait_for(
                comm.connect(),
                timeout=timeout_s,
            )
        except (asyncio.TimeoutError, asyncio.CancelledError):
            await _safe_disconnect(comm)
            return None
        except Exception:
            await _safe_disconnect(comm)
            return None
        if not connected:
            await _safe_disconnect(comm)
            return None
        return comm


async def _recv_one(comm: WebsocketCommunicator, timeout_s: float) -> bool:
    """
    Espera un mensaje saliente del consumer en ``timeout_s`` segundos.

    ``True`` si llegó un frame; ``False`` si timeout u otro error. Trata
    ``CancelledError`` (cancelación interna de ``wait_for``) como timeout.
    """
    try:
        await asyncio.wait_for(comm.receive_from(), timeout=timeout_s)
        return True
    except asyncio.TimeoutError:
        return False
    except asyncio.CancelledError:
        raise
    except Exception:
        return False


async def _run_phase(
    users: list,
    empresa_id: int,
    conexiones: int,
    paralelo: int,
    rondas: int,
    timeout_connect: float,
    timeout_recv: float,
) -> dict:
    """
    Una fase completa: conectar hasta ``conexiones`` clientes, ``rondas`` veces
    ``group_send`` a ``empresa_<empresa_id>``, recibir en paralelo y desconectar.

    Retorna métricas agregadas (tiempos, contadores, fallos de conexión).
    """
    sem = asyncio.Semaphore(paralelo)
    t0 = time.perf_counter()
    conns = await asyncio.gather(
        *[_connect_one(u, sem, timeout_connect) for u in users[:conexiones]],
    )
    t_connect = time.perf_counter() - t0
    communicators: List[WebsocketCommunicator] = [c for c in conns if c is not None]
    fallos_conexion = conexiones - len(communicators)

    channel_layer = get_channel_layer()
    if not channel_layer:
        for c in communicators:
            await _safe_disconnect(c)
        raise CommandError(
            "CHANNEL_LAYERS no está configurado (channel_layer es None)."
        )

    t_broadcast0 = time.perf_counter()
    enviados = 0
    recibidos_ok = 0
    for ronda in range(rondas):
        await channel_layer.group_send(
            f"empresa_{empresa_id}",
            {
                "type": "notificacion",
                "titulo": "Carga",
                "mensaje": f"ronda={ronda}",
                "nivel": "info",
            },
        )
        enviados += len(communicators)
        results = await asyncio.gather(
            *[_recv_one(c, timeout_recv) for c in communicators]
        )
        recibidos_ok += sum(1 for ok in results if ok)

    t_broadcast = time.perf_counter() - t_broadcast0

    for c in communicators:
        await _safe_disconnect(c)

    return {
        "t_connect": t_connect,
        "t_broadcast": t_broadcast,
        "conexiones_ok": len(communicators),
        "fallos_conexion": fallos_conexion,
        "enviados": enviados,
        "recibidos_ok": recibidos_ok,
        "rondas": rondas,
    }


class Command(BaseCommand):
    help = (
        "Carga in-process del WS de notificaciones: N clientes Channels, M rondas "
        "de group_send + receive. Ver docstring del módulo para Docker, front y "
        "significado de cada flag."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--conexiones",
            type=int,
            default=40,
            help=(
                "Número de usuarios WS de prueba: uno por conexión al grupo "
                "empresa_<id> (default 40)."
            ),
        )
        parser.add_argument(
            "--rondas",
            type=int,
            default=25,
            help=(
                "Cuántos group_send consecutivos al grupo; en cada una todas las "
                "conexiones deberían recibir un mensaje (default 25)."
            ),
        )
        parser.add_argument(
            "--paralelo",
            type=int,
            default=20,
            help=(
                "Máximo de handshakes WS simultáneos (semáforo). Más valor = conexión "
                "más agresiva; si hay timeouts, bajar o subir --timeout-connect (default 20)."
            ),
        )
        parser.add_argument(
            "--timeout-connect",
            type=float,
            default=45.0,
            help="Segundos máximos por handshake WS por cliente (default 45).",
        )
        parser.add_argument(
            "--timeout-recv",
            type=float,
            default=10.0,
            help=(
                "Segundos máximos para recibir un mensaje tras cada broadcast "
                "(default 10; subir si recibidos_ok < enviados)."
            ),
        )
        parser.add_argument(
            "--repeticiones",
            type=int,
            default=1,
            help=(
                "Ejecutar la fase completa (conectar + rondas + cerrar) N veces; "
                "imprime p50/p95 si N>1 (default 1)."
            ),
        )
        parser.add_argument(
            "--sembrar-config",
            action="store_true",
            help=(
                "Solo si NO usas --empresa-id: si faltan host/puerto BD en "
                "configuración general, crearlos desde POSTGRES_* / COMPANY_DB_*."
            ),
        )
        parser.add_argument(
            "--limpiar",
            action="store_true",
            help="Al terminar, borrar solo los User creados en esta ejecución (por PK).",
        )
        parser.add_argument(
            "--empresa-id",
            type=int,
            default=None,
            help=(
                "PK SuscriptorEmpresa existente: broadcast a empresa_<id>; no crea "
                "empresa nueva; crea usuarios de carga asociados a esa empresa."
            ),
        )

    def handle(self, *args, **options):
        """Orquesta creación de usuarios/empresa, fases asyncio y limpieza opcional."""
        conexiones: int = options["conexiones"]
        rondas: int = options["rondas"]
        paralelo: int = options["paralelo"]
        timeout_connect: float = options["timeout_connect"]
        timeout_recv: float = options["timeout_recv"]
        repeticiones: int = options["repeticiones"]
        limpiar: bool = options["limpiar"]
        sembrar_config: bool = options["sembrar_config"]
        empresa_id_arg: int | None = options["empresa_id"]

        if conexiones < 1 or rondas < 1:
            raise CommandError("--conexiones y --rondas deben ser >= 1.")
        if paralelo < 1:
            raise CommandError("--paralelo debe ser >= 1.")

        # Solo hace falta configuración BD al crear un suscriptor nuevo (factory).
        if empresa_id_arg is None:
            _ensure_config_bd(sembrar_config)

        run_tag = uuid.uuid4().hex[:12]
        user_ids: list[int] = []

        self.stdout.write(
            self.style.NOTICE(
                f"Inicio carga WS: conexiones={conexiones}, rondas={rondas}, "
                f"paralelo={paralelo}, repeticiones={repeticiones}, tag={run_tag}"
            )
        )

        if empresa_id_arg is not None:
            try:
                empresa = SuscriptorEmpresa.objects.get(pk=empresa_id_arg)
            except SuscriptorEmpresa.DoesNotExist as e:
                raise CommandError(
                    f"No existe SuscriptorEmpresa con id={empresa_id_arg}."
                ) from e
            self.stdout.write(
                self.style.NOTICE(
                    f"Usando empresa existente id={empresa.id} (razón social: {empresa.razon_social!r})."
                )
            )
        else:
            # Evita llamadas externas al crear suscriptor de prueba.
            with patch.object(Suscriptor, "_crear_subdominio_aws", lambda self: None):
                empresa = SuscriptorEmpresaFactory()

        for i in range(conexiones):
            email = f"ws_carga_{run_tag}_{i}@load.invalid"
            u = UserFactory(empresa=empresa, email=email)
            user_ids.append(u.pk)

        UserModel = UserFactory._meta.model
        users = list(UserModel.objects.filter(pk__in=user_ids).order_by("pk"))

        t_connect_samples: list[float] = []
        t_broadcast_samples: list[float] = []

        for rep in range(repeticiones):
            self.stdout.write(f"--- Repetición {rep + 1}/{repeticiones} ---")
            stats = asyncio.run(
                _run_phase(
                    users,
                    empresa.id,
                    conexiones,
                    paralelo,
                    rondas,
                    timeout_connect,
                    timeout_recv,
                )
            )
            t_connect_samples.append(stats["t_connect"])
            t_broadcast_samples.append(stats["t_broadcast"])

            self.stdout.write(
                f"  Conexiones OK: {stats['conexiones_ok']}/{conexiones} "
                f"(fallos: {stats['fallos_conexion']})"
            )
            self.stdout.write(
                f"  Tiempo conectar todas: {stats['t_connect']:.3f}s "
                f"(~{stats['t_connect'] / max(stats['conexiones_ok'], 1):.4f}s por OK)"
            )
            self.stdout.write(
                f"  Broadcast: {stats['rondas']} rondas, "
                f"enviados={stats['enviados']}, recibidos_ok={stats['recibidos_ok']}, "
                f"tiempo={stats['t_broadcast']:.3f}s"
            )
            thr = (
                stats["recibidos_ok"] / stats["t_broadcast"]
                if stats["t_broadcast"] > 0
                else 0
            )
            self.stdout.write(f"  Throughput recepciones: ~{thr:.1f} msgs/s (aprox.)")

            if stats["recibidos_ok"] < stats["enviados"]:
                self.stdout.write(
                    self.style.WARNING(
                        "  Algunos receives fallaron (timeout o error); revisa Redis, "
                        "CPU o CHANNEL_LAYERS."
                    )
                )

        if repeticiones > 1:
            self.stdout.write(self.style.NOTICE("--- Resumen multi-repetición ---"))
            self.stdout.write(
                f"  connect_wall p50={statistics.median(t_connect_samples):.3f}s "
                f"p95={_p95(t_connect_samples):.3f}s"
            )
            self.stdout.write(
                f"  broadcast p50={statistics.median(t_broadcast_samples):.3f}s "
                f"p95={_p95(t_broadcast_samples):.3f}s"
            )

        if empresa_id_arg is not None:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Empresa id={empresa.id} no fue creada por este comando (solo usuarios de carga)."
                )
            )
        else:
            self.stdout.write(
                self.style.SUCCESS(
                    f"Empresa de prueba id={empresa.id} creada por factory (no borrada)."
                )
            )

        if limpiar:
            n, _ = UserModel.objects.filter(pk__in=user_ids).delete()
            self.stdout.write(
                self.style.WARNING(f"Usuarios eliminados: {n} filas (User+relaciones).")
            )


def _p95(samples: list[float]) -> float:
    """Percentil 95 aproximado de una lista de tiempos (orden + índice redondeado)."""
    if not samples:
        return 0.0
    s = sorted(samples)
    idx = max(0, int(round(0.95 * (len(s) - 1))))
    return s[idx]
