"""
Servicios de negocio para plan de cuentas.
"""

from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from typing import Any

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError, transaction
from django.db.models import F, Sum

from ewoa.common.services.periodo_services import MES_CIERRE_CONTABLE
from ewoa.contabilidad.errors import (
    PlanDeCuentasCuentaExistenteError,
    PlanDeCuentasDatosInvalidosError,
    PlanDeCuentasDatosRequeridosError,
    PlanDeCuentasEnUsoError,
    PlanDeCuentasInactivaError,
    PlanDeCuentasNoEncontradaError,
    PlanDeCuentasPermissionError,
    PlanDeCuentasTipoMovimientoRequeridaError,
)
from ewoa.contabilidad.models.plan_de_cuentas import (
    NaturalezaChoices,
    PlanDeCuentas,
    TipoCuentaChoices,
)
from ewoa.contabilidad.models.saldo_contable import SaldoContable
from ewoa.contabilidad.serializers.plan_de_cuentas import PlanDeCuentasSerializer
from ewoa.contabilidad.services.plan_de_cuentas_cache_service import (
    invalidar_cache_plan_cuentas,
    parchear_listado_cacheado,
)


def _plan_cuentas_create_using(db_alias: str, **kwargs) -> PlanDeCuentas:
    """
    Punto único para crear filas (tests parchean aquí o ``objects.using``).
    """
    return PlanDeCuentas.objects.using(db_alias).create(**kwargs)


_CLASES_VALIDAS = set("123456789")
# Clase (1), grupo (2) y cuenta (4): sin movimientos → tipo Mayor obligatorio.
_NIVELES_TIPO_MAYOR_OBLIGATORIO = frozenset({1, 2, 4})


def _validar_requiere_nit_y_centro_costo_por_tipo(
    tipo_cuenta: str,
    requiere_nit: bool,
    requiere_centro_costo: bool,
) -> None:
    if tipo_cuenta != TipoCuentaChoices.MAYOR:
        return
    if requiere_nit:
        raise PlanDeCuentasDatosInvalidosError(
            "Las cuentas de tipo Mayor no pueden requerir NIT.",
            field="requiere_nit",
        )
    if requiere_centro_costo:
        raise PlanDeCuentasDatosInvalidosError(
            "Las cuentas de tipo Mayor no pueden requerir centro de costo.",
            field="requiere_centro_costo",
        )


def _validar_tipo_cuenta_por_nivel(cuenta_contable: str, tipo_cuenta: str) -> None:
    """Hasta cuenta (4 dígitos) el tipo debe ser Mayor.

    Subcuenta (6) y auxiliar (8+): Mayor o Detalle según elección del usuario.
    """
    if len(cuenta_contable) not in _NIVELES_TIPO_MAYOR_OBLIGATORIO:
        return
    if tipo_cuenta == TipoCuentaChoices.MAYOR:
        return
    raise PlanDeCuentasDatosInvalidosError(
        (
            "Las cuentas de clase (1 dígito), grupo (2 dígitos) y cuenta "
            "(4 dígitos) deben ser de tipo Mayor; no admiten movimientos."
        ),
        field="tipo_cuenta",
    )


def _validar_codigo_cuenta(codigo: str) -> None:
    if not codigo or not str(codigo).isdigit():
        raise PlanDeCuentasDatosInvalidosError(
            "La cuenta contable solo puede tener números (sin letras ni símbolos)."
        )

    longitud = len(codigo)
    if longitud == 1:
        if codigo not in _CLASES_VALIDAS:
            raise PlanDeCuentasDatosInvalidosError(
                (
                    "Para crear una cuenta de clase, ingrese un solo dígito "
                    "entre 1 y 9."
                )
            )
        return

    if longitud < 2 or longitud % 2 != 0:
        raise PlanDeCuentasDatosInvalidosError(
            (
                "El número de la cuenta no tiene un formato válido. "
                "Use 1 dígito para clase o agregue niveles de 2 en 2 "
                "(ejemplo: 11, 1105, 110505, 11050501)."
            )
        )


def _validar_tipo_y_naturaleza(tipo_cuenta: str, naturaleza: str) -> None:
    tipos_validos = {c.value for c in TipoCuentaChoices}
    naturalezas_validas = {c.value for c in NaturalezaChoices}

    if tipo_cuenta not in tipos_validos:
        raise PlanDeCuentasDatosInvalidosError(
            "El tipo de cuenta no es válido. Use M (Mayor) o D (Detalle).",
            field="tipo_cuenta",
        )

    if naturaleza not in naturalezas_validas:
        raise PlanDeCuentasDatosInvalidosError(
            "La naturaleza no es válida. Use D (Débito) o C (Crédito).",
            field="naturaleza",
        )


def _fila_desglose_centro_costo_movimiento(
    fila: dict[str, Any],
) -> dict[str, Any] | None:
    saldo = (fila["debitos"] or Decimal("0")) - (fila["creditos"] or Decimal("0"))
    if saldo == 0:
        return None
    centro_id = fila["centro_costo_id"]
    descripcion = fila["centro_costo__descripcion"]
    if centro_id is None:
        descripcion = descripcion or "Sin centro de costo"
    else:
        descripcion = descripcion or f"Centro {centro_id}"
    return {
        "centro_costo_id": centro_id,
        "descripcion": descripcion,
        "saldo": saldo,
    }


def _validar_longitudes(cuenta_contable: str, descripcion: str) -> None:
    if len(cuenta_contable) > 30:
        raise PlanDeCuentasDatosInvalidosError(
            "La cuenta contable no puede superar los 30 caracteres."
        )
    if len(descripcion) > 250:
        raise PlanDeCuentasDatosInvalidosError(
            "La descripción no puede superar los 250 caracteres.",
            field="descripcion",
        )


