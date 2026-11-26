"""Servicios — gastos / retenciones / cuentas contables."""

from __future__ import annotations

from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError, transaction
from django.db.models import Q

from ewoa.contabilidad.constants.gasto_cuenta_contable_defaults import (
    CUENTA_RETEICA_GASTOS,
)
from ewoa.contabilidad.errors.errores_gasto_retencion_cuenta_contable import (
    GastoRetencionCuentaContableDatoRequeridoError,
    GastoRetencionCuentaContableDatosInvalidosError,
    GastoRetencionCuentaContableEnUsoError,
    GastoRetencionCuentaContableExistenteError,
    GastoRetencionCuentaContableNoEncontradaError,
    GastoRetencionCuentaContablePermissionError,
)
from ewoa.contabilidad.models.concepto_retencion import ConceptoRetencion
from ewoa.contabilidad.models.gasto_cuenta_contable import (
    EstadoConfiguracionGastoChoices,
)
from ewoa.contabilidad.models.gasto_retencion_cuenta_contable import (
    CUENTAS_API,
    GastoRetencionCuentaContable,
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas, TipoCuentaChoices
from ewoa.contabilidad.serializers.gasto_retencion_cuenta_contable import (
    serializar_gasto_retencion_api,
)
from ewoa.contabilidad.services.plan_de_cuentas_service import PlanDeCuentasService
from ewoa.contabilidad.services.resolver_tarifa_concepto import (
    serializar_tarifas_concepto,
)
from ewoa.inventory.errors.errores_gasto import GastoNotFoundError
from ewoa.inventory.models.gasto import Gasto
from ewoa.inventory.models.gasto_documento import GastoDocumento

_CUENTA_RELACIONES = list(CUENTAS_API)
_CUENTAS_RETEFUENTE_API = (
    "cuenta_retefuente_declarante",
    "cuenta_retefuente_no_declarante",
)
_CUENTAS_RETEFICA_API = (
    "cuenta_reteica_declarante",
    "cuenta_reteica_no_declarante",
)


def _campo_requerido(payload: dict, campo: str) -> None:
    if campo not in payload or payload[campo] in (None, ""):
        raise GastoRetencionCuentaContableDatoRequeridoError(field=campo)


def _validar_permiso_ver(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm(
        "contabilidad.view_gastoretencioncuentacontable"
    ):
        raise GastoRetencionCuentaContablePermissionError(action="consultar")


def _obtener_gasto(gasto_id: Any) -> Gasto:
    if gasto_id in (None, ""):
        raise GastoRetencionCuentaContableDatoRequeridoError(field="gasto")
    if isinstance(gasto_id, bool):
        raise GastoNotFoundError()
    try:
        pk = int(gasto_id)
    except (TypeError, ValueError) as exc:
        raise GastoNotFoundError() from exc

    gasto = Gasto.objects.filter(pk=pk).select_related("categoria").first()
    if gasto is None:
        raise GastoNotFoundError()
    if not gasto.activo:
        raise GastoRetencionCuentaContableDatosInvalidosError(
            message="El gasto está inactivo y no puede parametrizarse.",
            field="gasto",
            solution="Active el gasto en Facturación → Datos → Gastos o elija otro.",
        )
    return gasto


def _obtener_concepto_retencion(concepto_id: Any) -> ConceptoRetencion:
    if concepto_id in (None, ""):
        raise GastoRetencionCuentaContableDatoRequeridoError(field="concepto_retencion")
    try:
        return ConceptoRetencion.objects.get(pk=concepto_id)
    except (ConceptoRetencion.DoesNotExist, TypeError, ValueError) as exc:
        raise GastoRetencionCuentaContableDatosInvalidosError(
            message="El concepto de retención seleccionado no es válido.",
            field="concepto_retencion",
            solution="Elija un concepto de la lista oficial del administrador.",
        ) from exc


def _obtener_cuenta_contable(cuenta_id: Any, *, field: str) -> PlanDeCuentas:
    if cuenta_id in (None, ""):
        raise GastoRetencionCuentaContableDatoRequeridoError(field=field)
    return PlanDeCuentasService.resolver_cuenta_detalle_activa(cuenta_id)


def _resolver_cuenta_reteica_gasto_default() -> PlanDeCuentas:
    cuenta = (
        PlanDeCuentas.objects.filter(
            cuenta_contable=CUENTA_RETEICA_GASTOS,
            activo=True,
            tipo_cuenta=TipoCuentaChoices.DETALLE,
        )
        .order_by("pk")
        .first()
    )
    if cuenta is None:
        raise GastoRetencionCuentaContableDatosInvalidosError(
            message=(
                f"No se encontró la cuenta ReteICA {CUENTA_RETEICA_GASTOS} "
                "activa en el PUC."
            ),
            field="cuenta_reteica_declarante",
            solution=(
                "Ejecute el comando de poblar plan de cuentas o cree la "
                f"cuenta {CUENTA_RETEICA_GASTOS} como detalle activa."
            ),
        )
    return cuenta


def _aplicar_defaults_reteica_en_payload(payload: dict) -> None:
    """UI de gastos solo parametriza Retefuente; ReteICA usa 236801 por defecto."""
    cuenta_default: PlanDeCuentas | None = None
    for api_key in _CUENTAS_RETEFICA_API:
        if payload.get(api_key) not in (None, ""):
            continue
        if cuenta_default is None:
            cuenta_default = _resolver_cuenta_reteica_gasto_default()
        payload[api_key] = cuenta_default.pk


def _cargar_con_relaciones(registro_id: int) -> GastoRetencionCuentaContable:
    return GastoRetencionCuentaContable.objects.select_related(
        "gasto",
        "gasto__categoria",
        "concepto_retencion",
        *_CUENTA_RELACIONES,
    ).get(pk=registro_id)


def _obtener_registro(registro_id: int) -> GastoRetencionCuentaContable:
    registro = (
        GastoRetencionCuentaContable.objects.select_related(
            "gasto",
            "gasto__categoria",
            "concepto_retencion",
            *_CUENTA_RELACIONES,
        )
        .filter(pk=registro_id)
        .first()
    )
    if registro is None:
        raise GastoRetencionCuentaContableNoEncontradaError()
    return registro


def _serializar_fila_catalogo(
    gasto: Gasto, regla: GastoRetencionCuentaContable | None
) -> dict:
    if regla is None:
        base = {
            "gasto_id": gasto.id,
            "codigo": gasto.codigo,
            "nombre": gasto.nombre,
            "categoria_nombre": gasto.categoria_nombre,
            "activo": gasto.activo,
            "tiene_regla": False,
            "estado_configuracion": EstadoConfiguracionGastoChoices.PENDIENTE,
            "regla_id": None,
            **serializar_tarifas_concepto(None),
        }
        for api_key in CUENTAS_API:
            base[api_key] = None
            base[f"{api_key}_cod"] = None
            base[f"{api_key}_desc"] = None
        return base

    data = serializar_gasto_retencion_api(regla)
    return {
        "gasto_id": gasto.id,
        "codigo": gasto.codigo,
        "nombre": gasto.nombre,
        "categoria_nombre": gasto.categoria_nombre,
        "activo": gasto.activo,
        "tiene_regla": True,
        "estado_configuracion": EstadoConfiguracionGastoChoices.CONFIGURADO,
        "regla_id": regla.id,
        "concepto_retencion": data["concepto_retencion"],
        "concepto_retencion_desc": data["concepto_retencion_desc"],
        "concepto_retencion_anio": data["concepto_retencion_anio"],
        "pct_declarante": data["pct_declarante"],
        "pct_no_declarante": data["pct_no_declarante"],
        "valor_base_uvt": data["valor_base_uvt"],
        **{k: data[k] for k in CUENTAS_API},
        **{f"{k}_cod": data[f"{k}_cod"] for k in CUENTAS_API},
        **{f"{k}_desc": data[f"{k}_desc"] for k in CUENTAS_API},
    }


class GastoRetencionCuentaContableService:
    @staticmethod
    def validar_permiso_ver(user: AbstractUser | None) -> None:
        _validar_permiso_ver(user)

    @staticmethod
    def obtener(user: AbstractUser, registro_id: int) -> dict:
        _validar_permiso_ver(user)
        return serializar_gasto_retencion_api(_obtener_registro(registro_id))

    @staticmethod
    def listar(user: AbstractUser) -> list[dict]:
        _validar_permiso_ver(user)
        qs = GastoRetencionCuentaContable.objects.select_related(
            "gasto",
            "gasto__categoria",
            "concepto_retencion",
            *_CUENTA_RELACIONES,
        ).order_by("gasto__nombre", "gasto__codigo")
        return [serializar_gasto_retencion_api(r) for r in qs]

    @staticmethod
    def listar_catalogo(user: AbstractUser, params: dict | None = None) -> list[dict]:
        """Catálogo de gastos con semáforo de retención (opcional por gasto)."""
        _validar_permiso_ver(user)
        params = params or {}

        qs = Gasto.objects.select_related("categoria").order_by("nombre", "codigo")

        search = str(params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(codigo__icontains=search)
                | Q(nombre__icontains=search)
                | Q(categoria__nombre__icontains=search)
            )

        activo = params.get("activo")
        if activo is not None and str(activo).strip() != "":
            val = str(activo).strip().lower()
            if val in ("true", "1", "si", "sí"):
                qs = qs.filter(activo=True)
            elif val in ("false", "0", "no"):
                qs = qs.filter(activo=False)

        reglas = {
            r.gasto_id: r
            for r in GastoRetencionCuentaContable.objects.select_related(
                "gasto",
                "gasto__categoria",
                "concepto_retencion",
                *_CUENTA_RELACIONES,
            )
        }

        filas = [_serializar_fila_catalogo(g, reglas.get(g.id)) for g in qs]

        estado = str(params.get("estado_configuracion") or "").strip().upper()
        if estado in {
            EstadoConfiguracionGastoChoices.CONFIGURADO,
            EstadoConfiguracionGastoChoices.PENDIENTE,
        }:
            filas = [f for f in filas if f["estado_configuracion"] == estado]

        tiene_regla = params.get("tiene_regla")
        if tiene_regla is not None and str(tiene_regla).strip() != "":
            val = str(tiene_regla).strip().lower()
            if val in ("true", "1", "si", "sí"):
                filas = [f for f in filas if f["tiene_regla"]]
            elif val in ("false", "0", "no"):
                filas = [f for f in filas if not f["tiene_regla"]]

        return filas

    @staticmethod
    def _validar_payload_cuentas(payload: dict) -> dict[str, PlanDeCuentas]:
        cuentas: dict[str, PlanDeCuentas] = {}
        for api_key in CUENTAS_API:
            _campo_requerido(payload, api_key)
            cuentas[api_key] = _obtener_cuenta_contable(payload[api_key], field=api_key)
        return cuentas

    @staticmethod
    @transaction.atomic
    def adicionar(
        user: AbstractUser | None,
        payload: dict,
        *,
        validar_permiso: bool = True,
    ) -> dict:
        if validar_permiso and (
            user is None
            or not user.has_perm("contabilidad.add_gastoretencioncuentacontable")
        ):
            raise GastoRetencionCuentaContablePermissionError()

        _campo_requerido(payload, "gasto")
        _campo_requerido(payload, "concepto_retencion")

        gasto = _obtener_gasto(payload["gasto"])
        concepto = _obtener_concepto_retencion(payload["concepto_retencion"])
        _aplicar_defaults_reteica_en_payload(payload)
        cuentas = GastoRetencionCuentaContableService._validar_payload_cuentas(payload)

        if GastoRetencionCuentaContable.objects.filter(gasto=gasto).exists():
            raise GastoRetencionCuentaContableExistenteError()

        try:
            registro = GastoRetencionCuentaContable.objects.create(
                gasto=gasto,
                concepto_retencion=concepto,
                **cuentas,
            )
        except IntegrityError as exc:
            raise GastoRetencionCuentaContableExistenteError() from exc
        return serializar_gasto_retencion_api(_cargar_con_relaciones(registro.pk))

    @staticmethod
    @transaction.atomic
    def modificar(
        user: AbstractUser | None,
        registro_id: int,
        payload: dict,
    ) -> dict:
        if user is None or not user.has_perm(
            "contabilidad.change_gastoretencioncuentacontable"
        ):
            raise GastoRetencionCuentaContablePermissionError(action="modificar")

        registro = _obtener_registro(registro_id)
        update_fields: list[str] = []

        if "concepto_retencion" in payload:
            registro.concepto_retencion = _obtener_concepto_retencion(
                payload["concepto_retencion"]
            )
            update_fields.append("concepto_retencion")

        for api_key in CUENTAS_API:
            if api_key in payload:
                setattr(
                    registro,
                    api_key,
                    _obtener_cuenta_contable(payload[api_key], field=api_key),
                )
                update_fields.append(api_key)

        if "gasto" in payload and payload["gasto"] not in (None, ""):
            nuevo_gasto = _obtener_gasto(payload["gasto"])
            if nuevo_gasto.id != registro.gasto_id:
                if GastoRetencionCuentaContable.objects.filter(
                    gasto=nuevo_gasto
                ).exists():
                    raise GastoRetencionCuentaContableExistenteError()
                registro.gasto = nuevo_gasto
                update_fields.append("gasto")

        if not update_fields:
            return serializar_gasto_retencion_api(_cargar_con_relaciones(registro.pk))

        update_fields.append("updated_at")
        try:
            registro.save(update_fields=update_fields)
        except IntegrityError as exc:
            raise GastoRetencionCuentaContableExistenteError() from exc
        return serializar_gasto_retencion_api(_cargar_con_relaciones(registro.pk))

    @staticmethod
    @transaction.atomic
    def eliminar(
        user: AbstractUser | None, registro: GastoRetencionCuentaContable
    ) -> None:
        if user is None or not user.has_perm(
            "contabilidad.delete_gastoretencioncuentacontable"
        ):
            raise GastoRetencionCuentaContablePermissionError(action="eliminar")

        if GastoRetencionCuentaContableService._registro_en_uso(registro):
            raise GastoRetencionCuentaContableEnUsoError()
        registro.delete()

    @staticmethod
    def _gasto_ids_en_uso(gasto_ids: list[int]) -> set[int]:
        if not gasto_ids:
            return set()
        return set(
            GastoDocumento.objects.filter(gasto_id__in=gasto_ids).values_list(
                "gasto_id", flat=True
            )
        )

    @staticmethod
    def _registro_en_uso(registro: GastoRetencionCuentaContable) -> bool:
        # La retención se resuelve al contabilizar; no hay FK histórica.
        # Bloqueamos si el gasto ya tiene documentos (misma política que GASPUC).
        return GastoDocumento.objects.filter(gasto_id=registro.gasto_id).exists()

    @staticmethod
    @transaction.atomic
    def eliminar_todos(user: AbstractUser) -> dict[str, int]:
        if not user.has_perm("contabilidad.delete_gastoretencioncuentacontable"):
            raise GastoRetencionCuentaContablePermissionError(action="eliminar")

        filas = list(GastoRetencionCuentaContable.objects.values_list("id", "gasto_id"))
        if not filas:
            return {"eliminados": 0, "no_eliminados": 0}

        en_uso = GastoRetencionCuentaContableService._gasto_ids_en_uso(
            [gasto_id for _, gasto_id in filas]
        )
        ids_borrar = [pk for pk, gasto_id in filas if gasto_id not in en_uso]
        no_eliminados = len(filas) - len(ids_borrar)
        eliminados = 0
        if ids_borrar:
            eliminados, _ = GastoRetencionCuentaContable.objects.filter(
                pk__in=ids_borrar
            ).delete()
            # .delete() en multi-tabla puede devolver conteo agregado; preferimos filas.
            eliminados = len(ids_borrar)
        return {"eliminados": eliminados, "no_eliminados": no_eliminados}

    @staticmethod
    def delete_all(request) -> dict:
        resultado = GastoRetencionCuentaContableService.eliminar_todos(
            user=request.user
        )
        return {
            "message": "Proceso de eliminación masiva finalizado",
            "data": resultado,
        }

    @staticmethod
    def obtener_para_exportar(user: AbstractUser):
        _validar_permiso_ver(user)
        return GastoRetencionCuentaContable.objects.select_related(
            "gasto",
            "gasto__categoria",
            "concepto_retencion",
            *_CUENTA_RELACIONES,
        ).order_by("gasto__nombre", "gasto__codigo")
