"""Servicio de contratos laborales de nómina."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Mapping

from django.db import IntegrityError
from django.utils.translation import gettext as _

from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.nomina.errors.errores_nomina import (
    NominaContratoActivoError,
    NominaNotFoundError,
    NominaPermissionError,
    NominaRequiredFieldError,
    NominaValidationError,
)
from ewoa.nomina.models import (
    ContratoEmpleado,
    EstadoContratoChoices,
    SueldoEmpleado,
    TipoCotizante,
)
from ewoa.nomina.models.contrato import TipoSalarioChoices
from ewoa.nomina.utils.s3_nomina import (
    delete_nomina_archivo_from_s3,
    is_base64_pdf,
    is_s3_key,
    upload_contrato_pdf_base64_to_s3,
)

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

PERMISO_POR_ACCION = {
    "create": "nomina.add_contratoempleado",
    "read": "nomina.view_contratoempleado",
    "update": "nomina.change_contratoempleado",
    "delete": "nomina.delete_contratoempleado",
}

CAMPOS_LISTOS_BASE = (
    ("entidad_eps", "EPS"),
    ("entidad_afp", "AFP"),
    ("entidad_ccf", "caja de compensación"),
    ("riesgo_arl", "riesgo ARL"),
)


def _rechazar_cotizante_12(valor) -> None:
    if valor in (None, ""):
        return
    tipo = valor if hasattr(valor, "codigo") else None
    if tipo is None:
        tipo = TipoCotizante.objects.filter(pk=valor).first()
    if tipo is not None and tipo.codigo == "12":
        raise NominaValidationError(
            _("El cotizante 12 ya no se puede elegir. Repórtelo como 19."),
            field="tipo_cotizante",
        )


class ContratoEmpleadoService:
    bulk_delete_method = "eliminar"

    @staticmethod
    def validar_permisos(user: "AbstractUser", accion: str) -> None:
        if not user.is_authenticated:
            raise NominaPermissionError()
        permiso = PERMISO_POR_ACCION.get(accion)
        if not permiso:
            raise NominaValidationError(f"La acción '{accion}' no es válida.")
        if not user.has_perm(permiso):
            raise NominaPermissionError()

    @staticmethod
    def generar_numero_contrato() -> str:
        ultimo = (
            ContratoEmpleado.objects.order_by("-id")
            .values_list("numero_contrato", flat=True)
            .first()
        )
        siguiente = 1
        if ultimo:
            try:
                siguiente = int(str(ultimo)) + 1
            except ValueError:
                siguiente = ContratoEmpleado.objects.count() + 1
        return f"{siguiente:06d}"

    @staticmethod
    def _empleado_id(data: Mapping[str, Any], instancia: ContratoEmpleado | None):
        empleado = data.get("empleado") if "empleado" in data else None
        if empleado is not None:
            return getattr(empleado, "pk", empleado)
        if instancia is not None:
            return instancia.empleado_id
        return None

    @classmethod
    def _validar_un_activo(
        cls,
        empleado_id: int,
        estado: str,
        exclude_id: int | None = None,
    ) -> None:
        if estado != EstadoContratoChoices.ACTIVO:
            return
        qs = ContratoEmpleado.objects.filter(
            empleado_id=empleado_id,
            estado_contrato=EstadoContratoChoices.ACTIVO,
        )
        if exclude_id is not None:
            qs = qs.exclude(pk=exclude_id)
        if qs.exists():
            raise NominaContratoActivoError()

    @staticmethod
    def obtener_estado_listo(contrato: ContratoEmpleado) -> dict[str, Any]:
        faltantes: list[str] = []
        for campo, etiqueta in CAMPOS_LISTOS_BASE:
            entidad = getattr(contrato, campo)
            if entidad is None:
                faltantes.append(etiqueta)
            elif hasattr(entidad, "activo") and not entidad.activo:
                faltantes.append(f"{etiqueta} (inactiva)")
        if contrato.tipo_salario != TipoSalarioChoices.INTEGRAL:
            cesantia = contrato.entidad_cesantia
            if cesantia is None:
                faltantes.append("fondo de cesantías")
            elif not cesantia.activo:
                faltantes.append("fondo de cesantías (inactiva)")
        return {"listo": not faltantes, "faltantes": faltantes}

    @staticmethod
    def validar_retiro(contrato: ContratoEmpleado) -> None:
        if not contrato.fecha_retiro:
            raise NominaRequiredFieldError("fecha_retiro")
        if not contrato.retiro_motivo_id:
            raise NominaRequiredFieldError("retiro_motivo")
        if contrato.fecha_retiro < contrato.fecha_ingreso:
            raise NominaValidationError(
                "La fecha de retiro no puede ser anterior a la fecha de ingreso",
                field="fecha_retiro",
            )
        motivo = contrato.retiro_motivo
        if motivo is None or not motivo.activo:
            raise NominaValidationError(
                "El motivo de retiro no está activo",
                field="retiro_motivo",
            )

    @classmethod
    def validar_listo_para_liquidar(cls, contrato: ContratoEmpleado) -> None:
        estado = cls.obtener_estado_listo(contrato)
        if estado["listo"]:
            return
        faltantes = ", ".join(estado["faltantes"])
        raise NominaValidationError(
            f"El contrato no está listo para liquidar. Falta: {faltantes}",
            field="entidad_eps",
        )

    @classmethod
    def _aplicar_contrato_pdf(
        cls,
        user: "AbstractUser",
        contrato: ContratoEmpleado,
        pdf_raw: Any,
        *,
        pdf_anterior: str | None = None,
    ) -> None:
        if pdf_raw in (None, ""):
            if pdf_anterior and is_s3_key(pdf_anterior):
                delete_nomina_archivo_from_s3(pdf_anterior)
            contrato.contrato_pdf = None
            contrato.save(update_fields=["contrato_pdf", "updated_at"])
            return
        if is_s3_key(str(pdf_raw)):
            contrato.contrato_pdf = str(pdf_raw)
            contrato.save(update_fields=["contrato_pdf", "updated_at"])
            return
        if is_base64_pdf(str(pdf_raw)):
            s3_key = upload_contrato_pdf_base64_to_s3(
                pdf_base64=str(pdf_raw),
                user=user,
                contrato_id=contrato.pk,
            )
            contrato.contrato_pdf = s3_key or str(pdf_raw)
            contrato.save(update_fields=["contrato_pdf", "updated_at"])
            if pdf_anterior and is_s3_key(pdf_anterior) and s3_key:
                delete_nomina_archivo_from_s3(pdf_anterior)
            return
        raise NominaValidationError(
            "El archivo PDF del contrato no es válido.",
            field="contrato_pdf",
        )

    @classmethod
    @atomic_tenant
    def crear(cls, user: "AbstractUser", data: Mapping[str, Any]) -> ContratoEmpleado:
        cls.validar_permisos(user, "create")
        payload = dict(data)
        pdf_raw = payload.pop("contrato_pdf", None)
        empleado = payload.get("empleado")
        if not empleado:
            raise NominaRequiredFieldError("empleado")
        if not payload.get("fecha_ingreso"):
            raise NominaRequiredFieldError("fecha_ingreso")
        if not payload.get("tipo_nomina"):
            raise NominaRequiredFieldError("tipo_nomina")
        if not payload.get("tipo_contrato"):
            raise NominaRequiredFieldError("tipo_contrato")
        if not payload.get("tipo_cotizante"):
            raise NominaRequiredFieldError("tipo_cotizante")
        if not payload.get("tipo_salario"):
            raise NominaRequiredFieldError("tipo_salario")
        if payload.get("salario_basico") is None:
            raise NominaRequiredFieldError(
                "salario_basico",
                message=_("El salario básico es obligatorio"),
            )
        _rechazar_cotizante_12(payload.get("tipo_cotizante"))

        estado = payload.get("estado_contrato") or EstadoContratoChoices.ACTIVO
        payload["estado_contrato"] = estado
        empleado_id = getattr(empleado, "pk", empleado)
        cls._validar_un_activo(empleado_id, estado)

        ContratoEmpleado.objects.select_for_update().order_by("-id").first()
        payload["numero_contrato"] = cls.generar_numero_contrato()
        try:
            contrato = ContratoEmpleado.objects.create(**payload)
        except IntegrityError as exc:
            raise NominaContratoActivoError() from exc
        if pdf_raw is not None:
            cls._aplicar_contrato_pdf(user, contrato, pdf_raw)
        SueldoEmpleado.objects.create(
            contrato=contrato,
            fecha=contrato.fecha_ingreso,
            basico=contrato.salario_basico,
        )
        return contrato

    @classmethod
    @atomic_tenant
    def actualizar(  # pylint: disable=too-many-locals
        cls,
        user: "AbstractUser",
        contrato_id: int,
        data: Mapping[str, Any],
        *,
        partial: bool = False,
    ) -> ContratoEmpleado:
        cls.validar_permisos(user, "update")
        try:
            contrato = ContratoEmpleado.objects.select_for_update().get(pk=contrato_id)
        except ContratoEmpleado.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Contrato no encontrado", field="contrato"
            ) from exc

        payload = dict(data)
        payload.pop("numero_contrato", None)
        pdf_presente = "contrato_pdf" in payload
        pdf_raw = payload.pop("contrato_pdf", None) if pdf_presente else None
        pdf_anterior = contrato.contrato_pdf if pdf_presente else None
        era_activo = contrato.estado_contrato == EstadoContratoChoices.ACTIVO
        estado = payload.get("estado_contrato", contrato.estado_contrato)
        empleado_id = cls._empleado_id(payload, contrato)
        cls._validar_un_activo(empleado_id, estado, exclude_id=contrato.pk)

        if "tipo_cotizante" in payload:
            _rechazar_cotizante_12(payload.get("tipo_cotizante"))
        for campo, valor in payload.items():
            setattr(contrato, campo, valor)
        if era_activo and (
            payload.get("fecha_retiro") not in (None, "")
            or payload.get("retiro_motivo") not in (None, "")
        ):
            contrato.estado_contrato = EstadoContratoChoices.RETIRADO
        if not partial:
            for requerido in (
                "empleado",
                "fecha_ingreso",
                "tipo_nomina",
                "tipo_contrato",
                "tipo_cotizante",
                "tipo_salario",
                "salario_basico",
            ):
                if getattr(contrato, requerido) in (None, ""):
                    raise NominaRequiredFieldError(requerido)
        if contrato.estado_contrato == EstadoContratoChoices.RETIRADO:
            cls.validar_retiro(contrato)
        try:
            contrato.save()
        except IntegrityError as exc:
            raise NominaContratoActivoError() from exc
        if pdf_presente:
            cls._aplicar_contrato_pdf(
                user, contrato, pdf_raw, pdf_anterior=pdf_anterior
            )
        return contrato

    @classmethod
    @atomic_tenant
    def retirar(
        cls,
        user: "AbstractUser",
        contrato_id: int,
        data: Mapping[str, Any],
        *,
        validar_permiso: bool = True,
    ) -> ContratoEmpleado:
        if validar_permiso:
            cls.validar_permisos(user, "update")
        try:
            contrato = ContratoEmpleado.objects.select_for_update().get(pk=contrato_id)
        except ContratoEmpleado.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Contrato no encontrado", field="contrato"
            ) from exc

        if contrato.estado_contrato != EstadoContratoChoices.ACTIVO:
            raise NominaValidationError(
                "El contrato no está activo",
                field="estado_contrato",
            )

        contrato.fecha_retiro = data.get("fecha_retiro")
        contrato.retiro_motivo = data.get("retiro_motivo")
        contrato.observaciones = data.get("observaciones") or ""
        contrato.estado_contrato = EstadoContratoChoices.RETIRADO
        cls.validar_retiro(contrato)
        contrato.save(
            update_fields=[
                "fecha_retiro",
                "retiro_motivo",
                "observaciones",
                "estado_contrato",
                "updated_at",
            ]
        )
        return contrato

    @classmethod
    def eliminar(cls, user: "AbstractUser", contrato_id: int) -> None:
        cls.validar_permisos(user, "delete")
        try:
            contrato = ContratoEmpleado.objects.get(pk=contrato_id)
        except ContratoEmpleado.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Contrato no encontrado", field="contrato"
            ) from exc
        if contrato.sueldos.exists():
            raise NominaValidationError(
                "No se puede eliminar el contrato porque tiene historial de sueldos",
                field="contrato",
            )
        contrato.delete()