def _validar_campos_requeridos(data: dict) -> None:
    requeridos = [
        "cuenta_contable",
        "descripcion",
        "tipo_cuenta",
        "naturaleza",
        "requiere_nit",
        "requiere_centro_costo",
    ]
    for campo in requeridos:
        if campo not in data or data[campo] in (None, ""):
            raise PlanDeCuentasDatosRequeridosError(campo)


def _validar_campos_requeridos_update(data: dict) -> None:
    _validar_campos_requeridos(data)


def _validar_modificacion_cuenta_mayor(
    cuenta: PlanDeCuentas,
    cambios: dict[str, Any],
) -> None:
    """
    En cuenta mayor solo se permite cambiar la descripción (nombre).
    """
    if cuenta.tipo_cuenta != TipoCuentaChoices.MAYOR:
        return

    cuenta_contable = str(cambios["cuenta_contable"])
    tipo_cuenta = str(cambios["tipo_cuenta"])
    naturaleza = str(cambios["naturaleza"])
    requiere_nit = bool(cambios["requiere_nit"])
    requiere_centro_costo = bool(cambios["requiere_centro_costo"])
    cuenta_padre = cambios.get("cuenta_padre")
    activo = cambios.get("activo")

    if cuenta_contable != cuenta.cuenta_contable:
        raise PlanDeCuentasDatosInvalidosError(
            "No se puede modificar el código de una cuenta mayor.",
            field="cuenta_contable",
        )
    if tipo_cuenta != cuenta.tipo_cuenta:
        raise PlanDeCuentasDatosInvalidosError(
            "No se puede modificar el tipo de una cuenta mayor.",
            field="tipo_cuenta",
        )
    if naturaleza != cuenta.naturaleza:
        raise PlanDeCuentasDatosInvalidosError(
            "No se puede modificar la naturaleza de una cuenta mayor.",
            field="naturaleza",
        )
    if requiere_nit != cuenta.requiere_nit:
        raise PlanDeCuentasDatosInvalidosError(
            "No se puede modificar «requiere NIT» en una cuenta mayor.",
            field="requiere_nit",
        )
    if requiere_centro_costo != cuenta.requiere_centro_costo:
        raise PlanDeCuentasDatosInvalidosError(
            "No se puede modificar «requiere centro de costo» en una cuenta mayor.",
            field="requiere_centro_costo",
        )
    padre_nuevo_id = cuenta_padre.id if cuenta_padre else None
    if padre_nuevo_id != cuenta.cuenta_padre_id:
        raise PlanDeCuentasDatosInvalidosError(
            "No se puede modificar la cuenta padre de una cuenta mayor.",
            field="cuenta_padre",
        )
    if activo is not None and bool(activo) != cuenta.activo:
        raise PlanDeCuentasDatosInvalidosError(
            "No se puede modificar el estado activo de una cuenta mayor.",
            field="activo",
        )


def _validar_restricciones_modificar_detalle(
    cuenta: PlanDeCuentas,
    payload: dict,
    valores: dict[str, str],
) -> None:
    nueva_cuenta_contable = valores["cuenta_contable"]
    nuevo_tipo = valores["tipo_cuenta"]
    nueva_naturaleza = valores["naturaleza"]
    tiene_hijas = cuenta.cuentas_hijas.exists()
    tiene_movimientos = _tiene_movimientos_asociados(cuenta)

    if nueva_cuenta_contable != cuenta.cuenta_contable and tiene_hijas:
        raise PlanDeCuentasDatosInvalidosError(
            "No se puede cambiar el código porque la cuenta tiene cuentas hijas.",
            field="cuenta_contable",
        )

    if (
        PlanDeCuentas.objects.exclude(pk=cuenta.pk)
        .filter(cuenta_contable=nueva_cuenta_contable)
        .exists()
    ):
        raise PlanDeCuentasCuentaExistenteError()

    if tiene_hijas and nuevo_tipo == TipoCuentaChoices.DETALLE:
        raise PlanDeCuentasDatosInvalidosError(
            "No se puede tener una cuenta de tipo Detalle si tiene subcuentas.",
            field="tipo_cuenta",
        )

    if nuevo_tipo != cuenta.tipo_cuenta:
        if (
            cuenta.tipo_cuenta == TipoCuentaChoices.MAYOR
            and nuevo_tipo == TipoCuentaChoices.DETALLE
            and tiene_hijas
        ):
            raise PlanDeCuentasDatosInvalidosError(
                "No se puede tener una cuenta de tipo Detalle si tiene subcuentas.",
                field="tipo_cuenta",
            )
        if (
            cuenta.tipo_cuenta == TipoCuentaChoices.DETALLE
            and nuevo_tipo == TipoCuentaChoices.MAYOR
            and tiene_movimientos
        ):
            raise PlanDeCuentasEnUsoError()

    if payload["requiere_nit"] != cuenta.requiere_nit and tiene_movimientos:
        raise PlanDeCuentasEnUsoError()

    if (
        payload["requiere_centro_costo"] != cuenta.requiere_centro_costo
        and tiene_movimientos
    ):
        raise PlanDeCuentasEnUsoError()

    if nueva_naturaleza != cuenta.naturaleza and tiene_movimientos:
        raise PlanDeCuentasDatosInvalidosError(
            "No se puede cambiar la naturaleza porque la cuenta tiene movimientos.",
            field="naturaleza",
        )


