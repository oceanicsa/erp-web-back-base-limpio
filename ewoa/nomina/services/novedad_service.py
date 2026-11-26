from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from io import BytesIO
from typing import TYPE_CHECKING, Any, BinaryIO, Mapping

from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse
from django.utils.translation import gettext as _
from openpyxl import Workbook, load_workbook

from ewoa.importer.utils.s3_error_reports import generate_error_report_s3
from ewoa.nomina.errors.errores_nomina import (
    NominaError,
    NominaNotFoundError,
    NominaPermissionError,
    NominaRequiredFieldError,
    NominaValidationError,
    NominaValorLeyFaltanteError,
)
from ewoa.nomina.models import (
    ContratoEmpleado,
    DiaFestivo,
    Empleado,
    EstadoNominaChoices,
    NominaConcepto,
    NominaEncabezado,
    NominaNovedad,
    NominaNovedadPila,
)
from ewoa.nomina.services.motor.contexto import NovedadMotor
from ewoa.nomina.services.motor.he import calcular_monto_he
from ewoa.nomina.services.motor.salario import salario_vigente
from ewoa.nomina.services.motor.selector import ValorLeySelector

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

MSG_CONCEPTO_NO_CAPTURABLE = "Concepto no capturable por novedad"
MSG_INCAPACIDAD_EN_PILA = "La incapacidad se registra como novedad PILA"
CODIGOS_INCAPACIDAD_PILA = frozenset({"INCAPACIDAD_COMUN", "INCAPACIDAD_LABORAL"})
CODIGOS_VACACIONES_PROCESO = frozenset({"VACACIONES", "VACACIONES_DINERO"})
CODIGOS_HORA_EXTRA = frozenset({"HEDO", "HENO", "HEDF", "HENF", "HODF", "HONF", "RN"})
CODIGOS_HORA_FESTIVA = frozenset({"HEDF", "HENF", "HODF", "HONF"})
MSG_CONCEPTO_CLASE_EMPLEADO = "El concepto debe ser de clase empleado"
MSG_PERIODO_BLOQUEADO = (
    "No puede modificar novedades: el período está liquidado o liquidado "
    "parcialmente. Devuélvalo a borrador para editar."
)

IMPORT_HEADERS = (
    "identificacion",
    "codigo_concepto",
    "fecha_inicio",
    "fecha_fin",
    "cantidad",
    "valor",
    "observacion",
)

PERMISO_POR_ACCION = {
    "create": "nomina.add_nominanovedad",
    "read": "nomina.view_nominanovedad",
    "update": "nomina.change_nominanovedad",
    "delete": "nomina.delete_nominanovedad",
}


def _valor_capturado(
    concepto: NominaConcepto,
    valor: Decimal | None,
) -> Decimal | None:
    """El valor digitado solo se guarda en conceptos manuales."""
    if concepto.tipo_valor == NominaConcepto.TipoValor.MANUAL:
        return valor
    return None


def resolver_valor_al_guardar(
    concepto: NominaConcepto,
    cantidad: Decimal | None,
    valor: Decimal | None,
    empleado: Empleado,
    fecha_fin: date,
) -> Decimal | None:
    if concepto.tipo_valor == NominaConcepto.TipoValor.AUTOMATICO or concepto.formula:
        raise NominaValidationError(MSG_CONCEPTO_NO_CAPTURABLE, field="concepto")
    if concepto.tipo_valor == NominaConcepto.TipoValor.MANUAL:
        if valor is None:
            raise NominaRequiredFieldError("valor")
        return Decimal(valor)
    if concepto.tipo_valor == NominaConcepto.TipoValor.FIJO:
        return Decimal(concepto.valor_fijo or 0)
    if concepto.tipo_valor == NominaConcepto.TipoValor.CANTIDAD:
        if cantidad is None:
            raise NominaRequiredFieldError("cantidad")
        return _precalc_he_valor_resuelto(concepto, cantidad, empleado, fecha_fin)
    raise NominaValidationError(MSG_CONCEPTO_NO_CAPTURABLE, field="concepto")


def _precalc_he_valor_resuelto(
    concepto: NominaConcepto,
    cantidad: Decimal,
    empleado: Empleado,
    fecha_fin: date,
) -> Decimal | None:
    contrato = _contrato_para_precalc(empleado, fecha_fin)
    if contrato is None:
        return None
    try:
        jornada = ValorLeySelector.vigente("JORNADA_SEMANAL_HORAS", fecha_fin)
    except NominaValorLeyFaltanteError:
        return None
    salario = salario_vigente(contrato, fecha_fin)
    return calcular_monto_he(
        salario,
        jornada,
        concepto.recargo_pct,
        Decimal(cantidad),
    )


