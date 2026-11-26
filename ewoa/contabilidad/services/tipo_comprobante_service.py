"""
Servicios de negocio — tipos de documento contabilidad.
"""

from __future__ import annotations

from typing import Any

from dateutil.relativedelta import relativedelta
from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Count, IntegerField, Max
from django.db.models.functions import Cast
from django.utils import timezone

from ewoa.contabilidad.errors.errores_tipo_comprobante import (
    TipoComprobanteDatoRequeridoError,
    TipoComprobanteDatosInvalidosError,
    TipoComprobanteEnUsoError,
    TipoComprobanteExistenteError,
    TipoComprobantePermissionError,
)
from ewoa.contabilidad.models.documento_ct import (
    DocumentoCt,
    EstadoEdicionDocumentoCtChoices,
)
from ewoa.contabilidad.models.tipo_comprobante import (
    CLASES_DOCUMENTO_COMPROBANTE_VALIDAS,
    ClaseDocumentoComprobanteChoices,
    TipoComprobante,
)
from ewoa.contabilidad.serializers.tipo_comprobante import TipoComprobanteSerializer
from ewoa.core.utils.plan_modulo import (
    empresa_tiene_modulo_contabilidad,
    empresa_tiene_modulo_contabilidad_para_usuario,
)
from ewoa.core.utils.validators import normalizar_descripcion, validar_codigo
from ewoa.inventory.models.tipo_documento import (
    ModoInterfazContabilidadChoices,
    TipoDocumento,
)

_MAX_CODIGO = 20
_MAX_DESCRIPCION = 250
_MAX_REINTENTOS_CODIGO_AUTO = 10
_TOP_USADOS_SUBMENU_LIMITE_DEFAULT = 3
_TOP_USADOS_SUBMENU_LIMITE_MAX = 10
_TOP_USADOS_SUBMENU_MESES = 2
_CODIGOS_SUBMENU_TRANSACCIONES_DEFAULT = ("NB", "RC")


def _activar_interfaz_contabilidad_en_tipos_inventario() -> int:
    """
    Pone interfaz a contabilidad en todos los tipos INV (plan con módulo CTB).
    """
    modo_ctb = ModoInterfazContabilidadChoices.INTERFAZ_CONTABILIDAD
    return TipoDocumento.objects.filter(
        modo_interfaz_contabilidad=ModoInterfazContabilidadChoices.SIN_INTERFAZ,
    ).update(modo_interfaz_contabilidad=modo_ctb)


def _normalizar_codigo(codigo: str | None) -> str | None:
    if codigo is None:
        return None
    valor = str(codigo).strip()
    if not valor:
        return None
    return valor.upper()


def _validar_longitud_codigo(codigo: str) -> None:
    if len(codigo) > _MAX_CODIGO:
        raise TipoComprobanteDatosInvalidosError(
            "Ancho del código mayor al permitido.",
            field="codigo",
        )


def _validar_longitud_descripcion(descripcion: str) -> None:
    if len(descripcion) > _MAX_DESCRIPCION:
        raise TipoComprobanteDatosInvalidosError(
            "Ancho de la descripción mayor al permitido.",
            field="descripcion",
        )


def _validar_formato_codigo(codigo: str) -> None:
    try:
        validar_codigo(codigo)
    except ValidationError as exc:
        mensaje = exc.messages[0] if exc.messages else str(exc)
        raise TipoComprobanteDatosInvalidosError(mensaje, field="codigo") from exc


def _generar_codigo_automatico() -> str:
    """Siguiente código numérico con padding 3 (001, 002, …).

    Ignora códigos no numéricos.     Debe invocarse dentro de transaction.atomic();
    select_for_update evita     colisiones cuando varios requests crean sin código al
    mismo tiempo.
    """
    qs = TipoComprobante.objects.filter(codigo__regex=r"^\d+$").select_for_update()
    max_numero = qs.aggregate(max_num=Max(Cast("codigo", IntegerField()))).get(
        "max_num"
    )
    if max_numero is None:
        return "001"
    return str(max_numero + 1).zfill(3)


