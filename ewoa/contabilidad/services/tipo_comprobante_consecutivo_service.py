"""Servicios de negocio — consecutivos por tipo de comprobante y bodega."""

from __future__ import annotations

from django.contrib.auth.models import AbstractUser
from django.db import IntegrityError, transaction

from ewoa.contabilidad.errors.errores_contabilidad import ContabilidadError
from ewoa.contabilidad.errors.errores_documento_ct import DocumentoCtExistenteError
from ewoa.contabilidad.errors.errores_tipo_comprobante import (
    TipoComprobanteInactivoError,
    TipoComprobanteNoEncontradoError,
)
from ewoa.contabilidad.errors.errores_tipo_comprobante_consecutivo import (
    TipoComprobanteConsecutivoDatoRequeridoError,
    TipoComprobanteConsecutivoDatosInvalidosError,
    TipoComprobanteConsecutivoExistenteError,
    TipoComprobanteConsecutivoNoEncontradoError,
    TipoComprobanteConsecutivoPermissionError,
)
from ewoa.contabilidad.models.tipo_comprobante import TipoComprobante
from ewoa.contabilidad.models.tipo_comprobante_consecutivo import (
    TipoComprobanteConsecutivo,
)
from ewoa.contabilidad.utils.validadores_numericos import INTEGER_MAX, entero_en_rango
from ewoa.inventory.models.bodega import Bodega


def _proximo_libre_segun_documentos(tipo: TipoComprobante, bodega: Bodega) -> int:
    """
    Siguiente número libre según documentos CT ya existentes
    (tipo + prefijo de bodega). Si no hay ninguno, 1.
    """
    from django.db.models import Max

    from ewoa.contabilidad.models.documento_ct import DocumentoCt

    max_existente = DocumentoCt.objects.filter(
        tipo_comprobante_id=tipo.pk,
        prefijo=bodega.prefijo,
    ).aggregate(m=Max("numero_documento"))["m"]
    return int(max_existente or 0) + 1


def _documento_ct_numero_ocupado(
    tipo: TipoComprobante, bodega: Bodega, numero: int
) -> bool:
    from ewoa.contabilidad.models.documento_ct import DocumentoCt

    return DocumentoCt.objects.filter(
        tipo_comprobante_id=tipo.pk,
        prefijo=bodega.prefijo,
        numero_documento=numero,
    ).exists()


def _crear_fila_consecutivo(
    tipo: TipoComprobante, bodega: Bodega, consecutivo: int
) -> TipoComprobanteConsecutivo:
    """create con carrera: IntegrityError lo maneja el caller (reintento)."""
    return TipoComprobanteConsecutivo.objects.create(
        tipo_comprobante=tipo,
        bodega=bodega,
        consecutivo=consecutivo,
    )


def _validar_permiso_ver(user: AbstractUser | None) -> None:
    if user is None or not user.has_perm(
        "contabilidad.view_tipocomprobanteconsecutivo"
    ):
        raise TipoComprobanteConsecutivoPermissionError(action="ver")


def _campo_requerido(payload: dict, campo: str) -> None:
    if campo not in payload or payload[campo] in (None, ""):
        raise TipoComprobanteConsecutivoDatoRequeridoError(field=campo)


def _validar_consecutivo(valor) -> int:
    if valor is None or valor == "":
        raise TipoComprobanteConsecutivoDatoRequeridoError(field="consecutivo")

    if isinstance(valor, bool):
        raise TipoComprobanteConsecutivoDatosInvalidosError()

    if isinstance(valor, float):
        if not valor.is_integer():
            raise TipoComprobanteConsecutivoDatosInvalidosError()
        valor = int(valor)

    if isinstance(valor, str):
        texto = valor.strip()
        if not texto:
            raise TipoComprobanteConsecutivoDatoRequeridoError(field="consecutivo")
        if "." in texto or "," in texto:
            raise TipoComprobanteConsecutivoDatosInvalidosError()
        try:
            numero = int(texto)
        except ValueError as exc:
            raise TipoComprobanteConsecutivoDatosInvalidosError() from exc
    elif isinstance(valor, int):
        numero = valor
    else:
        raise TipoComprobanteConsecutivoDatosInvalidosError()

    if numero < 0:
        raise TipoComprobanteConsecutivoDatosInvalidosError()

    if not entero_en_rango(numero, maximo=INTEGER_MAX):
        raise TipoComprobanteConsecutivoDatosInvalidosError()

    return numero