def _contrato_para_precalc(
    empleado: Empleado,
    fecha_fin: date,
) -> ContratoEmpleado | None:
    return (
        ContratoEmpleado.objects.filter(empleado=empleado)
        .filter(
            Q(fecha_ingreso__lte=fecha_fin)
            & (Q(fecha_retiro__isnull=True) | Q(fecha_retiro__gte=fecha_fin))
        )
        .select_related("tipo_nomina")
        .order_by("-fecha_ingreso", "-id")
        .first()
    )


def _contrato_para_bloqueo(
    empleado: Empleado,
    fecha_inicio: date,
    fecha_fin: date,
) -> ContratoEmpleado | None:
    return (
        ContratoEmpleado.objects.filter(empleado=empleado)
        .filter(
            Q(fecha_ingreso__lte=fecha_fin)
            & (Q(fecha_retiro__isnull=True) | Q(fecha_retiro__gte=fecha_inicio))
        )
        .order_by("-fecha_ingreso", "-id")
        .first()
    )


def periodo_bloqueado(
    empleado: Empleado,
    fecha_inicio: date,
    fecha_fin: date,
) -> bool:
    contrato = _contrato_para_bloqueo(empleado, fecha_inicio, fecha_fin)
    if contrato is None:
        return False
    return NominaEncabezado.objects.filter(
        tipo_nomina_id=contrato.tipo_nomina_id,
        fecha_inicio__lte=fecha_fin,
        fecha_fin__gte=fecha_inicio,
        estado__in=[
            EstadoNominaChoices.LIQUIDADA,
            EstadoNominaChoices.LIQUIDADA_PARCIAL,
        ],
    ).exists()


def _validar_fechas(fecha_inicio: date, fecha_fin: date) -> None:
    if fecha_inicio > fecha_fin:
        raise NominaValidationError(
            "La fecha de inicio no puede ser posterior a la fecha fin",
            field="fecha_inicio",
        )


def _rechazar_si_periodo_bloqueado(
    empleado: Empleado,
    fecha_inicio: date,
    fecha_fin: date,
) -> None:
    if periodo_bloqueado(empleado, fecha_inicio, fecha_fin):
        raise NominaValidationError(MSG_PERIODO_BLOQUEADO, field="periodo")


def _rechazar_si_clase_no_empleado(concepto: NominaConcepto) -> None:
    if concepto.clase != NominaConcepto.Clase.EMPLEADO:
        raise NominaValidationError(
            MSG_CONCEPTO_CLASE_EMPLEADO,
            field="concepto",
        )


def _obtener_novedad(novedad_id: int) -> NominaNovedad:
    try:
        return NominaNovedad.objects.select_related("empleado", "concepto").get(
            pk=novedad_id
        )
    except NominaNovedad.DoesNotExist as exc:
        raise NominaNotFoundError(message="Novedad no encontrada", field="id") from exc


def _rechazar_si_incapacidad(concepto: NominaConcepto) -> None:
    if concepto.codigo in CODIGOS_INCAPACIDAD_PILA:
        raise NominaValidationError(MSG_INCAPACIDAD_EN_PILA, field="concepto")
    if concepto.codigo == "LICENCIA_MATERNIDAD":
        raise NominaValidationError(
            _("La licencia de maternidad se registra como novedad PILA"),
            field="concepto",
        )


def _rechazar_si_vacaciones(concepto: NominaConcepto) -> None:
    if concepto.codigo not in CODIGOS_VACACIONES_PROCESO:
        return
    raise NominaValidationError(
        _("Las vacaciones se registran en el proceso de vacaciones."),
        field="concepto",
    )


def _dias_del_rango(fecha_inicio: date, fecha_fin: date):
    dia = fecha_inicio
    while dia <= fecha_fin:
        yield dia
        dia += timedelta(days=1)