def _codigo_descripcion_libres(
    codigo: str,
    descripcion: str,
    *,
    exclude_id: int | None = None,
) -> bool:
    qs_codigo = TipoComprobante.objects.filter(codigo=codigo)
    qs_descripcion = TipoComprobante.objects.filter(descripcion=descripcion)
    if exclude_id is not None:
        qs_codigo = qs_codigo.exclude(pk=exclude_id)
        qs_descripcion = qs_descripcion.exclude(pk=exclude_id)
    return not qs_codigo.exists() and not qs_descripcion.exists()


def _resolver_codigo_descripcion_vinculo_inventario(
    codigo: str,
    descripcion: str,
    *,
    exclude_id: int | None = None,
) -> tuple[str, str]:
    """Código y descripción únicos para vínculo con inventario.

    Si ya existen (p. ej. hola / hola), asigna HOLA-2 / hola-2, HOLA-3 / hola-3, …
    """
    codigo_base = (_normalizar_codigo(codigo) or str(codigo).strip().upper())[
        :_MAX_CODIGO
    ]
    desc_raw = (
        normalizar_descripcion(str(descripcion).strip()) or str(descripcion).strip()
    )
    descripcion_base = desc_raw[:_MAX_DESCRIPCION]

    if _codigo_descripcion_libres(codigo_base, descripcion_base, exclude_id=exclude_id):
        return codigo_base, descripcion_base

    for numero in range(2, 10_000):
        sufijo = f"-{numero}"
        codigo_candidato = f"{codigo_base}{sufijo}"[:_MAX_CODIGO]
        descripcion_candidata = f"{descripcion_base}{sufijo}"[:_MAX_DESCRIPCION]
        if _codigo_descripcion_libres(
            codigo_candidato,
            descripcion_candidata,
            exclude_id=exclude_id,
        ):
            return codigo_candidato, descripcion_candidata

    raise TipoComprobanteExistenteError(field="codigo")


def _obtener_vinculado_inventario(
    tipo_documento: TipoDocumento,
) -> TipoComprobante | None:
    return TipoComprobante.objects.filter(
        tipo_de_documento_id=tipo_documento.pk
    ).first()


def _obtener_vinculado_cxc() -> TipoComprobante | None:
    """
    Tipo de comprobante activo marcado para recibos de caja CxC.
    """
    return (
        TipoComprobante.objects.filter(
            activo=True,
            cxc_recibo_de_caja=True,
        )
        .order_by("codigo")
        .first()
    )


def _obtener_vinculado_cxp() -> TipoComprobante | None:
    """
    Tipo de comprobante activo marcado para comprobantes de egreso CxP.
    """
    return (
        TipoComprobante.objects.filter(
            activo=True,
            cxp_comprobante_de_egreso=True,
        )
        .order_by("codigo")
        .first()
    )


def _obtener_vinculado_pos_ingreso() -> TipoComprobante | None:
    """
    Tipo de comprobante activo marcado para recibos de ingreso POS.
    """
    return (
        TipoComprobante.objects.filter(
            activo=True,
            pos_recibo_ingreso=True,
        )
        .order_by("codigo")
        .first()
    )


def _obtener_vinculado_pos_egreso() -> TipoComprobante | None:
    """
    Tipo de comprobante activo marcado para recibos de egreso POS.
    """
    return (
        TipoComprobante.objects.filter(
            activo=True,
            pos_recibo_egreso=True,
        )
        .order_by("codigo")
        .first()
    )


def _crear_vinculado_inventario(tipo_documento: TipoDocumento) -> TipoComprobante:
    codigo, descripcion = _resolver_codigo_descripcion_vinculo_inventario(
        tipo_documento.codigo,
        tipo_documento.descripcion,
    )
    _validar_formato_codigo(codigo)
    return TipoComprobante.objects.create(
        codigo=codigo,
        descripcion=descripcion,
        clase_documento=ClaseDocumentoComprobanteChoices.ORIGEN_INVENTARIOS,
        tipo_de_documento=tipo_documento,
        activo=tipo_documento.activo,
    )