def _modificar_cuenta_mayor_desde_payload(
    cuenta: PlanDeCuentas,
    payload: dict,
) -> PlanDeCuentas | None:
    if cuenta.tipo_cuenta != TipoCuentaChoices.MAYOR:
        return None
    nueva_cuenta_contable = str(payload["cuenta_contable"]).strip()
    nueva_descripcion = str(payload["descripcion"]).strip()
    nuevo_tipo = str(payload["tipo_cuenta"]).strip().upper()
    nueva_naturaleza = str(payload["naturaleza"]).strip().upper()
    _validar_longitudes(nueva_cuenta_contable, nueva_descripcion)
    activo_payload = payload.get("activo")
    _validar_modificacion_cuenta_mayor(
        cuenta,
        {
            "cuenta_contable": nueva_cuenta_contable,
            "tipo_cuenta": nuevo_tipo,
            "naturaleza": nueva_naturaleza,
            "requiere_nit": bool(payload["requiere_nit"]),
            "requiere_centro_costo": bool(payload["requiere_centro_costo"]),
            "cuenta_padre": payload.get("cuenta_padre"),
            "activo": activo_payload if "activo" in payload else None,
        },
    )
    if nueva_descripcion != cuenta.descripcion:
        cuenta.descripcion = nueva_descripcion
        cuenta.save(update_fields=["descripcion", "updated_at"])
    return cuenta


def _codigo_cuenta_padre_esperado(cuenta_contable: str) -> str | None:
    if len(cuenta_contable) == 1:
        return None
    if len(cuenta_contable) == 2:
        return cuenta_contable[:1]
    return cuenta_contable[:-2]


def _resolver_cuenta_padre(
    cuenta_contable: str,
    cuenta_padre_enviada: PlanDeCuentas | None = None,
    *,
    es_modificacion: bool = False,
) -> PlanDeCuentas | None:
    codigo_padre = _codigo_cuenta_padre_esperado(cuenta_contable)
    if codigo_padre is None:
        return None

    accion = "modificando" if es_modificacion else "creando"

    if cuenta_padre_enviada is not None:
        if cuenta_padre_enviada.cuenta_contable != codigo_padre:
            raise PlanDeCuentasDatosInvalidosError(
                (
                    "La cuenta padre seleccionada no corresponde al nivel de la "
                    f"cuenta que estás {accion}. Debe iniciar con {codigo_padre}."
                ),
                field="cuenta_padre_id",
            )
        return cuenta_padre_enviada

    cuenta_padre = PlanDeCuentas.objects.filter(cuenta_contable=codigo_padre).first()
    if cuenta_padre is None:
        raise PlanDeCuentasDatosInvalidosError(
            (
                f"Debe existir la cuenta padre {codigo_padre} antes de crear "
                f"la cuenta {cuenta_contable}."
            ),
            field="cuenta_padre_id",
        )
    return cuenta_padre


def _validar_reglas_jerarquia(
    cuenta_contable: str,
    cuenta_padre: PlanDeCuentas | None,
    *,
    es_modificacion: bool = False,
) -> None:
    accion = "modificando" if es_modificacion else "creando"
    codigo_padre_esperado = _codigo_cuenta_padre_esperado(cuenta_contable)
    if codigo_padre_esperado is None:
        if cuenta_padre is not None:
            raise PlanDeCuentasDatosInvalidosError(
                "Las cuentas de clase (1 dígito) no deben tener cuenta padre.",
                field="cuenta_padre_id",
            )
        return

    if cuenta_padre is None:
        raise PlanDeCuentasDatosInvalidosError(
            "Debe seleccionar una cuenta padre para este nivel.",
            field="cuenta_padre_id",
        )

    codigo_padre_recibido = cuenta_padre.cuenta_contable
    if codigo_padre_esperado != codigo_padre_recibido:
        raise PlanDeCuentasDatosInvalidosError(
            (
                "La cuenta padre seleccionada no corresponde al nivel de la "
                f"cuenta que estás {accion}. Debe iniciar con {codigo_padre_esperado}."
            ),
            field="cuenta_padre_id",
        )

    if cuenta_padre.tipo_cuenta == TipoCuentaChoices.DETALLE:
        raise PlanDeCuentasDatosInvalidosError(
            (
                "La cuenta padre es de tipo detalle y no permite cuentas hijas."
                if not es_modificacion
                else (
                    "La cuenta padre es de tipo detalle y no es válida para "
                    "esta cuenta."
                )
            ),
            field="cuenta_padre_id",
        )
    if not cuenta_padre.activo:
        raise PlanDeCuentasDatosInvalidosError(
            (
                "La cuenta padre está inactiva y no permite modificar esta cuenta."
                if es_modificacion
                else (
                    "La cuenta padre está inactiva y no permite crear " "cuentas hijas."
                )
            ),
            field="cuenta_padre_id",
        )


def _trasladar_movimientos_a_hija(
    cuenta_padre: PlanDeCuentas,
    nueva_cuenta_hija: PlanDeCuentas,
) -> None:
    """Si el padre tiene movimientos asociados por FK, se trasladan a la nueva hija.

    Se hace de forma genérica para cualquier modelo que referencie PlanDeCuentas.
    """
    for relacion in PlanDeCuentas._meta.related_objects:
        modelo_relacionado = relacion.related_model
        if modelo_relacionado is PlanDeCuentas:
            continue

        manager_name = relacion.get_accessor_name()
        manager = getattr(cuenta_padre, manager_name, None)
        if manager is None:
            continue

        nombre_fk = relacion.field.name
        manager.all().update(**{nombre_fk: nueva_cuenta_hija})


def _tiene_movimientos_asociados(cuenta: PlanDeCuentas) -> bool:
    for relacion in PlanDeCuentas._meta.related_objects:
        if relacion.related_model is PlanDeCuentas:
            continue
        manager_name = relacion.get_accessor_name()
        manager = getattr(cuenta, manager_name, None)
        if manager is None:
            continue
        if manager.exists():
            return True
    return False


