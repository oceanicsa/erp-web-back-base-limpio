"""Planos de pago del neto liquidado."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

from ewoa.core.middleware import get_current_empresa
from ewoa.nomina.errors.errores_nomina import NominaValidationError
from ewoa.nomina.models import NominaEmpresaConfig
from ewoa.nomina.services import planos_banco
from ewoa.nomina.services.contrato_periodo import contratos_del_periodo
from ewoa.nomina.services.informe_nomina_service import InformeNominaService
from ewoa.nomina.services.liquidacion_service import LiquidacionService

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

MOTIVO_SIN_BANCO = "sin banco"
MOTIVO_SIN_CUENTA = "sin cuenta"
MOTIVO_SIN_FORMATO = "sin formato de convenio"
MOTIVO_OTRO_BANCO = "banco no soportado"
MOTIVO_NETO = "neto no positivo"
FORMATOS_BANCOLOMBIA = ("pab1", "pab2", "pab3", "sap")
_NOMBRES = {
    "pab1": "pab-1.0",
    "pab2": "pab-2.0",
    "pab3": "pab-3.0",
    "sap": "sap",
    "davivienda": "davivienda",
    "bogota": "Banco de bogota",
    "bbva": "BBVA",
    "colpatria": "Colpatria",
    "caja_social": "Banco caja social",
}
_DESTINOS = (
    "bancolombia",
    "davivienda",
    "bogota",
    "bbva",
    "colpatria",
    "caja_social",
)


def _neto_transferible(detalle) -> Decimal:
    excluido = sum(
        (linea.valor or Decimal("0"))
        for linea in detalle.conceptos_calculados.all()
        if linea.excluir_plano_banco
    )
    neto = (detalle.neto or Decimal("0")) - excluido
    if neto < 0:
        return Decimal("0")
    return neto


def _centavos(neto) -> int:
    valor = Decimal(neto or 0) * 100
    return int(valor.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _empaque(archivos: list, encabezado_id: int) -> tuple[str, str]:
    if len(archivos) == 1:
        return archivos[0]["contenido"], archivos[0]["nombre"]
    if archivos:
        return "", f"archivo-bancario-{encabezado_id}.zip"
    return "", ""


def _destino(descripcion: str) -> str:
    texto = (descripcion or "").casefold()
    if "bancolombia" in texto:
        return "bancolombia"
    if "davivienda" in texto:
        return "davivienda"
    if "bogot" in texto:
        return "bogota"
    if "bbva" in texto:
        return "bbva"
    if "colpatria" in texto:
        return "colpatria"
    if "caja social" in texto:
        return "caja_social"
    return ""


class ArchivoBancarioService:
    @classmethod
    def armar(cls, user: "AbstractUser", encabezado_id: int) -> dict:
        LiquidacionService.validar_permiso(user)
        encabezado = InformeNominaService.encabezado_liquidado(encabezado_id)
        config = NominaEmpresaConfig.obtener()
        formato = (config.formato_bancolombia or "").strip().lower()
        if formato and formato not in FORMATOS_BANCOLOMBIA:
            raise NominaValidationError(
                "Formato Bancolombia no válido.",
                field="formato_bancolombia",
            )
        incluidos, excluidos = cls._separar(encabezado, formato)
        archivos = cls._archivos(incluidos, formato, encabezado.fecha_fin)
        contenido, nombre = _empaque(archivos, encabezado.pk)
        return {
            "nombre_archivo": nombre,
            "contenido": contenido,
            "archivos": archivos,
            "incluidos": incluidos,
            "excluidos": excluidos,
        }

    @classmethod
    def _separar(cls, encabezado, formato: str):
        incluidos = []
        excluidos = []
        detalles = list(
            encabezado.detalles.select_related("empleado")
            .prefetch_related("conceptos_calculados")
            .order_by("empleado__identificacion", "id")
        )
        contratos = contratos_del_periodo(
            [detalle.empleado_id for detalle in detalles],
            encabezado.fecha_inicio,
            encabezado.fecha_fin,
            "banco",
            "empleado",
        )
        for detalle in detalles:
            contrato = contratos.get(detalle.empleado_id)
            fila, exclusion = cls._clasificar(detalle, contrato, formato)
            if exclusion is None:
                incluidos.append(fila)
            else:
                excluidos.append(exclusion)
        return incluidos, excluidos

    @staticmethod
    def _clasificar(detalle, contrato, formato: str):
        empleado = detalle.empleado
        base = {
            "empleado": empleado.pk,
            "identificacion": empleado.identificacion,
            "nombre": (empleado.nombre_completo or str(empleado)).strip(),
        }
        if contrato is None or contrato.banco_id is None:
            return None, {**base, "motivo": MOTIVO_SIN_BANCO}
        cuenta = (contrato.cuenta_bancaria or "").strip()
        if not cuenta:
            return None, {**base, "motivo": MOTIVO_SIN_CUENTA}
        destino = _destino(contrato.banco.descripcion)
        if destino == "bancolombia" and formato not in FORMATOS_BANCOLOMBIA:
            return None, {**base, "motivo": MOTIVO_SIN_FORMATO}
        if destino not in _DESTINOS:
            return None, {**base, "motivo": MOTIVO_OTRO_BANCO}
        neto = _neto_transferible(detalle)
        centavos = _centavos(neto)
        if centavos <= 0:
            return None, {**base, "motivo": MOTIVO_NETO}
        fila = {
            **base,
            "banco": contrato.banco.descripcion,
            "tipo_cuenta": contrato.tipo_cuenta or "",
            "cuenta": cuenta,
            "neto": format(neto, "f"),
            "centavos": centavos,
            "destino": destino,
        }
        return fila, None

    @classmethod
    def _archivos(cls, incluidos: list, formato: str, fecha) -> list:
        grupos: dict[str, list] = {}
        for fila in incluidos:
            grupos.setdefault(fila["destino"], []).append(fila)
        empresa = get_current_empresa()
        nit = getattr(empresa, "nit", "") or ""
        razon = getattr(empresa, "razon_social", "") or ""
        archivos = []
        if grupos.get("bancolombia"):
            archivos.append(
                cls._bancolombia(grupos["bancolombia"], formato, nit, razon, fecha)
            )
        if grupos.get("davivienda"):
            archivos.append(cls._davivienda(grupos["davivienda"]))
        for destino in ("bogota", "bbva", "colpatria", "caja_social"):
            pagos = grupos.get(destino)
            if pagos:
                archivos.append(cls._otro_banco(destino, pagos, fecha))
        return archivos

    @staticmethod
    def _bancolombia(pagos, formato, nit, razon, fecha) -> dict:
        total = sum(pago["centavos"] for pago in pagos)
        cantidad = len(pagos)
        if formato == "pab1":
            lineas = [planos_banco.cabecera_pab1(nit, fecha, cantidad, total)]
            lineas.extend(
                planos_banco.detalle_pab1(
                    identificacion=pago["identificacion"],
                    nombre=pago["nombre"],
                    cuenta=pago["cuenta"],
                    centavos=pago["centavos"],
                )
                for pago in pagos
            )
        elif formato == "pab2":
            lineas = [planos_banco.cabecera_pab2(nit, fecha, cantidad, total)]
            lineas.extend(
                planos_banco.detalle_pab2(
                    identificacion=pago["identificacion"],
                    nombre=pago["nombre"],
                    cuenta=pago["cuenta"],
                    centavos=pago["centavos"],
                    fecha=fecha,
                )
                for pago in pagos
            )
        elif formato == "pab3":
            lineas = [planos_banco.cabecera_pab3(nit, fecha, cantidad, total)]
            lineas.extend(
                planos_banco.detalle_pab3(
                    identificacion=pago["identificacion"],
                    nombre=pago["nombre"],
                    cuenta=pago["cuenta"],
                    centavos=pago["centavos"],
                    fecha=fecha,
                )
                for pago in pagos
            )
        else:
            lineas = [planos_banco.cabecera_sap(nit, razon, fecha, cantidad, total)]
            lineas.extend(
                planos_banco.detalle_sap(
                    identificacion=pago["identificacion"],
                    nombre=pago["nombre"],
                    cuenta=pago["cuenta"],
                    centavos=pago["centavos"],
                )
                for pago in pagos
            )
        nombre = f"{_NOMBRES[formato]}.txt"
        return {"nombre": nombre, "contenido": "\n".join(lineas) + "\n"}

    @staticmethod
    def _davivienda(pagos) -> dict:
        lineas = [
            planos_banco.linea_davivienda(
                identificacion=pago["identificacion"],
                cuenta=pago["cuenta"],
                centavos=pago["centavos"],
            )
            for pago in pagos
        ]
        return {
            "nombre": f"{_NOMBRES['davivienda']}.csv",
            "contenido": "\n".join(lineas) + "\n",
        }

    @staticmethod
    def _otro_banco(destino: str, pagos, fecha) -> dict:
        lineas = []
        for indice, pago in enumerate(pagos, start=2):
            if destino == "bogota":
                lineas.append(
                    planos_banco.detalle_bogota(
                        tipo_cuenta=pago["tipo_cuenta"],
                        cuenta=pago["cuenta"],
                        nombre=pago["nombre"],
                        identificacion=pago["identificacion"],
                        centavos=pago["centavos"],
                    )
                )
            elif destino == "bbva":
                lineas.append(
                    planos_banco.detalle_bbva(
                        identificacion=pago["identificacion"],
                        cuenta=pago["cuenta"],
                        nombre=pago["nombre"],
                        centavos=pago["centavos"],
                        fecha=fecha,
                    )
                )
            elif destino == "colpatria":
                lineas.append(
                    planos_banco.detalle_colpatria(
                        identificacion=pago["identificacion"],
                        cuenta=pago["cuenta"],
                        nombre=pago["nombre"],
                        centavos=pago["centavos"],
                        fecha=fecha,
                        consecutivo=indice,
                    )
                )
            else:
                lineas.append(
                    planos_banco.detalle_caja_social(
                        tipo_cuenta=pago["tipo_cuenta"],
                        identificacion=pago["identificacion"],
                        cuenta=pago["cuenta"],
                        nombre=pago["nombre"],
                        centavos=pago["centavos"],
                        fecha=fecha,
                    )
                )
        extension = "DIS" if destino == "bogota" else "txt"
        return {
            "nombre": f"{_NOMBRES[destino]}.{extension}",
            "contenido": "\n".join(lineas) + "\n",
        }