def _rechazar_hora_extra(
    empleado: Empleado,
    concepto: NominaConcepto,
    fecha_inicio: date,
    fecha_fin: date,
) -> None:
    if concepto.codigo not in CODIGOS_HORA_EXTRA:
        return
    cruces = NominaNovedadPila.objects.filter(
        empleado=empleado,
        tipo__codigo__in=("INC", "IRL"),
        fecha_inicio__lte=fecha_fin,
        fecha_fin__gte=fecha_inicio,
    ).order_by("fecha_inicio", "id")
    for fila in cruces:
        desde = max(fecha_inicio, fila.fecha_inicio)
        if desde <= min(fecha_fin, fila.fecha_fin):
            raise NominaValidationError(
                f"La hora extra del {desde.isoformat()} cae en una incapacidad.",
                field="fecha_inicio",
            )
    if concepto.codigo not in CODIGOS_HORA_FESTIVA:
        return
    festivos = set(
        DiaFestivo.objects.filter(
            activo=True,
            fecha__gte=fecha_inicio,
            fecha__lte=fecha_fin,
        ).values_list("fecha", flat=True)
    )
    for dia in _dias_del_rango(fecha_inicio, fecha_fin):
        if dia.weekday() == 6 or dia in festivos:
            return
    raise NominaValidationError(
        f"{concepto.codigo} no cae en domingo ni en festivo.",
        field="fecha_inicio",
    )