def _postorden_subarbol(cuenta: PlanDeCuentas) -> list[PlanDeCuentas]:
    """
    Hijas primero, cuenta raíz al final (orden seguro para FK RESTRICT).
    """
    orden: list[PlanDeCuentas] = []
    for hija in cuenta.cuentas_hijas.all():
        orden.extend(_postorden_subarbol(hija))
    orden.append(cuenta)
    return orden


def _obtener_ids_antecesores(cuenta: PlanDeCuentas) -> set[int]:
    ids: set[int] = set()
    padre_id = cuenta.cuenta_padre_id
    while padre_id:
        ids.add(padre_id)
        padre_id = (
            PlanDeCuentas.objects.filter(pk=padre_id)
            .values_list("cuenta_padre_id", flat=True)
            .first()
        )
    return ids


def _obtener_ids_antecesores_desde_mapa(
    cuenta_id: int,
    padre_por_id: dict[int, int | None],
) -> set[int]:
    ids: set[int] = set()
    padre_id = padre_por_id.get(cuenta_id)
    while padre_id:
        ids.add(padre_id)
        padre_id = padre_por_id.get(padre_id)
    return ids


def _obtener_ids_cuentas_referenciadas() -> set[int]:
    """
    Una consulta por modelo relacionado (evita exists() por cada cuenta PUC).
    """
    ids: set[int] = set()
    for relacion in PlanDeCuentas._meta.related_objects:
        if relacion.related_model is PlanDeCuentas:
            continue
        field = relacion.field
        if getattr(field, "many_to_many", False):
            continue
        model = relacion.related_model
        fk_name = field.name
        valores = model.objects.values_list(fk_name, flat=True).distinct()
        ids.update(valor for valor in valores if valor is not None)
    return ids


def _obtener_cuentas_protegidas() -> set[int]:
    """
    Cuentas en uso y sus antecesores (no se eliminan en borrado masivo).
    """
    referenciadas = _obtener_ids_cuentas_referenciadas()
    if not referenciadas:
        return set()

    padre_por_id = dict(PlanDeCuentas.objects.values_list("id", "cuenta_padre_id"))
    protegidos: set[int] = set(referenciadas)
    for cuenta_id in referenciadas:
        protegidos |= _obtener_ids_antecesores_desde_mapa(cuenta_id, padre_por_id)
    return protegidos


def _eliminar_cuentas_hoja_en_lote(protegidos: set[int]) -> int:
    """
    Elimina por rondas de hojas con DELETE en lote (profundidad del árbol).
    """
    filas = list(
        PlanDeCuentas.objects.exclude(id__in=protegidos).values_list(
            "id",
            "cuenta_padre_id",
        )
    )
    ids_restantes = {fila[0] for fila in filas}
    if not ids_restantes:
        return 0

    padre_por_id = {fila[0]: fila[1] for fila in filas}
    hijos_por_padre: dict[int, int] = defaultdict(int)
    for cuenta_id in ids_restantes:
        padre_id = padre_por_id.get(cuenta_id)
        if padre_id is not None and padre_id in ids_restantes:
            hijos_por_padre[padre_id] += 1

    eliminados = 0
    while ids_restantes:
        hojas = [cid for cid in ids_restantes if hijos_por_padre.get(cid, 0) == 0]
        if not hojas:
            break
        PlanDeCuentas.objects.filter(id__in=hojas).delete()
        eliminados += len(hojas)
        for cuenta_id in hojas:
            ids_restantes.discard(cuenta_id)
            padre_id = padre_por_id.get(cuenta_id)
            if padre_id is not None and padre_id in ids_restantes:
                hijos_por_padre[padre_id] -= 1
    return eliminados


def _validar_y_obtener_cuentas_a_eliminar(
    cuenta: PlanDeCuentas,
    remover_cuentas_hijas: bool,
) -> list[PlanDeCuentas]:
    if _tiene_movimientos_asociados(cuenta):
        raise PlanDeCuentasEnUsoError()

    if not remover_cuentas_hijas:
        if cuenta.cuentas_hijas.exists():
            raise PlanDeCuentasDatosInvalidosError(
                (
                    "No se puede eliminar la cuenta porque tiene "
                    "cuentas hijas asociadas."
                ),
                field="cuenta_contable",
            )
        return [cuenta]

    cuentas_a_eliminar = _postorden_subarbol(cuenta)
    for cuenta_dependiente in cuentas_a_eliminar:
        if cuenta_dependiente.pk == cuenta.pk:
            continue
        if (
            cuenta_dependiente.tipo_cuenta == TipoCuentaChoices.DETALLE
            and _tiene_movimientos_asociados(cuenta_dependiente)
        ):
            raise PlanDeCuentasEnUsoError()
    return cuentas_a_eliminar