def _obtener_tipo_comprobante(tipo_id) -> TipoComprobante:
    if tipo_id in (None, ""):
        raise TipoComprobanteConsecutivoDatoRequeridoError(field="tipo_comprobante")
    if isinstance(tipo_id, bool):
        raise TipoComprobanteNoEncontradoError()
    try:
        pk = int(tipo_id)
    except (TypeError, ValueError) as exc:
        raise TipoComprobanteNoEncontradoError() from exc

    tipo = TipoComprobante.objects.filter(pk=pk).first()
    if tipo is None:
        raise TipoComprobanteNoEncontradoError()
    if not tipo.activo:
        raise TipoComprobanteInactivoError()
    return tipo


def _obtener_bodega(bodega_id) -> Bodega:
    if bodega_id in (None, ""):
        raise TipoComprobanteConsecutivoDatoRequeridoError(field="bodega")
    if isinstance(bodega_id, bool):
        raise ContabilidadError(
            code="BOD_003",
            message="Bodega no existe.",
            solution="Verifique la bodega seleccionada.",
            field="bodega",
            status_code=404,
        )
    try:
        pk = int(bodega_id)
    except (TypeError, ValueError) as exc:
        raise ContabilidadError(
            code="BOD_003",
            message="Bodega no existe.",
            solution="Verifique la bodega seleccionada.",
            field="bodega",
            status_code=404,
        ) from exc

    bodega = Bodega.objects.filter(pk=pk).first()
    if bodega is None:
        raise ContabilidadError(
            code="BOD_003",
            message="Bodega no existe.",
            solution="Verifique la bodega seleccionada.",
            field="bodega",
            status_code=404,
        )
    if not bodega.activo:
        raise ContabilidadError(
            code="BOD_007",
            message="Bodega inactiva.",
            solution="Seleccione una bodega activa.",
            field="bodega",
            status_code=400,
        )
    return bodega