class NovedadService:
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
    def listar_para_periodo(
        empleado: Empleado,
        fecha_inicio: date,
        fecha_fin: date,
    ) -> list[NovedadMotor]:
        por_empleado = NovedadService.listar_para_empleados(
            [empleado.pk], fecha_inicio, fecha_fin
        )
        return por_empleado.get(empleado.pk, [])

    @staticmethod
    def listar_para_empleados(
        empleado_ids,
        fecha_inicio: date,
        fecha_fin: date,
    ) -> dict[int, list[NovedadMotor]]:
        por_empleado = {empleado_id: [] for empleado_id in empleado_ids}
        if not por_empleado:
            return por_empleado
        qs = (
            NominaNovedad.objects.filter(empleado_id__in=list(por_empleado))
            .filter(
                fecha_inicio__lte=fecha_fin,
                fecha_fin__gte=fecha_inicio,
            )
            .select_related("concepto")
        )
        for novedad in qs:
            if not novedad.concepto.activo:
                continue
            por_empleado[novedad.empleado_id].append(
                NovedadMotor(
                    concepto=novedad.concepto,
                    cantidad=novedad.cantidad,
                    valor_resuelto=novedad.valor_resuelto,
                    fecha_inicio=novedad.fecha_inicio,
                    fecha_fin=novedad.fecha_fin,
                    novedad_id=novedad.pk,
                )
            )
        return por_empleado

    @classmethod
    def crear(cls, user: "AbstractUser", data: Mapping[str, Any]) -> NominaNovedad:
        cls.validar_permisos(user, "create")
        payload = dict(data)
        empleado = payload.get("empleado")
        concepto = payload.get("concepto")
        fecha_inicio = payload.get("fecha_inicio")
        fecha_fin = payload.get("fecha_fin")
        if empleado is None:
            raise NominaRequiredFieldError("empleado")
        if concepto is None:
            raise NominaRequiredFieldError("concepto")
        if fecha_inicio is None:
            raise NominaRequiredFieldError("fecha_inicio")
        if fecha_fin is None:
            raise NominaRequiredFieldError("fecha_fin")
        _validar_fechas(fecha_inicio, fecha_fin)
        _rechazar_si_periodo_bloqueado(empleado, fecha_inicio, fecha_fin)
        _rechazar_si_clase_no_empleado(concepto)
        _rechazar_si_incapacidad(concepto)
        _rechazar_si_vacaciones(concepto)
        _rechazar_hora_extra(empleado, concepto, fecha_inicio, fecha_fin)
        valor_resuelto = resolver_valor_al_guardar(
            concepto,
            payload.get("cantidad"),
            payload.get("valor"),
            empleado,
            fecha_fin,
        )
        payload["valor_resuelto"] = valor_resuelto
        payload["valor"] = _valor_capturado(concepto, payload.get("valor"))
        return NominaNovedad.objects.create(**payload)

    @classmethod
    def actualizar(
        cls,
        user: "AbstractUser",
        novedad_id: int,
        data: Mapping[str, Any],
    ) -> NominaNovedad:
        cls.validar_permisos(user, "update")
        novedad = _obtener_novedad(novedad_id)
        payload = dict(data)
        empleado = payload.get("empleado", novedad.empleado)
        concepto = payload.get("concepto", novedad.concepto)
        fecha_inicio = payload.get("fecha_inicio", novedad.fecha_inicio)
        fecha_fin = payload.get("fecha_fin", novedad.fecha_fin)
        _validar_fechas(fecha_inicio, fecha_fin)
        _rechazar_si_periodo_bloqueado(
            novedad.empleado,
            novedad.fecha_inicio,
            novedad.fecha_fin,
        )
        _rechazar_si_periodo_bloqueado(empleado, fecha_inicio, fecha_fin)
        _rechazar_si_clase_no_empleado(concepto)
        _rechazar_si_incapacidad(concepto)
        _rechazar_si_vacaciones(novedad.concepto)
        _rechazar_si_vacaciones(concepto)
        _rechazar_hora_extra(empleado, concepto, fecha_inicio, fecha_fin)
        cantidad = payload.get("cantidad", novedad.cantidad)
        valor = payload.get("valor", novedad.valor)
        recalcular = any(
            k in payload
            for k in ("empleado", "concepto", "cantidad", "valor", "fecha_fin")
        )
        for campo, valor_campo in payload.items():
            if campo == "valor_resuelto":
                continue
            setattr(novedad, campo, valor_campo)
        if recalcular:
            novedad.valor_resuelto = resolver_valor_al_guardar(
                concepto,
                cantidad,
                valor,
                empleado,
                fecha_fin,
            )
        novedad.valor = _valor_capturado(concepto, novedad.valor)
        with transaction.atomic():
            novedad.save()
        return novedad

    @classmethod
    def eliminar(cls, user: "AbstractUser", novedad_id: int) -> None:
        cls.validar_permisos(user, "delete")
        try:
            novedad = NominaNovedad.objects.select_related(
                "empleado",
                "concepto",
            ).get(pk=novedad_id)
        except NominaNovedad.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Novedad no encontrada", field="id"
            ) from exc
        _rechazar_si_vacaciones(novedad.concepto)
        _rechazar_si_periodo_bloqueado(
            novedad.empleado,
            novedad.fecha_inicio,
            novedad.fecha_fin,
        )
        novedad.delete()

    @staticmethod
    def plantilla_importacion_http() -> HttpResponse:
        wb = Workbook()
        ws = wb.active
        ws.title = "Novedades"
        ws.append(list(IMPORT_HEADERS))
        buffer = BytesIO()
        wb.save(buffer)
        response = HttpResponse(
            buffer.getvalue(),
            content_type=(
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ),
        )
        response["Content-Disposition"] = (
            'attachment; filename="plantilla_novedades.xlsx"'
        )
        return response

    @classmethod
    def importar_desde_archivo(
        cls,
        user: "AbstractUser",
        archivo: BinaryIO,
    ) -> dict[str, Any]:
        cls.validar_permisos(user, "create")
        filas = _leer_filas_importacion(archivo)
        creados = 0
        errores: list[dict[str, Any]] = []
        for numero_fila, celdas in filas:
            if _fila_importacion_vacia(celdas):
                continue
            try:
                cls._crear_desde_fila_importacion(user, celdas)
                creados += 1
            except Exception as exc:  # pylint: disable=broad-except
                errores.append(
                    {"fila": numero_fila, "mensaje": _mensaje_error_importacion(exc)}
                )
        errores_detalle = [
            {
                "fila": error["fila"],
                "columna": "fila",
                "error": error["mensaje"],
            }
            for error in errores
        ]
        archivo_errores = None
        if errores_detalle:
            archivo_errores = generate_error_report_s3(
                errores_detalle, "novedad de nómina"
            )
        return {
            "cant_procesados": creados + len(errores),
            "cant_creados": creados,
            "cant_con_error": len(errores),
            "errores_detalle": errores_detalle,
            "archivo_errores": archivo_errores,
            "creados": creados,
            "errores": errores,
        }

    @classmethod
    def _crear_desde_fila_importacion(
        cls,
        user: "AbstractUser",
        celdas: dict[str, Any],
    ) -> NominaNovedad:
        identificacion = _texto_obligatorio(celdas, "identificacion")
        codigo = _texto_obligatorio(celdas, "codigo_concepto")
        fecha_inicio = _fecha_obligatoria(celdas, "fecha_inicio")
        fecha_fin = _fecha_obligatoria(celdas, "fecha_fin")
        try:
            empleado = Empleado.objects.get(identificacion=identificacion)
        except Empleado.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Empleado no encontrado",
                field="identificacion",
            ) from exc
        try:
            concepto = NominaConcepto.objects.get(codigo=codigo, activo=True)
        except NominaConcepto.DoesNotExist as exc:
            raise NominaNotFoundError(
                message="Concepto no encontrado",
                field="codigo_concepto",
            ) from exc
        contrato = _contrato_para_precalc(empleado, fecha_fin)
        if contrato is None:
            raise NominaValidationError(
                "No hay contrato vigente para el empleado en el período",
                field="empleado",
            )
        payload: dict[str, Any] = {
            "empleado": empleado,
            "concepto": concepto,
            "fecha_inicio": fecha_inicio,
            "fecha_fin": fecha_fin,
            "observacion": _texto_opcional(celdas.get("observacion")),
        }
        cantidad = _decimal_opcional(celdas.get("cantidad"))
        valor = _decimal_opcional(celdas.get("valor"))
        if cantidad is not None:
            payload["cantidad"] = cantidad
        if valor is not None:
            payload["valor"] = valor
        return cls.crear(user, payload)