def _validar_permiso_ver(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.view_plandecuentas"):
        raise PlanDeCuentasPermissionError(action="ver")


class PlanDeCuentasService:
    @staticmethod
    def validar_permiso_ver(user: AbstractUser | None) -> None:
        _validar_permiso_ver(user)

    @staticmethod
    def _resolver_periodo_saldo_mas_reciente(
        *,
        cuenta_ids: list[int] | None = None,
    ) -> tuple[int, int] | None:
        """Último período operativo (meses 1–12) con filas en ``SaldoContable``.

        El mes 13 es cierre contable: no debe ganar por ``order_by(-mes)``
        sobre julio u otro mes operativo (dejaría saldos en 0 en plan de cuentas).

        Si se pasan ``cuenta_ids``, el período se resuelve solo sobre esas
        cuentas (evita tomar un mes global vacío para la cuenta consultada).
        Solo si no hay filas en 1–12 se usa el mes 13.
        """
        qs = SaldoContable.objects.all()
        if cuenta_ids is not None:
            if not cuenta_ids:
                return None
            qs = qs.filter(cuenta_contable_id__in=cuenta_ids)

        periodo = (
            qs.exclude(mes=MES_CIERRE_CONTABLE)
            .order_by("-anio", "-mes")
            .values("anio", "mes")
            .first()
        )
        if not periodo:
            periodo = qs.order_by("-anio", "-mes").values("anio", "mes").first()
        if not periodo:
            return None
        return periodo["anio"], periodo["mes"]

    @staticmethod
    def _ids_cuentas_detalle_para_saldo(cuenta: PlanDeCuentas) -> list[int]:
        if cuenta.tipo_cuenta == TipoCuentaChoices.DETALLE:
            return [cuenta.id]
        return list(
            PlanDeCuentas.objects.filter(
                tipo_cuenta=TipoCuentaChoices.DETALLE,
                cuenta_contable__startswith=cuenta.cuenta_contable,
            ).values_list("id", flat=True)
        )

    @staticmethod
    def _saldo_desde_movimientos(cuenta_ids: list[int]) -> Decimal:
        """
        Saldo = débitos − créditos de movimientos CT vigentes (criterio informe).
        """
        from django.db.models import Case, DecimalField, Value, When

        from ewoa.contabilidad.models.documento_ct_item import (
            DebitoCreditoChoices,
            DocumentoCtItem,
        )
        from ewoa.contabilidad.utils.movimiento_contable import (
            filtro_q_movimientos_vigentes,
        )

        if not cuenta_ids:
            return Decimal("0")

        dc_field = DecimalField(max_digits=21, decimal_places=6)
        zero = Value(Decimal("0"), output_field=dc_field)
        agregado = DocumentoCtItem.objects.filter(
            filtro_q_movimientos_vigentes(),
            cuenta_contable_id__in=cuenta_ids,
        ).aggregate(
            debitos=Sum(
                Case(
                    When(
                        debito_credito=DebitoCreditoChoices.DEBITO,
                        then=F("valor_movimiento"),
                    ),
                    default=zero,
                    output_field=dc_field,
                )
            ),
            creditos=Sum(
                Case(
                    When(
                        debito_credito=DebitoCreditoChoices.CREDITO,
                        then=F("valor_movimiento"),
                    ),
                    default=zero,
                    output_field=dc_field,
                )
            ),
        )
        debitos = agregado["debitos"] or Decimal("0")
        creditos = agregado["creditos"] or Decimal("0")
        return debitos - creditos

    @staticmethod
    def _requiere_desglose_centro_costo(cuenta_ids: list[int]) -> bool:
        if not cuenta_ids:
            return False
        return PlanDeCuentas.objects.filter(
            id__in=cuenta_ids,
            requiere_centro_costo=True,
        ).exists()

    @staticmethod
    def _desglose_saldo_por_centro_costo_movimientos(
        cuenta_ids: list[int],
    ) -> list[dict[str, Any]]:
        from django.db.models import Case, DecimalField, Value, When

        from ewoa.contabilidad.models.documento_ct_item import (
            DebitoCreditoChoices,
            DocumentoCtItem,
        )
        from ewoa.contabilidad.utils.movimiento_contable import (
            filtro_q_movimientos_vigentes,
        )

        if not cuenta_ids:
            return []

        dc_field = DecimalField(max_digits=21, decimal_places=6)
        zero = Value(Decimal("0"), output_field=dc_field)
        filas = (
            DocumentoCtItem.objects.filter(
                filtro_q_movimientos_vigentes(),
                cuenta_contable_id__in=cuenta_ids,
            )
            .values("centro_costo_id", "centro_costo__descripcion")
            .annotate(
                debitos=Sum(
                    Case(
                        When(
                            debito_credito=DebitoCreditoChoices.DEBITO,
                            then=F("valor_movimiento"),
                        ),
                        default=zero,
                        output_field=dc_field,
                    )
                ),
                creditos=Sum(
                    Case(
                        When(
                            debito_credito=DebitoCreditoChoices.CREDITO,
                            then=F("valor_movimiento"),
                        ),
                        default=zero,
                        output_field=dc_field,
                    )
                ),
            )
            .order_by("centro_costo__descripcion")
        )

        desglose: list[dict[str, Any]] = []
        for fila in filas:
            item = _fila_desglose_centro_costo_movimiento(fila)
            if item is not None:
                desglose.append(item)
        return desglose

    @staticmethod
    def _desglose_saldo_por_centro_costo(
        cuenta_ids: list[int],
        anio: int | None,
        mes: int | None,
    ) -> list[dict[str, Any]]:
        if anio is None or mes is None:
            return PlanDeCuentasService._desglose_saldo_por_centro_costo_movimientos(
                cuenta_ids
            )

        filas = (
            SaldoContable.objects.filter(
                anio=anio,
                mes=mes,
                cuenta_contable_id__in=cuenta_ids,
            )
            .values("centro_costo_id", "centro_costo__descripcion")
            .annotate(
                saldo=Sum(
                    F("saldo_anterior") + F("total_debitos") - F("total_creditos")
                )
            )
            .order_by("centro_costo__descripcion")
        )

        desglose: list[dict[str, Any]] = []
        for fila in filas:
            saldo = fila["saldo"] or Decimal("0")
            if saldo == 0:
                continue
            centro_id = fila["centro_costo_id"]
            descripcion = fila["centro_costo__descripcion"]
            if centro_id is None:
                descripcion = descripcion or "Sin centro de costo"
            else:
                descripcion = descripcion or f"Centro {centro_id}"
            desglose.append(
                {
                    "centro_costo_id": centro_id,
                    "descripcion": descripcion,
                    "saldo": saldo,
                }
            )
        return desglose

    @staticmethod
    def _completar_saldo_total_con_desglose(
        cuenta_ids: list[int],
        resultado: dict[str, Any],
        *,
        desglose_desde_movimientos: bool = False,
    ) -> dict[str, Any]:
        if not PlanDeCuentasService._requiere_desglose_centro_costo(cuenta_ids):
            return resultado
        if desglose_desde_movimientos:
            desglose = (
                PlanDeCuentasService._desglose_saldo_por_centro_costo_movimientos(
                    cuenta_ids
                )
            )
        else:
            desglose = PlanDeCuentasService._desglose_saldo_por_centro_costo(
                cuenta_ids,
                resultado.get("anio"),
                resultado.get("mes"),
            )
        resultado["desglose_centros_costo"] = desglose
        return resultado

    @staticmethod
    def obtener_saldo_total(
        user: AbstractUser | None,
        cuenta: PlanDeCuentas,
    ) -> dict[str, Any]:
        """Saldo acumulado del último período de la cuenta (suma descendientes si es
        Mayor).

        Si no hay ``SaldoContable`` para la cuenta, calcula desde movimientos CT
        vigentes (alineado con el informe de saldos por fecha).
        """
        _validar_permiso_ver(user)

        cuenta_ids = PlanDeCuentasService._ids_cuentas_detalle_para_saldo(cuenta)
        if not cuenta_ids:
            return PlanDeCuentasService._completar_saldo_total_con_desglose(
                cuenta_ids,
                {
                    "cuenta_id": cuenta.id,
                    "cuenta_contable": cuenta.cuenta_contable,
                    "anio": None,
                    "mes": None,
                    "saldo_total": Decimal("0"),
                },
            )

        periodo = PlanDeCuentasService._resolver_periodo_saldo_mas_reciente(
            cuenta_ids=cuenta_ids
        )
        if periodo is None:
            saldo_movimientos = PlanDeCuentasService._saldo_desde_movimientos(
                cuenta_ids
            )
            return PlanDeCuentasService._completar_saldo_total_con_desglose(
                cuenta_ids,
                {
                    "cuenta_id": cuenta.id,
                    "cuenta_contable": cuenta.cuenta_contable,
                    "anio": None,
                    "mes": None,
                    "saldo_total": saldo_movimientos,
                },
                desglose_desde_movimientos=True,
            )

        anio, mes = periodo
        agregado = SaldoContable.objects.filter(
            anio=anio,
            mes=mes,
            cuenta_contable_id__in=cuenta_ids,
        ).aggregate(
            total=Sum(F("saldo_anterior") + F("total_debitos") - F("total_creditos"))
        )
        saldo_total = agregado["total"] or Decimal("0")

        # Si la tabla de saldos quedó en 0 pero hay movimiento CT, preferir
        # el cálculo desde asientos (mismo criterio del informe).
        if saldo_total == 0:
            saldo_movimientos = PlanDeCuentasService._saldo_desde_movimientos(
                cuenta_ids
            )
            if saldo_movimientos != 0:
                return PlanDeCuentasService._completar_saldo_total_con_desglose(
                    cuenta_ids,
                    {
                        "cuenta_id": cuenta.id,
                        "cuenta_contable": cuenta.cuenta_contable,
                        "anio": anio,
                        "mes": mes,
                        "saldo_total": saldo_movimientos,
                    },
                    desglose_desde_movimientos=True,
                )

        return PlanDeCuentasService._completar_saldo_total_con_desglose(
            cuenta_ids,
            {
                "cuenta_id": cuenta.id,
                "cuenta_contable": cuenta.cuenta_contable,
                "anio": anio,
                "mes": mes,
                "saldo_total": saldo_total,
            },
        )

    @staticmethod
    def obtener_cuenta_detalle_activa(cuenta_id: int) -> PlanDeCuentas:
        """
        Obtiene una cuenta activa de tipo detalle o lanza el error correspondiente.
        """
        cuenta = PlanDeCuentas.objects.filter(pk=cuenta_id).first()
        if cuenta is None:
            raise PlanDeCuentasNoEncontradaError()
        if not cuenta.activo:
            raise PlanDeCuentasInactivaError()
        if not cuenta.es_tipo_detalle:
            raise PlanDeCuentasTipoMovimientoRequeridaError()
        return cuenta

    @staticmethod
    def resolver_cuenta_detalle_activa(cuenta_id: Any) -> PlanDeCuentas:
        """
        Convierte el identificador recibido y delega en obtener_cuenta_detalle_activa.
        """
        try:
            pk = int(cuenta_id)
        except (TypeError, ValueError) as exc:
            raise PlanDeCuentasNoEncontradaError() from exc
        return PlanDeCuentasService.obtener_cuenta_detalle_activa(pk)

    @staticmethod
    @transaction.atomic
    def adicionar(
        user: AbstractUser | None,
        payload: dict,
        *,
        validar_permiso: bool = True,
        invalidar_cache: bool = True,
    ) -> PlanDeCuentas:
        if validar_permiso and (
            user is None or not user.has_perm("contabilidad.add_plandecuentas")
        ):
            raise PlanDeCuentasPermissionError(action="adicionar")

        _validar_campos_requeridos(payload)

        cuenta_contable = str(payload["cuenta_contable"]).strip()
        descripcion = str(payload["descripcion"]).strip()
        _validar_longitudes(cuenta_contable, descripcion)
        _validar_codigo_cuenta(cuenta_contable)
        tipo_cuenta = str(payload["tipo_cuenta"]).strip().upper()
        naturaleza = str(payload["naturaleza"]).strip().upper()
        _validar_tipo_y_naturaleza(tipo_cuenta, naturaleza)
        _validar_tipo_cuenta_por_nivel(cuenta_contable, tipo_cuenta)
        _validar_requiere_nit_y_centro_costo_por_tipo(
            tipo_cuenta,
            bool(payload["requiere_nit"]),
            bool(payload["requiere_centro_costo"]),
        )

        if PlanDeCuentas.objects.filter(cuenta_contable=cuenta_contable).exists():
            raise PlanDeCuentasCuentaExistenteError()

        cuenta_padre = payload.get("cuenta_padre")
        if cuenta_padre is None and len(cuenta_contable) > 1:
            cuenta_padre = _resolver_cuenta_padre(cuenta_contable)
        _validar_reglas_jerarquia(cuenta_contable, cuenta_padre)

        cuenta = PlanDeCuentas.objects.create(
            cuenta_contable=cuenta_contable,
            descripcion=descripcion,
            tipo_cuenta=tipo_cuenta,
            naturaleza=naturaleza,
            requiere_nit=bool(payload["requiere_nit"]),
            requiere_centro_costo=bool(payload["requiere_centro_costo"]),
            cuenta_padre=cuenta_padre,
            activo=True,
        )

        if cuenta_padre is not None:
            _trasladar_movimientos_a_hija(
                cuenta_padre=cuenta_padre, nueva_cuenta_hija=cuenta
            )

        if invalidar_cache:
            if user is not None:
                row = PlanDeCuentasSerializer(cuenta).data
                parchear_listado_cacheado(user, agregadas=[row])
            else:
                invalidar_cache_plan_cuentas()

        return cuenta

    @staticmethod
    @transaction.atomic
    def modificar(
        user: AbstractUser,
        cuenta: PlanDeCuentas,
        payload: dict,
    ) -> PlanDeCuentas:
        if not user.has_perm("contabilidad.change_plandecuentas"):
            raise PlanDeCuentasPermissionError(action="modificar")

        solicita_activacion = bool(payload.get("activo"))
        if not cuenta.activo and not solicita_activacion:
            raise PlanDeCuentasInactivaError()

        _validar_campos_requeridos_update(payload)

        nueva_cuenta_contable = str(payload["cuenta_contable"]).strip()
        nueva_descripcion = str(payload["descripcion"]).strip()
        nuevo_tipo = str(payload["tipo_cuenta"]).strip().upper()
        nueva_naturaleza = str(payload["naturaleza"]).strip().upper()

        cuenta_mayor = _modificar_cuenta_mayor_desde_payload(cuenta, payload)
        if cuenta_mayor is not None:
            return cuenta_mayor

        _validar_longitudes(nueva_cuenta_contable, nueva_descripcion)
        _validar_codigo_cuenta(nueva_cuenta_contable)
        _validar_tipo_y_naturaleza(nuevo_tipo, nueva_naturaleza)
        nuevo_padre = _resolver_cuenta_padre(
            nueva_cuenta_contable,
            payload.get("cuenta_padre"),
            es_modificacion=True,
        )
        _validar_reglas_jerarquia(
            nueva_cuenta_contable, nuevo_padre, es_modificacion=True
        )
        _validar_tipo_cuenta_por_nivel(nueva_cuenta_contable, nuevo_tipo)
        _validar_requiere_nit_y_centro_costo_por_tipo(
            nuevo_tipo,
            bool(payload["requiere_nit"]),
            bool(payload["requiere_centro_costo"]),
        )

        _validar_restricciones_modificar_detalle(
            cuenta,
            payload,
            {
                "cuenta_contable": nueva_cuenta_contable,
                "tipo_cuenta": nuevo_tipo,
                "naturaleza": nueva_naturaleza,
            },
        )

        cuenta.cuenta_contable = nueva_cuenta_contable
        cuenta.descripcion = nueva_descripcion
        cuenta.tipo_cuenta = nuevo_tipo
        cuenta.naturaleza = nueva_naturaleza
        cuenta.requiere_nit = bool(payload["requiere_nit"])
        cuenta.requiere_centro_costo = bool(payload["requiere_centro_costo"])
        cuenta.cuenta_padre = nuevo_padre
        if "activo" in payload:
            cuenta.activo = bool(payload["activo"])
        cuenta.save()
        row = PlanDeCuentasSerializer(cuenta).data
        parchear_listado_cacheado(user, actualizadas=[row])
        return cuenta

    @staticmethod
    @transaction.atomic
    def eliminar(
        user: AbstractUser,
        cuenta: PlanDeCuentas,
        *,
        remover_cuentas_hijas: bool = False,
    ) -> list[str]:
        if not user.has_perm("contabilidad.delete_plandecuentas"):
            raise PlanDeCuentasPermissionError(action="eliminar")

        cuentas_a_eliminar = _validar_y_obtener_cuentas_a_eliminar(
            cuenta,
            remover_cuentas_hijas,
        )
        codigos_eliminados = [c.cuenta_contable for c in cuentas_a_eliminar]
        ids_eliminados = [c.id for c in cuentas_a_eliminar]

        for cuenta_a_eliminar in cuentas_a_eliminar:
            cuenta_a_eliminar.delete()

        parchear_listado_cacheado(user, ids_eliminados=ids_eliminados)

        return codigos_eliminados

    @staticmethod
    @transaction.atomic
    def eliminar_todas(user: AbstractUser) -> dict[str, int]:
        if not user.has_perm("contabilidad.delete_plandecuentas"):
            raise PlanDeCuentasPermissionError(action="eliminar")

        if not PlanDeCuentas.objects.exists():
            return {"eliminados": 0, "no_eliminados": 0}

        protegidos = _obtener_cuentas_protegidas()
        eliminados = _eliminar_cuentas_hoja_en_lote(protegidos)

        no_eliminados = PlanDeCuentas.objects.count()
        invalidar_cache_plan_cuentas(user=user)
        return {"eliminados": eliminados, "no_eliminados": no_eliminados}

    @staticmethod
    def delete_all(request) -> dict:
        """
        Eliminación masiva (endpoint delete-all del ViewSet).
        """
        resultado = PlanDeCuentasService.eliminar_todas(user=request.user)
        return {
            "message": "Cuentas eliminadas exitosamente",
            "data": resultado,
        }

    @staticmethod
    def _resumen_cuenta_convertir_mayor(cuenta: PlanDeCuentas) -> dict[str, Any]:
        return {"id": cuenta.id, "codigo": cuenta.cuenta_contable}

    @staticmethod
    @transaction.atomic
    def convertir_detalle_a_mayor(
        user: AbstractUser,
        cuenta: PlanDeCuentas,
        descripcion_detalle: str,
    ) -> dict[str, Any]:
        """Convierte una auxiliar (detalle) en mayor + nueva auxiliar ``…01``.

        El mismo ``id`` conserva movimientos y saldos; la nueva mayor agrupa.
        """
        if not user.has_perm("contabilidad.add_plandecuentas") or not user.has_perm(
            "contabilidad.change_plandecuentas"
        ):
            raise PlanDeCuentasPermissionError(action="convertir detalle a mayor")

        descripcion_nueva = (descripcion_detalle or "").strip()
        if not descripcion_nueva:
            raise PlanDeCuentasDatosRequeridosError("descripcion_detalle")

        cuenta = PlanDeCuentas.objects.select_for_update().get(pk=cuenta.pk)

        if cuenta.tipo_cuenta != TipoCuentaChoices.DETALLE:
            raise PlanDeCuentasDatosInvalidosError(
                "Solo se pueden convertir cuentas de tipo Detalle.",
                field="tipo_cuenta",
            )
        if not cuenta.activo:
            raise PlanDeCuentasInactivaError()

        padre_superior = cuenta.cuenta_padre
        if padre_superior is not None and not padre_superior.activo:
            raise PlanDeCuentasDatosInvalidosError(
                "La cuenta padre está inactiva.",
                field="cuenta_padre_id",
            )

        if cuenta.cuentas_hijas.exists():
            raise PlanDeCuentasDatosInvalidosError(
                "No se puede convertir una cuenta detalle que tiene subcuentas.",
                field="cuenta_contable",
            )

        codigo_mayor = cuenta.cuenta_contable
        descripcion_mayor = cuenta.descripcion
        if len(codigo_mayor) > 8:
            raise PlanDeCuentasDatosInvalidosError(
                "Solo se pueden convertir auxiliares de hasta 8 dígitos.",
                field="cuenta_contable",
            )
        _validar_longitudes(codigo_mayor, descripcion_nueva)
        _validar_codigo_cuenta(codigo_mayor)

        codigo_detalle_nuevo = f"{codigo_mayor}01"
        _validar_longitudes(codigo_detalle_nuevo, descripcion_nueva)
        _validar_codigo_cuenta(codigo_detalle_nuevo)

        padre_esperado = _codigo_cuenta_padre_esperado(codigo_detalle_nuevo)
        if padre_esperado != codigo_mayor:
            raise PlanDeCuentasDatosInvalidosError(
                "El código de la cuenta detalle no tiene una jerarquía PUC válida.",
                field="cuenta_contable",
            )

        if PlanDeCuentas.objects.filter(cuenta_contable=codigo_detalle_nuevo).exists():
            raise PlanDeCuentasCuentaExistenteError()

        naturaleza = cuenta.naturaleza
        requiere_nit = cuenta.requiere_nit
        requiere_centro_costo = cuenta.requiere_centro_costo

        cuenta.cuenta_contable = codigo_detalle_nuevo
        cuenta.descripcion = descripcion_nueva
        cuenta.save(update_fields=["cuenta_contable", "descripcion", "updated_at"])

        from django.db import router

        db_alias = router.db_for_write(PlanDeCuentas) or "default"
        try:
            mayor = _plan_cuentas_create_using(
                db_alias,
                cuenta_contable=codigo_mayor,
                descripcion=descripcion_mayor,
                tipo_cuenta=TipoCuentaChoices.MAYOR,
                naturaleza=naturaleza,
                requiere_nit=False,
                requiere_centro_costo=False,
                cuenta_padre=padre_superior,
                activo=True,
            )
        except IntegrityError:
            transaction.set_rollback(True)
            raise PlanDeCuentasCuentaExistenteError() from None

        cuenta.cuenta_padre = mayor
        cuenta.requiere_nit = requiere_nit
        cuenta.requiere_centro_costo = requiere_centro_costo
        cuenta.save(
            update_fields=[
                "cuenta_padre",
                "requiere_nit",
                "requiere_centro_costo",
                "updated_at",
            ]
        )

        invalidar_cache_plan_cuentas()

        return {
            "cuenta_origen": {
                "id": cuenta.id,
                "codigo": codigo_mayor,
                "codigo_detalle_actual": codigo_detalle_nuevo,
            },
            "cuenta_mayor": PlanDeCuentasService._resumen_cuenta_convertir_mayor(mayor),
            "cuenta_detalle": PlanDeCuentasService._resumen_cuenta_convertir_mayor(
                cuenta
            ),
        }