class TipoComprobanteConsecutivoService:
    @staticmethod
    @transaction.atomic
    def adicionar(
        user: AbstractUser | None,
        payload: dict,
        *,
        validar_permiso: bool = True,
    ) -> TipoComprobanteConsecutivo:
        if validar_permiso and (
            user is None
            or not user.has_perm("contabilidad.add_tipocomprobanteconsecutivo")
        ):
            raise TipoComprobanteConsecutivoPermissionError(action="adicionar")

        _campo_requerido(payload, "tipo_comprobante")
        _campo_requerido(payload, "bodega")
        _campo_requerido(payload, "consecutivo")

        tipo = _obtener_tipo_comprobante(payload.get("tipo_comprobante"))
        bodega = _obtener_bodega(payload.get("bodega"))
        consecutivo = _validar_consecutivo(payload.get("consecutivo"))

        if TipoComprobanteConsecutivo.objects.filter(
            tipo_comprobante=tipo,
            bodega=bodega,
        ).exists():
            raise TipoComprobanteConsecutivoExistenteError()

        try:
            return TipoComprobanteConsecutivo.objects.create(
                tipo_comprobante=tipo,
                bodega=bodega,
                consecutivo=consecutivo,
            )
        except IntegrityError as exc:
            raise TipoComprobanteConsecutivoExistenteError() from exc

    @staticmethod
    @transaction.atomic
    def modificar(
        user: AbstractUser,
        registro: TipoComprobanteConsecutivo,
        payload: dict,
    ) -> TipoComprobanteConsecutivo:
        if not user.has_perm("contabilidad.change_tipocomprobanteconsecutivo"):
            raise TipoComprobanteConsecutivoPermissionError(action="modificar")

        _campo_requerido(payload, "consecutivo")
        consecutivo = _validar_consecutivo(payload.get("consecutivo"))

        registro.consecutivo = consecutivo
        registro.save(update_fields=["consecutivo", "updated_at"])
        return registro

    @staticmethod
    @transaction.atomic
    def eliminar(
        user: AbstractUser,
        registro: TipoComprobanteConsecutivo,
    ) -> None:
        if not user.has_perm("contabilidad.delete_tipocomprobanteconsecutivo"):
            raise TipoComprobanteConsecutivoPermissionError(action="eliminar")

        registro.delete()

    @staticmethod
    @transaction.atomic
    def eliminar_todos(user: AbstractUser) -> dict[str, int]:
        if not user.has_perm("contabilidad.delete_tipocomprobanteconsecutivo"):
            raise TipoComprobanteConsecutivoPermissionError(action="eliminar")

        if not TipoComprobanteConsecutivo.objects.exists():
            return {"eliminados": 0, "no_eliminados": 0}

        eliminados, _ = TipoComprobanteConsecutivo.objects.all().delete()
        return {"eliminados": eliminados, "no_eliminados": 0}

    @staticmethod
    def delete_all(request) -> dict:
        """Wrapper para DeleteAllMixin: delega dominio y arma respuesta HTTP."""
        resultado = TipoComprobanteConsecutivoService.eliminar_todos(user=request.user)
        return {
            "message": "Consecutivos eliminados exitosamente",
            "data": resultado,
        }

    @staticmethod
    def validar_permiso_ver(user: AbstractUser | None) -> None:
        _validar_permiso_ver(user)

    @staticmethod
    def obtener_siguiente_consecutivo_e_incrementar(
        tipo: TipoComprobante,
        bodega: Bodega,
        numero_solicitado: int | None = None,
    ) -> int:
        """
        Reserva el número de documento y actualiza el consecutivo.

        Debe invocarse dentro de una transacción atómica (usa select_for_update).
        Si numero_solicitado es None, asigna el consecutivo actual y lo incrementa.
        Si dos altas crean la fila a la vez, reintenta tras IntegrityError.
        """
        ultimo_error: IntegrityError | None = None
        for _intento in range(2):
            try:
                # Savepoint: permite reintentar tras IntegrityError dentro de
                # atomic_tenant / transaction.atomic del caller.
                with transaction.atomic():
                    return TipoComprobanteConsecutivoService._reservar_siguiente_consecutivo(
                        tipo, bodega, numero_solicitado
                    )
            except IntegrityError as exc:
                # Carrera: otra tx insertó (tipo, bodega) entre el SELECT y el CREATE.
                ultimo_error = exc
        assert ultimo_error is not None
        raise ultimo_error

    @staticmethod
    def _reservar_siguiente_consecutivo(
        tipo: TipoComprobante,
        bodega: Bodega,
        numero_solicitado: int | None = None,
    ) -> int:
        registro = (
            TipoComprobanteConsecutivo.objects.select_for_update()
            .filter(tipo_comprobante=tipo, bodega=bodega)
            .first()
        )

        if numero_solicitado is not None:
            if _documento_ct_numero_ocupado(tipo, bodega, numero_solicitado):
                raise DocumentoCtExistenteError()
            if registro is None:
                _crear_fila_consecutivo(tipo, bodega, max(numero_solicitado + 1, 1))
            elif numero_solicitado >= registro.consecutivo:
                registro.consecutivo = numero_solicitado + 1
                registro.save(update_fields=["consecutivo", "updated_at"])
            return numero_solicitado

        piso_docs = _proximo_libre_segun_documentos(tipo, bodega)

        if registro is None:
            # Primer número emitido = max(1, docs+1); la tabla guarda el próximo.
            numero = max(1, piso_docs)
            _crear_fila_consecutivo(tipo, bodega, numero + 1)
            return numero

        # Filas legacy con consecutivo=0 se tratan como próximo = 1.
        # Si hay docs por encima de la tabla (desfase), no reutilizar números.
        numero = max(int(registro.consecutivo), 1, piso_docs)
        registro.consecutivo = numero + 1
        registro.save(update_fields=["consecutivo", "updated_at"])
        return numero

    @staticmethod
    def obtener_numero_sugerido(tipo: TipoComprobante, bodega: Bodega) -> int:
        """Peek del siguiente número (no incrementa; informativo para el alta).

        En esta tabla ``consecutivo`` es el próximo a asignar (no el último usado).
        Si no hay fila o está en 0 (legacy), sugiere 1, salvo que ya existan
        documentos CT con ese tipo+prefijo: entonces sugiere max(docs)+1.
        """
        fila = (
            TipoComprobanteConsecutivo.objects.filter(
                tipo_comprobante=tipo, bodega=bodega
            )
            .only("consecutivo")
            .first()
        )
        desde_tabla = max(int(fila.consecutivo), 1) if fila is not None else 1
        desde_docs = _proximo_libre_segun_documentos(tipo, bodega)
        return max(desde_tabla, desde_docs)

    @staticmethod
    def obtener(user: AbstractUser, registro_id: int) -> TipoComprobanteConsecutivo:
        _validar_permiso_ver(user)
        registro = (
            TipoComprobanteConsecutivo.objects.select_related(
                "tipo_comprobante",
                "bodega",
            )
            .filter(pk=registro_id)
            .first()
        )
        if registro is None:
            raise TipoComprobanteConsecutivoNoEncontradoError()
        return registro