def _validar_unicidad(
    codigo: str,
    descripcion: str,
    *,
    exclude_id: int | None = None,
) -> None:
    qs_codigo = TipoComprobante.objects.filter(codigo=codigo)
    qs_descripcion = TipoComprobante.objects.filter(descripcion=descripcion)
    if exclude_id is not None:
        qs_codigo = qs_codigo.exclude(pk=exclude_id)
        qs_descripcion = qs_descripcion.exclude(pk=exclude_id)
    if qs_codigo.exists():
        raise TipoComprobanteExistenteError(field="codigo")
    if qs_descripcion.exists():
        raise TipoComprobanteExistenteError(field="descripcion")


def _procesar_codigo_requerido(payload: dict) -> str:
    if "codigo" not in payload:
        raise TipoComprobanteDatoRequeridoError(field="codigo")
    codigo = _normalizar_codigo(payload.get("codigo"))
    if not codigo:
        raise TipoComprobanteDatoRequeridoError(field="codigo")
    _validar_longitud_codigo(codigo)
    _validar_formato_codigo(codigo)
    return codigo


def _tiene_movimientos_asociados(tipo: TipoComprobante) -> bool:
    """
    True si el tipo tiene documentos contables (ctm_documento); no cuenta consecutivos.
    """
    return tipo.documentos_ct.exists()


