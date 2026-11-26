"""PDFs de desprendible, planilla y certificado. No recalcula la nómina."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import TYPE_CHECKING

from django.db.models import Case, IntegerField, When
from django.http import FileResponse
from django.template.loader import render_to_string
from django.utils.html import escape
from weasyprint import HTML

from ewoa.core.middleware import get_current_empresa
from ewoa.nomina.errors.errores_nomina import NominaNotFoundError, NominaValidationError
from ewoa.nomina.models import (
    ContratoEmpleado,
    Empleado,
    EstadoContratoChoices,
    EstadoNominaChoices,
    NominaConcepto,
    NominaEmpresaConfig,
    NominaEncabezado,
)
from ewoa.nomina.models.config_empresa import PLANTILLA_CERTIFICADO
from ewoa.nomina.services.contrato_periodo import contratos_del_periodo
from ewoa.nomina.services.liquidacion_service import LiquidacionService
from ewoa.nomina.services.motor.salario import salarios_vigentes

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

_TIPOS_EMPLEADO = {
    NominaConcepto.Tipo.DEVENGO: "Devengo",
    NominaConcepto.Tipo.DEDUCCION: "Deducción",
}


def moneda(valor) -> str:
    numero = Decimal(valor or 0).quantize(Decimal("0.01"))
    signo = "-" if numero < 0 else ""
    numero = abs(numero)
    entero, frac = f"{numero:.2f}".split(".")
    grupos = []
    while entero:
        grupos.append(entero[-3:])
        entero = entero[:-3]
    texto = ".".join(reversed(grupos)) or "0"
    return f"{signo}{texto},{frac}"


def fecha_texto(valor: date) -> str:
    return valor.strftime("%d/%m/%Y")


def _cuerpo_certificado(contexto: dict) -> str:
    config = NominaEmpresaConfig.obtener()
    plantilla = config.plantilla_certificado or PLANTILLA_CERTIFICADO
    marcas = {
        "Nombre": contexto["nombre"],
        "Cedula": contexto["identificacion"],
        "InicioContrato": contexto["fecha_ingreso"],
        "Cargo": contexto["cargo"],
        "Sueldo": contexto["salario"],
        "TipoContrato": contexto["tipo_contrato"],
        "FechaExpedicion": fecha_texto(date.today()),
    }
    texto = plantilla
    for marca, valor in marcas.items():
        texto = texto.replace(f"<{marca}>", str(valor))
    return escape(texto).replace("\n", "<br>")


def nombre_archivo(identificacion: str) -> str:
    limpio = "".join(
        caracter if caracter.isalnum() or caracter in "._-" else "_"
        for caracter in str(identificacion or "")
    ).strip("._")
    return limpio or "empleado"


class InformeNominaService:
    @staticmethod
    def _permiso(user: "AbstractUser") -> None:
        LiquidacionService.validar_permiso(user)

    @classmethod
    def encabezado_liquidado(cls, encabezado_id: int) -> NominaEncabezado:
        try:
            encabezado = NominaEncabezado.objects.get(pk=encabezado_id)
        except NominaEncabezado.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Nómina no encontrada", field="encabezado"
            ) from exc
        if encabezado.estado != EstadoNominaChoices.LIQUIDADA:
            nombre = encabezado.nombre or encabezado.pk
            raise NominaValidationError(
                f"La nómina {nombre} no está liquidada.",
                field="estado",
            )
        return encabezado

    @classmethod
    def _detalles(cls, encabezado: NominaEncabezado, empleado_id: int | None):
        qs = (
            encabezado.detalles.select_related("empleado")
            .prefetch_related("conceptos_calculados")
            .order_by("empleado__identificacion", "id")
        )
        if empleado_id is not None:
            qs = qs.filter(empleado_id=empleado_id)
        detalles = list(qs)
        if empleado_id is not None and not detalles:
            raise NominaNotFoundError(
                message="El empleado no está en la nómina",
                field="empleado",
            )
        if not detalles:
            raise NominaValidationError(
                "La nómina no tiene empleados liquidados",
                field="encabezado",
            )
        return detalles

    @staticmethod
    def _empresa() -> dict:
        empresa = get_current_empresa()
        if empresa is None:
            return {
                "nit": "",
                "razon_social": "",
                "telefono": "",
                "email": "",
                "direccion": "",
            }
        return {
            "nit": getattr(empresa, "nit", "") or "",
            "razon_social": getattr(empresa, "razon_social", "") or "",
            "telefono": getattr(empresa, "telefono", "") or "",
            "email": getattr(empresa, "email", "") or "",
            "direccion": getattr(empresa, "direccion", "") or "",
        }

    @classmethod
    def contextos(cls, detalles, encabezado: NominaEncabezado) -> list[tuple]:
        contratos = contratos_del_periodo(
            [detalle.empleado_id for detalle in detalles],
            encabezado.fecha_inicio,
            encabezado.fecha_fin,
            "tipo_contrato",
            "cargo",
        )
        salarios = salarios_vigentes(
            list(contratos.values()),
            encabezado.fecha_fin,
        )
        return [
            (
                detalle,
                cls._fila(
                    detalle,
                    encabezado,
                    contratos.get(detalle.empleado_id),
                    salarios,
                ),
            )
            for detalle in detalles
        ]

    @staticmethod
    def _lineas_empleado(detalle) -> tuple[list[dict], Decimal, Decimal]:
        lineas = []
        devengos = Decimal("0")
        deducidos = Decimal("0")
        for linea in detalle.conceptos_calculados.all():
            if linea.clase != NominaConcepto.Clase.EMPLEADO:
                continue
            if linea.tipo not in _TIPOS_EMPLEADO:
                continue
            valor = Decimal(linea.valor or 0)
            es_devengo = linea.tipo == NominaConcepto.Tipo.DEVENGO
            if es_devengo:
                devengos += valor
            else:
                deducidos += valor
            cantidad = ""
            if linea.cantidad is not None:
                cantidad = moneda(linea.cantidad)
            lineas.append(
                {
                    "codigo": linea.codigo,
                    "nombre": linea.nombre,
                    "descripcion": linea.descripcion or linea.nombre,
                    "tipo": _TIPOS_EMPLEADO[linea.tipo],
                    "valor": moneda(valor),
                    "cantidad": cantidad,
                    "devengado": moneda(valor) if es_devengo else "",
                    "deducido": "" if es_devengo else moneda(valor),
                }
            )
        return lineas, devengos, deducidos

    @staticmethod
    def _puesto(contrato, salarios: dict) -> tuple[str, str, str, Decimal]:
        if contrato is None:
            return "", "", "", Decimal("0")
        cargo = contrato.cargo.descripcion if contrato.cargo_id else ""
        tipo = ""
        if contrato.tipo_contrato_id:
            tipo = contrato.tipo_contrato.descripcion
        salario = salarios.get(contrato.pk, Decimal("0"))
        return cargo, tipo, contrato.cuenta_bancaria or "", salario

    @staticmethod
    def _auxilio_transporte(detalle) -> Decimal:
        total = Decimal("0")
        for linea in detalle.conceptos_calculados.all():
            if linea.codigo == "AUX_TRANSPORTE":
                total += Decimal(linea.valor or 0)
        return total

    @classmethod
    def _fila(cls, detalle, encabezado, contrato, salarios: dict) -> dict:
        empleado = detalle.empleado
        nombre = (empleado.nombre_completo or str(empleado)).strip()
        cargo, tipo_contrato, cuenta, salario = cls._puesto(contrato, salarios)
        lineas, devengos, deducidos = cls._lineas_empleado(detalle)
        empresa = cls._empresa()
        return {
            "nombre": nombre,
            "identificacion": empleado.identificacion,
            "fecha_inicio": fecha_texto(encabezado.fecha_inicio),
            "fecha_fin": fecha_texto(encabezado.fecha_fin),
            "lineas": lineas,
            "neto": moneda(detalle.neto),
            "neto_numero": str(Decimal(detalle.neto or 0)),
            "total_devengos": moneda(devengos),
            "total_deducidos": moneda(deducidos),
            "empresa_nit": empresa["nit"],
            "empresa_nombre": empresa["razon_social"],
            "empresa_telefono": empresa["telefono"],
            "empresa_email": empresa["email"],
            "empresa_direccion": empresa["direccion"],
            "empresa": empresa,
            "tipo_contrato": tipo_contrato,
            "cuenta_bancaria": cuenta,
            "cargo": cargo,
            "salario_mensual": moneda(salario),
            "auxilio_transporte": moneda(cls._auxilio_transporte(detalle)),
        }

    @classmethod
    def contexto_desprendibles(
        cls,
        user: "AbstractUser",
        *,
        encabezado_id: int,
        empleado_id: int | None = None,
    ) -> list[dict]:
        cls._permiso(user)
        encabezado = cls.encabezado_liquidado(encabezado_id)
        detalles = list(cls._detalles(encabezado, empleado_id))
        return [fila for _detalle, fila in cls.contextos(detalles, encabezado)]

    @classmethod
    def contexto_planilla(cls, user: "AbstractUser", *, encabezado_id: int) -> dict:
        filas = cls.contexto_desprendibles(user, encabezado_id=encabezado_id)
        total = sum(
            (Decimal(fila["neto_numero"]) for fila in filas), Decimal("0")
        )
        return {
            "fecha_inicio": filas[0]["fecha_inicio"],
            "fecha_fin": filas[0]["fecha_fin"],
            "empleados": filas,
            "total_neto": moneda(total),
            "empresa": filas[0]["empresa"],
        }

    @classmethod
    def pdf_desprendible(
        cls,
        user: "AbstractUser",
        *,
        encabezado_id: int,
        empleado_id: int | None = None,
    ) -> FileResponse:
        filas = cls.contexto_desprendibles(
            user, encabezado_id=encabezado_id, empleado_id=empleado_id
        )
        if empleado_id is not None:
            fila = filas[0]
            return _pdf(
                "nomina/desprendible.html",
                fila,
                f"desprendible-{nombre_archivo(fila['identificacion'])}.pdf",
            )
        documentos = [
            HTML(string=render_to_string("nomina/desprendible.html", fila)).render()
            for fila in filas
        ]
        paginas = [pagina for documento in documentos for pagina in documento.pages]
        buffer = BytesIO()
        documentos[0].copy(paginas).write_pdf(buffer)
        buffer.seek(0)
        return FileResponse(
            buffer,
            as_attachment=False,
            filename=f"desprendibles-{encabezado_id}.pdf",
            content_type="application/pdf",
        )

    @classmethod
    def pdf_planilla(cls, user: "AbstractUser", *, encabezado_id: int) -> FileResponse:
        contexto = cls.contexto_planilla(user, encabezado_id=encabezado_id)
        return _pdf(
            "nomina/planilla.html",
            contexto,
            f"planilla-{encabezado_id}.pdf",
        )

    @classmethod
    def contexto_certificado(cls, user: "AbstractUser", *, empleado_id: int) -> dict:
        cls._permiso(user)
        if not Empleado.objects.filter(pk=empleado_id).exists():
            raise NominaNotFoundError(
                message="Empleado no encontrado", field="empleado"
            )
        contrato = (
            ContratoEmpleado.objects.select_related(
                "cargo", "empleado", "tipo_contrato"
            )
            .filter(empleado_id=empleado_id)
            .order_by(
                Case(
                    When(estado_contrato=EstadoContratoChoices.ACTIVO, then=0),
                    default=1,
                    output_field=IntegerField(),
                ),
                "-fecha_ingreso",
                "-id",
            )
            .first()
        )
        if contrato is None:
            raise NominaNotFoundError(
                message="El empleado no tiene contrato",
                field="empleado",
            )
        empleado = contrato.empleado
        cargo = contrato.cargo.descripcion if contrato.cargo_id else ""
        tipo = ""
        if contrato.tipo_contrato_id:
            tipo = contrato.tipo_contrato.descripcion
        empresa = cls._empresa()
        contexto = {
            "nombre": (empleado.nombre_completo or str(empleado)).strip(),
            "identificacion": empleado.identificacion,
            "cargo": cargo or "sin cargo registrado",
            "tipo_contrato": tipo or "sin tipo registrado",
            "fecha_ingreso": fecha_texto(contrato.fecha_ingreso),
            "salario": moneda(contrato.salario_basico),
            "empresa_nombre": empresa["razon_social"],
            "empresa_nit": empresa["nit"],
            "empresa": empresa,
        }
        contexto["cuerpo"] = _cuerpo_certificado(contexto)
        return contexto

    @classmethod
    def pdf_certificado(cls, user: "AbstractUser", *, empleado_id: int) -> FileResponse:
        contexto = cls.contexto_certificado(user, empleado_id=empleado_id)
        nombre = f"certificado-{nombre_archivo(contexto['identificacion'])}.pdf"
        return _pdf("nomina/certificado_laboral.html", contexto, nombre)


def _pdf(plantilla: str, contexto: dict, nombre: str) -> FileResponse:
    html = render_to_string(plantilla, contexto)
    pdf = HTML(string=html).write_pdf()
    return FileResponse(
        BytesIO(pdf),
        as_attachment=True,
        filename=nombre,
        content_type="application/pdf",
    )