def _mensaje_error_importacion(exc: Exception) -> str:
    if isinstance(exc, NominaError):
        detail = exc.detail
        if isinstance(detail, dict):
            errors = detail.get("errors")
            if errors:
                return str(errors[0].get("message", exc))
        return str(detail)
    return str(exc) or "Error al importar la fila"


def _leer_filas_importacion(archivo: BinaryIO) -> list[tuple[int, dict[str, Any]]]:
    try:
        libro = load_workbook(archivo, read_only=True, data_only=True)
    except Exception as exc:
        raise NominaValidationError(
            "El archivo no es un Excel válido (.xlsx)",
            field="file",
        ) from exc
    hoja = libro.active
    filas_raw = list(hoja.iter_rows(values_only=True))
    libro.close()
    if not filas_raw:
        raise NominaValidationError(
            "El archivo está vacío",
            field="file",
        )
    encabezados = [_normalizar_encabezado(c) for c in filas_raw[0]]
    _validar_encabezados_importacion(encabezados)
    indice = {nombre: pos for pos, nombre in enumerate(encabezados) if nombre}
    resultado: list[tuple[int, dict[str, Any]]] = []
    for idx, fila in enumerate(filas_raw[1:], start=2):
        celdas = {
            llave: fila[pos] if pos < len(fila) else None
            for llave, pos in indice.items()
        }
        resultado.append((idx, celdas))
    return resultado


def _validar_encabezados_importacion(encabezados: list[str | None]) -> None:
    presentes = {h for h in encabezados if h}
    faltantes = [h for h in IMPORT_HEADERS if h not in presentes]
    if faltantes:
        raise NominaValidationError(
            f"Faltan columnas en la plantilla: {', '.join(faltantes)}",
            field="file",
        )


def _normalizar_encabezado(valor: Any) -> str | None:
    if valor is None:
        return None
    texto = str(valor).strip().lower().replace(" ", "_")
    return texto or None


def _fila_importacion_vacia(celdas: dict[str, Any]) -> bool:
    ident = celdas.get("identificacion")
    if ident is not None and str(ident).strip():
        return False
    return all(v is None or str(v).strip() == "" for v in celdas.values())


def _texto_obligatorio(celdas: dict[str, Any], campo: str) -> str:
    valor = celdas.get(campo)
    if valor is None or str(valor).strip() == "":
        raise NominaRequiredFieldError(campo)
    return str(valor).strip()


def _texto_opcional(valor: Any) -> str:
    if valor is None:
        return ""
    return str(valor).strip()


def _fecha_obligatoria(celdas: dict[str, Any], campo: str) -> date:
    valor = celdas.get(campo)
    if valor is None or (isinstance(valor, str) and valor.strip() == ""):
        raise NominaRequiredFieldError(campo)
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    texto = str(valor).strip()
    for formato in ("%Y-%m-%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    raise NominaValidationError(
        f"{campo} debe ser una fecha (AAAA-MM-DD)",
        field=campo,
    )


def _decimal_opcional(valor: Any) -> Decimal | None:
    if valor is None or str(valor).strip() == "":
        return None
    try:
        return Decimal(str(valor))
    except (InvalidOperation, ValueError) as exc:
        raise NominaValidationError(
            "cantidad/valor debe ser numérico",
            field="valor",
        ) from exc