def _validar_permiso_ver(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm("contabilidad.view_tipocomprobante"):
        raise TipoComprobantePermissionError(action="ver")


def _procesar_clase_requerida(payload: dict) -> int:
    if "clase" not in payload:
        raise TipoComprobanteDatoRequeridoError(field="clase")
    raw = payload.get("clase")
    if isinstance(raw, bool) or raw in (None, ""):
        raise TipoComprobanteDatoRequeridoError(field="clase")
    try:
        clase = int(raw)
    except (TypeError, ValueError) as exc:
        raise TipoComprobanteDatosInvalidosError(
            "La clase del tipo de documento contabilidad no es válida.",
            field="clase",
        ) from exc
    if clase not in CLASES_DOCUMENTO_COMPROBANTE_VALIDAS:
        raise TipoComprobanteDatosInvalidosError(
            "La clase del tipo de documento contabilidad no es válida.",
            field="clase",
        )
    return clase


def _procesar_tipo_documento_opcional(payload: dict) -> int | None:
    if "tipo_de_documento" not in payload:
        return None
    raw = payload.get("tipo_de_documento")
    if raw in (None, ""):
        return None
    try:
        tipo_id = int(raw)
    except (TypeError, ValueError) as exc:
        raise TipoComprobanteDatosInvalidosError(
            "El tipo de documento de inventario vinculado no es válido.",
            field="tipo_de_documento",
        ) from exc
    if not TipoDocumento.objects.filter(pk=tipo_id).exists():
        raise TipoComprobanteDatosInvalidosError(
            "El tipo de documento de inventario vinculado no existe.",
            field="tipo_de_documento",
        )
    return tipo_id


def _procesar_descripcion_requerida(payload: dict) -> str:
    if "descripcion" not in payload:
        raise TipoComprobanteDatoRequeridoError(field="descripcion")
    descripcion_raw = payload.get("descripcion")
    if descripcion_raw is None or not str(descripcion_raw).strip():
        raise TipoComprobanteDatoRequeridoError(field="descripcion")
    descripcion = normalizar_descripcion(str(descripcion_raw).strip()) or ""
    if not descripcion:
        raise TipoComprobanteDatoRequeridoError(field="descripcion")
    _validar_longitud_descripcion(descripcion)
    return descripcion


def _procesar_codigo_opcional(payload: dict, valor_actual: str) -> str:
    if "codigo" not in payload:
        return valor_actual
    return _procesar_codigo_requerido(payload)


def _procesar_descripcion_opcional(payload: dict, valor_actual: str) -> str:
    if "descripcion" not in payload:
        return valor_actual
    return _procesar_descripcion_requerida(payload)


def _procesar_clase_opcional(payload: dict, valor_actual: int) -> int:
    if "clase" not in payload:
        return valor_actual
    return _procesar_clase_requerida(payload)


class TipoComprobanteService:
    @staticmethod
    def validar_permiso_ver(user: AbstractUser | None) -> None:
        _validar_permiso_ver(user)

    @staticmethod
    @transaction.atomic
    def adicionar(
        user: AbstractUser | None,
        payload: dict,
        *,
        validar_permiso: bool = True,
    ) -> TipoComprobante:
        if validar_permiso and (
            user is None or not user.has_perm("contabilidad.add_tipocomprobante")
        ):
            raise TipoComprobantePermissionError(action="adicionar")

        descripcion = _procesar_descripcion_requerida(payload)
        clase_documento = _procesar_clase_requerida(payload)
        tipo_de_documento_id = _procesar_tipo_documento_opcional(payload)

        codigo_manual = _normalizar_codigo(payload.get("codigo"))
        if codigo_manual is not None:
            _validar_longitud_codigo(codigo_manual)
            _validar_formato_codigo(codigo_manual)

        for intento in range(_MAX_REINTENTOS_CODIGO_AUTO):
            codigo = (
                codigo_manual
                if codigo_manual is not None
                else _generar_codigo_automatico()
            )
            _validar_unicidad(codigo, descripcion)
            try:
                return TipoComprobante.objects.create(
                    codigo=codigo,
                    descripcion=descripcion,
                    clase_documento=clase_documento,
                    tipo_de_documento_id=tipo_de_documento_id,
                    activo=True,
                )
            except IntegrityError:
                if (
                    codigo_manual is not None
                    or intento >= _MAX_REINTENTOS_CODIGO_AUTO - 1
                ):
                    raise TipoComprobanteExistenteError(field="codigo") from None

        raise TipoComprobanteExistenteError(field="codigo")

    @staticmethod
    @transaction.atomic
    def modificar(
        user: AbstractUser,
        tipo: TipoComprobante,
        payload: dict,
        *,
        partial: bool = False,
    ) -> TipoComprobante:
        if not user.has_perm("contabilidad.change_tipocomprobante"):
            raise TipoComprobantePermissionError(action="modificar")

        if partial:
            codigo = _procesar_codigo_opcional(payload, tipo.codigo)
            descripcion = _procesar_descripcion_opcional(payload, tipo.descripcion)
            clase_documento = _procesar_clase_opcional(payload, tipo.clase_documento)
        else:
            codigo = _procesar_codigo_requerido(payload)
            descripcion = _procesar_descripcion_requerida(payload)
            clase_documento = _procesar_clase_requerida(payload)

        _validar_unicidad(codigo, descripcion, exclude_id=tipo.pk)

        tipo.codigo = codigo
        tipo.descripcion = descripcion
        tipo.clase_documento = clase_documento
        if "activo" in payload:
            tipo.activo = payload["activo"]
        tipo.save()
        return tipo

    @staticmethod
    @transaction.atomic
    def eliminar(user: AbstractUser, tipo: TipoComprobante) -> None:
        if not user.has_perm("contabilidad.delete_tipocomprobante"):
            raise TipoComprobantePermissionError(action="eliminar")

        if _tiene_movimientos_asociados(tipo):
            raise TipoComprobanteEnUsoError()

        tipo.delete()

    @staticmethod
    @transaction.atomic
    def eliminar_todos(user: AbstractUser) -> dict[str, int]:
        if not user.has_perm("contabilidad.delete_tipocomprobante"):
            raise TipoComprobantePermissionError(action="eliminar")

        if not TipoComprobante.objects.exists():
            return {"eliminados": 0, "no_eliminados": 0}

        tipos = list(TipoComprobante.objects.all())
        pk_eliminables = [
            tipo.pk for tipo in tipos if not _tiene_movimientos_asociados(tipo)
        ]
        eliminados = 0
        if pk_eliminables:
            _, detalle = TipoComprobante.objects.filter(pk__in=pk_eliminables).delete()
            eliminados = detalle.get(
                TipoComprobante._meta.label,
                len(pk_eliminables),
            )

        no_eliminados = TipoComprobante.objects.count()
        return {"eliminados": eliminados, "no_eliminados": no_eliminados}

    @staticmethod
    @transaction.atomic
    def asegurar_vinculo_desde_tipo_documento(
        user: AbstractUser | None,
        tipo_documento: TipoDocumento,
    ) -> TipoComprobante | None:
        """Garantiza el tipo de documento contabilidad hermano (FK tipo_de_documento).

        Útil si la empresa adquirió Contabilidad después de crear tipos INV.
        """
        return TipoComprobanteService.crear_desde_tipo_documento(
            user=user,
            tipo_documento=tipo_documento,
        )

    @staticmethod
    @transaction.atomic
    def crear_desde_tipo_documento(
        user: AbstractUser | None,
        tipo_documento: TipoDocumento,
    ) -> TipoComprobante | None:
        """Crea el tipo de documento contabilidad vinculado al tipo de documento de
        inventario.

        Clase 150 (origen inventarios) y FK a inp_tipo_documento. Retorna None si la
        empresa no tiene módulo Contabilidad en el plan.
        """
        if not empresa_tiene_modulo_contabilidad_para_usuario(user):
            return None

        existente = _obtener_vinculado_inventario(tipo_documento)
        if existente is not None:
            return existente
        return _crear_vinculado_inventario(tipo_documento)

    @staticmethod
    @transaction.atomic
    def sincronizar_desde_tipo_documento(
        tipo_documento: TipoDocumento,
        user: AbstractUser | None = None,
    ) -> TipoComprobante | None:
        """
        Actualiza código, descripción y activo del vínculo contable.
        """
        if not empresa_tiene_modulo_contabilidad_para_usuario(user):
            return None

        comprobante = _obtener_vinculado_inventario(tipo_documento)
        if comprobante is None:
            return _crear_vinculado_inventario(tipo_documento)

        codigo, descripcion = _resolver_codigo_descripcion_vinculo_inventario(
            tipo_documento.codigo,
            tipo_documento.descripcion,
            exclude_id=comprobante.pk,
        )
        comprobante.codigo = codigo
        comprobante.descripcion = descripcion
        comprobante.activo = tipo_documento.activo
        comprobante.save(
            update_fields=["codigo", "descripcion", "activo", "updated_at"]
        )
        return comprobante

    @staticmethod
    def procesar_eliminacion_vinculo_tipo_documento(
        tipo_documento: TipoDocumento,
    ) -> None:
        """
        Al eliminar un tipo INV: borra el comprobante clase 150 vinculado si no tiene
        documentos contables; si los tiene, solo desvincula (FK en null).
        """
        comprobante = _obtener_vinculado_inventario(tipo_documento)
        if comprobante is None:
            return
        if _tiene_movimientos_asociados(comprobante):
            comprobante.tipo_de_documento = None
            comprobante.save(update_fields=["tipo_de_documento", "updated_at"])
            return
        comprobante.delete()

    @staticmethod
    @transaction.atomic
    def vincular_todos_desde_tipos_documento_inventario(
        empresa_id: int,
    ) -> dict[str, Any]:
        """Crea tipos comprobante clase 150 (FK inventario) para cada TipoDocumento
        existente.

        Se invoca desde admin-back cuando la empresa adquiere o renueva un plan con
        módulo Contabilidad. Requiere contexto de BD tenant (set_current_db_name o
        DATABASE_URL de la empresa).

        Retorna contadores de vínculo y ``centro_costo_default`` (dict anidado con el
        resultado de asegurar el centro de costo 01 en bodega).
        """
        if not empresa_tiene_modulo_contabilidad(empresa_id):
            return {
                "omitido": 1,
                "creados": 0,
                "existentes": 0,
                "total_tipos": 0,
            }

        creados = 0
        existentes = 0
        for tipo_documento in TipoDocumento.objects.all().order_by("pk"):
            if _obtener_vinculado_inventario(tipo_documento) is not None:
                existentes += 1
                continue
            _crear_vinculado_inventario(tipo_documento)
            creados += 1

        tipos_interfaz_ctb = _activar_interfaz_contabilidad_en_tipos_inventario()

        from ewoa.common.services.centro_costo_default_service import (
            anexar_centro_costo_default_a_vincular_contabilidad,
        )

        return anexar_centro_costo_default_a_vincular_contabilidad(
            {
                "omitido": 0,
                "creados": creados,
                "existentes": existentes,
                "total_tipos": creados + existentes,
                "tipos_inv_interfaz_contabilidad_activada": tipos_interfaz_ctb,
            }
        )

    @classmethod
    def obtener_top_usados_submenu(  # pylint: disable=too-many-locals
        cls,
        user: AbstractUser,
        *,
        limite: int | None = None,
    ) -> dict[str, Any]:
        """Top N tipos de comprobante para el submenú Contabilidad → Transacciones.

        Ranking por documentos contables cerrados y no anulados del usuario, últimos 2
        meses. Completa con NB/GB/RC si hay menos resultados.
        """
        cls.validar_permiso_ver(user)
        try:
            n = (
                int(limite)
                if limite not in (None, "")
                else _TOP_USADOS_SUBMENU_LIMITE_DEFAULT
            )
        except (TypeError, ValueError):
            n = _TOP_USADOS_SUBMENU_LIMITE_DEFAULT
        n = max(1, min(n, _TOP_USADOS_SUBMENU_LIMITE_MAX))

        hoy = timezone.localdate()
        fecha_desde = hoy - relativedelta(months=_TOP_USADOS_SUBMENU_MESES)

        ranking = list(
            DocumentoCt.objects.filter(
                usuario=user,
                anulado=False,
                estado_edicion=EstadoEdicionDocumentoCtChoices.CERRADO,
                fecha_texto__gte=fecha_desde.isoformat(),
                fecha_texto__lte=hoy.isoformat(),
                tipo_comprobante__activo=True,
            )
            .values("tipo_comprobante_id")
            .annotate(veces_usado=Count("id"))
            .order_by("-veces_usado", "tipo_comprobante_id")[:n]
        )

        codigos_ordenados: list[str] = []
        veces_por_id: dict[int, int] = {}

        if ranking:
            veces_por_id = {
                int(row["tipo_comprobante_id"]): int(row["veces_usado"])
                for row in ranking
            }
            tipos_ranking = {
                t.id: t
                for t in TipoComprobante.objects.filter(
                    id__in=veces_por_id.keys(),
                    activo=True,
                )
            }
            for row in ranking:
                tipo = tipos_ranking.get(int(row["tipo_comprobante_id"]))
                if tipo is None:
                    continue
                codigo = str(tipo.codigo).strip().upper()
                if codigo and codigo not in codigos_ordenados:
                    codigos_ordenados.append(codigo)

        for codigo_default in _CODIGOS_SUBMENU_TRANSACCIONES_DEFAULT:
            if len(codigos_ordenados) >= n:
                break
            if codigo_default not in codigos_ordenados:
                codigos_ordenados.append(codigo_default)

        codigos_finales = codigos_ordenados[:n]
        tipos_map = {
            str(t.codigo).strip().upper(): t
            for t in TipoComprobante.objects.filter(
                codigo__in=codigos_finales,
                activo=True,
            )
        }

        data: list[dict[str, Any]] = []
        orden = 0
        for codigo in codigos_finales:
            tipo = tipos_map.get(codigo)
            if tipo is None:
                continue
            orden += 1
            payload = TipoComprobanteSerializer(tipo).data
            data.append(
                {
                    "orden": orden,
                    "veces_usado": veces_por_id.get(tipo.id, 0),
                    **payload,
                }
            )

        return {
            "message": "Top tipos de comprobante para submenú",
            "data": data,
        }

    @staticmethod
    def delete_all(request) -> dict:
        """
        Eliminación masiva (endpoint delete-all del ViewSet).
        """
        resultado = TipoComprobanteService.eliminar_todos(user=request.user)
        return {
            "message": "Tipos de documento contabilidad eliminados exitosamente",
            "data": resultado,
        }
