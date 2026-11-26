"""
Servicios para el modelo Periodo
"""

from typing import TYPE_CHECKING, Any, Dict, List, Tuple

from django.contrib.auth import get_user_model
from django.db.models import Q
from django.utils import timezone

from ewoa.common.errors.errores_periodo import (
    PeriodoAlreadyClosedError,
    PeriodoAlreadyExistsError,
    PeriodoAlreadyOpenError,
    PeriodoCreateError,
    PeriodoHasExistingError,
    PeriodoNotFoundError,
    PeriodoPermissionError,
    PeriodoRequiredFieldError,
    PeriodoUpdateError,
)
from ewoa.common.models.periodo import EstadoPeriodoChoices, Periodo
from ewoa.common.serializers.periodo import PeriodoSerializer
from ewoa.contabilidad.services.saldo_contable_periodo_service import (
    SaldoContablePeriodoService,
)
from ewoa.core.tenant_transaction import atomic_tenant
from ewoa.core.utils.exporter_excel_pdf import convertir_mes_a_nombre
from ewoa.cxc.services.saldo_cxc_periodo_service import SaldoCxcPeriodoService
from ewoa.cxp.services.saldo_cxp_periodo_service import SaldoCxpPeriodoService
from ewoa.inventory.models.documentos import SaldoProducto

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()

MES_CIERRE_CONTABLE = 13


class PeriodoService:
    """Servicio para manejar la lógica de negocio de Periodo"""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise PeriodoPermissionError()

        permission_map = {
            "create": "common.add_periodo",
            "read": "common.view_periodo",
            "update": "common.change_periodo",
            "delete": "common.delete_periodo",
        }

        permission = permission_map.get(action)
        if permission and not user.has_perm(permission):
            raise PeriodoPermissionError()

    @staticmethod
    def validate_required_fields(data: Dict[str, Any]) -> None:
        """Validar campos requeridos"""
        anio = data.get("anio")
        mes = data.get("mes")

        if anio is None or mes is None:
            raise PeriodoRequiredFieldError()

    @staticmethod
    def validate_business_rules(anio: int, mes: int) -> None:
        """Validar reglas de negocio"""
        if not (2000 <= anio <= 3000):
            raise PeriodoCreateError(
                mensaje=f"Año debe estar entre 2000 y 3000. Valor recibido: {anio}",
                solucion="Proporcione un año válido entre 2000 y 3000",
            )

        if not (1 <= mes <= 12):
            raise PeriodoCreateError(
                mensaje=f"Mes debe estar entre 1 y 12. Valor recibido: {mes}",
                solucion="Proporcione un mes válido entre 1 y 12",
            )

    @staticmethod
    def validate_unique_periodo(anio: int, mes: int, exclude_id: int = None) -> None:
        """Validar que el período sea único"""
        queryset = Periodo.objects.filter(anio=anio, mes=mes)
        if exclude_id:
            queryset = queryset.exclude(id=exclude_id)

        if queryset.exists():
            raise PeriodoAlreadyExistsError(anio=anio, mes=mes)

    @staticmethod
    def _get_ultimo_periodo_operativo() -> Periodo | None:
        """Último período excluyendo el mes 13 (solo cierre contable)."""
        return (
            Periodo.objects.exclude(mes=MES_CIERRE_CONTABLE)
            .order_by("-anio", "-mes")
            .first()
        )

    @staticmethod
    def _get_next_periodo() -> Tuple[int, int]:
        """Determinar el siguiente período operativo (1-12) según el último existente."""

        ultimo_periodo = PeriodoService._get_ultimo_periodo_operativo()
        if ultimo_periodo is None:
            raise PeriodoCreateError(
                mensaje="No hay períodos operativos para determinar el siguiente.",
                solucion="Cree el primer período indicando año y mes.",
            )

        if ultimo_periodo.mes < 12:
            return ultimo_periodo.anio, ultimo_periodo.mes + 1
        return ultimo_periodo.anio + 1, 1

    @staticmethod
    def _origen_saldo_operativo(anio: int, mes: int) -> Tuple[int, int]:
        """Período origen para inventarios / CxC / CxP (sin mes 13)."""
        if mes == 1:
            return anio - 1, 12
        return anio, mes - 1

    @staticmethod
    def _crear_periodo_cierre(anio: int) -> Periodo | None:
        """Crea el mes 13 de cierre contable si no existe."""
        if Periodo.objects.filter(anio=anio, mes=MES_CIERRE_CONTABLE).exists():
            return None
        return Periodo.objects.create(
            anio=anio,
            mes=MES_CIERRE_CONTABLE,
            estado=EstadoPeriodoChoices.ABIERTO,
            descripcion="Cierre",
        )

    @staticmethod
    def _hay_periodo_anterior_para_copia(anio: int, mes: int) -> bool:
        anio_origen, mes_origen = PeriodoService._origen_saldo_operativo(anio, mes)
        if Periodo.objects.filter(anio=anio_origen, mes=mes_origen).exists():
            return True
        if mes == 1:
            return Periodo.objects.filter(
                anio=anio - 1, mes=MES_CIERRE_CONTABLE
            ).exists()
        return False

    @staticmethod
    def _copiar_saldos_periodo_anterior(nuevo_anio: int, nuevo_mes: int) -> int:
        """
        Copiar saldos del período anterior al nuevo período.

        Solo copia saldos para productos y bodegas que:
        - Manejen existencias
        - Estén activos

        Args:
            nuevo_anio: Año del nuevo período
            nuevo_mes: Mes del nuevo período

        Returns:
            Número de saldos copiados
        """
        if nuevo_mes == MES_CIERRE_CONTABLE:
            return 0

        anio_origen, mes_origen = PeriodoService._origen_saldo_operativo(
            nuevo_anio, nuevo_mes
        )
        if not Periodo.objects.filter(anio=anio_origen, mes=mes_origen).exists():
            return 0

        # Obtener todos los saldos del período anterior que cumplan las condiciones
        # Solo copiar si hay saldo distinto de cero (cantidad o costo; ambos en cero no se arrastran)
        saldos_anteriores = (
            SaldoProducto.objects.select_related("producto", "bodega")
            .filter(
                anio=anio_origen,
                mes=mes_origen,
                producto__maneja_existencias=True,
                producto__activo=True,
                bodega__maneja_existencias=True,
                bodega__activo=True,
            )
            .exclude(
                # NO copiar saldos que sean completamente cero
                saldo_total=0,
                costo_total=0,
            )
        )

        # Crear los nuevos saldos basados en los anteriores.
        # Puede haber filas ya creadas por el trigger de inventario (movimientos
        # con fecha del mes nuevo, reintento de apertura, etc.): no fallar por unique.
        existentes = set(
            SaldoProducto.objects.filter(anio=nuevo_anio, mes=nuevo_mes).values_list(
                "bodega_id", "producto_id"
            )
        )

        nuevos_saldos = []
        for saldo_anterior in saldos_anteriores:
            clave = (saldo_anterior.bodega_id, saldo_anterior.producto_id)
            if clave in existentes:
                continue
            nuevo_saldo = SaldoProducto(
                anio=nuevo_anio,
                mes=nuevo_mes,
                bodega=saldo_anterior.bodega,
                producto=saldo_anterior.producto,
                saldo_total=saldo_anterior.saldo_total,
                costo_total=saldo_anterior.costo_total,
                ultimo_costo=saldo_anterior.ultimo_costo,
                activo=True,
            )
            nuevos_saldos.append(nuevo_saldo)
            existentes.add(clave)

        # ignore_conflicts: carrera residual con el procedimiento de saldos.
        if nuevos_saldos:
            SaldoProducto.objects.bulk_create(nuevos_saldos, ignore_conflicts=True)

        return len(nuevos_saldos)

    @staticmethod
    @atomic_tenant
    def abrir_periodo(user: "AbstractUser", data: Dict[str, Any]) -> Dict[str, Any]:
        """Abrir nuevo período"""
        try:
            PeriodoService.validate_permissions(user, "create")
            periodo_13_creado = False

            # Si no hay períodos, se requiere año y mes
            if not Periodo.objects.exists():
                anio = data.get("anio")
                mes = data.get("mes")

                if anio is None or mes is None:
                    raise PeriodoRequiredFieldError()

                PeriodoService.validate_business_rules(anio, mes)
            else:
                # Si hay períodos y envían año/mes, dar error
                if data.get("anio") is not None or data.get("mes") is not None:
                    ultimo_periodo = PeriodoService._get_ultimo_periodo_operativo()
                    raise PeriodoHasExistingError(
                        ultimo_anio=ultimo_periodo.anio, ultimo_mes=ultimo_periodo.mes
                    )

                anio, mes = PeriodoService._get_next_periodo()
                data["anio"] = anio
                data["mes"] = mes

            PeriodoService.validate_unique_periodo(anio, mes)

            data["estado"] = EstadoPeriodoChoices.ABIERTO
            data["descripcion"] = convertir_mes_a_nombre(data["mes"]) or str(
                data["mes"]
            )

            serializer = PeriodoSerializer(data=data)
            serializer.is_valid(raise_exception=True)
            periodo = serializer.save()

            if mes == 12:
                periodo_cierre = PeriodoService._crear_periodo_cierre(anio)
                periodo_13_creado = periodo_cierre is not None

            saldos_copiados = 0
            if PeriodoService._hay_periodo_anterior_para_copia(anio, mes):
                saldos_copiados = PeriodoService._copiar_saldos_periodo_anterior(
                    anio, mes
                )
                SaldoContablePeriodoService.procesar_apertura(anio, mes)
                SaldoCxcPeriodoService.procesar_apertura(anio, mes)
                SaldoCxpPeriodoService.procesar_apertura(anio, mes)

            response_data = PeriodoSerializer(periodo).data
            response_data["periodo_13_creado"] = periodo_13_creado
            response_data["saldos_copiados"] = saldos_copiados

            return {"message": "Período creado exitosamente", "data": response_data}

        except (
            PeriodoPermissionError,
            PeriodoRequiredFieldError,
            PeriodoAlreadyExistsError,
            PeriodoHasExistingError,
            PeriodoCreateError,
        ):
            raise
        except Exception as e:
            raise PeriodoCreateError(
                mensaje=str(e),
                solucion="Verificar período no se haya eliminado. Recargar datos.",
            )

    @staticmethod
    def _anexar_mes_13_cierre_abierto(
        periodos: List[Periodo], anio: int
    ) -> List[Periodo]:
        """Incluye el mes 13 de cierre contable si está abierto (al cerrar diciembre)."""
        ids_en_lista = {p.id for p in periodos}
        periodo_cierre = (
            Periodo.objects.select_for_update()
            .filter(
                anio=anio,
                mes=MES_CIERRE_CONTABLE,
                estado=EstadoPeriodoChoices.ABIERTO,
            )
            .first()
        )
        if periodo_cierre and periodo_cierre.id not in ids_en_lista:
            periodos.append(periodo_cierre)
        return periodos

    @staticmethod
    def _get_periodos_a_cerrar(
        periodo: Periodo, cerrar_anteriores: bool
    ) -> List[Periodo]:
        """Obtener períodos que deben cerrarse con bloqueo."""
        if not cerrar_anteriores:
            periodos = [periodo]
            if periodo.mes == 12:
                periodos = PeriodoService._anexar_mes_13_cierre_abierto(
                    periodos, periodo.anio
                )
            return periodos

        periodos_anteriores = (
            Periodo.objects.select_for_update()
            .filter(
                Q(anio__lt=periodo.anio) | Q(anio=periodo.anio, mes__lt=periodo.mes),
                estado=EstadoPeriodoChoices.ABIERTO,
            )
            .order_by("anio", "mes")
        )

        if not periodos_anteriores.exists():
            periodos = [periodo]
            if periodo.mes == 12:
                periodos = PeriodoService._anexar_mes_13_cierre_abierto(
                    periodos, periodo.anio
                )
            return periodos

        primer_periodo = periodos_anteriores.first()

        periodos_a_cerrar = list(
            Periodo.objects.select_for_update()
            .filter(
                (
                    Q(anio__gt=primer_periodo.anio)
                    | Q(anio=primer_periodo.anio, mes__gte=primer_periodo.mes)
                )
                & (
                    Q(anio__lt=periodo.anio)
                    | Q(anio=periodo.anio, mes__lte=periodo.mes)
                ),
                estado=EstadoPeriodoChoices.ABIERTO,
            )
            .order_by("anio", "mes")
        )

        if periodo.mes == 12:
            periodos_a_cerrar = PeriodoService._anexar_mes_13_cierre_abierto(
                periodos_a_cerrar, periodo.anio
            )

        return periodos_a_cerrar

    @staticmethod
    def _cerrar_periodos_batch(periodos: List[Periodo]) -> List[Periodo]:
        """Cerrar períodos y registrar log (auditlog por save individual)."""
        for periodo in periodos:
            periodo.estado = EstadoPeriodoChoices.CERRADO
            periodo.save(update_fields=["estado", "updated_at"])

        return periodos

    @staticmethod
    def _get_periodos_a_reaperturar(periodo: Periodo) -> List[Periodo]:
        """
        Período indicado y posteriores cerrados (mismo año con mes mayor, años
        siguientes). Incluye el mes 13 de cierre cuando es posterior al período.
        """
        periodos = [periodo]

        periodos_posteriores = (
            Periodo.objects.select_for_update()
            .filter(
                Q(anio__gt=periodo.anio) | Q(anio=periodo.anio, mes__gt=periodo.mes),
                estado=EstadoPeriodoChoices.CERRADO,
            )
            .order_by("anio", "mes")
        )

        periodos.extend(list(periodos_posteriores))
        return periodos

    @staticmethod
    def _reaperturar_periodos_batch(periodos: List[Periodo]) -> List[Periodo]:
        """Reaperturar períodos y registrar log (auditlog por save individual)."""
        for periodo in periodos:
            periodo.estado = EstadoPeriodoChoices.ABIERTO
            periodo.save(update_fields=["estado", "updated_at"])

        return periodos

    @staticmethod
    @atomic_tenant
    def sembrar_periodo_inicial_empresa() -> Periodo:
        """Crea o garantiza el período del mes calendario actual abierto (provisioning)."""
        hoy = timezone.localdate()
        return PeriodoService.ensure_periodo_abierto(hoy.year, hoy.month)

    @staticmethod
    @atomic_tenant
    def ensure_periodo_abierto(anio: int, mes: int) -> Periodo:
        """
        Garantiza que el período exista y esté abierto.
        Lo crea si no existe o lo reapertura si está cerrado (y posteriores cerrados).
        """
        PeriodoService.validate_business_rules(anio, mes)

        periodo = Periodo.objects.select_for_update().filter(anio=anio, mes=mes).first()

        if periodo is None:
            periodo = Periodo.objects.create(
                anio=anio,
                mes=mes,
                estado=EstadoPeriodoChoices.ABIERTO,
                descripcion=f"{convertir_mes_a_nombre(mes)}",
            )
            if Periodo.objects.filter(
                Q(anio__lt=anio) | Q(anio=anio, mes__lt=mes)
            ).exists():
                try:
                    PeriodoService._copiar_saldos_periodo_anterior(anio, mes)
                except Exception:
                    pass
            return periodo

        if periodo.estado != EstadoPeriodoChoices.ABIERTO:
            periodos_a_reaperturar = PeriodoService._get_periodos_a_reaperturar(periodo)
            PeriodoService._reaperturar_periodos_batch(periodos_a_reaperturar)
            periodo.refresh_from_db()

        return periodo

    @staticmethod
    @atomic_tenant
    def crear_periodo_abierto_si_no_existe(anio: int, mes: int) -> Periodo:
        """
        Crea el período en estado abierto si no existe.
        No reapertura períodos cerrados (el llamador debe validar antes).
        """
        PeriodoService.validate_business_rules(anio, mes)

        periodo = Periodo.objects.select_for_update().filter(anio=anio, mes=mes).first()
        if periodo is not None:
            return periodo

        periodo = Periodo.objects.create(
            anio=anio,
            mes=mes,
            estado=EstadoPeriodoChoices.ABIERTO,
            descripcion=f"{convertir_mes_a_nombre(mes)}",
        )
        if Periodo.objects.filter(
            Q(anio__lt=anio) | Q(anio=anio, mes__lt=mes)
        ).exists():
            try:
                PeriodoService._copiar_saldos_periodo_anterior(anio, mes)
            except Exception:
                pass
        return periodo

    @staticmethod
    def get_periodo_by_id(user: "AbstractUser", periodo_id: int) -> Dict[str, Any]:
        """Obtener período por ID con validación de permisos"""
        try:
            PeriodoService.validate_permissions(user, "read")

            try:
                periodo = Periodo.objects.get(id=periodo_id)
            except Periodo.DoesNotExist:
                raise PeriodoNotFoundError()

            serializer = PeriodoSerializer(periodo)
            response_data = serializer.data

            return {"message": "Información de Período", "data": response_data}

        except (PeriodoPermissionError, PeriodoNotFoundError):
            raise
        except Exception:
            raise PeriodoNotFoundError()

    @staticmethod
    @atomic_tenant
    def cerrar_periodo(
        user: "AbstractUser", periodo_id: int, data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Cerrar período"""
        try:
            PeriodoService.validate_permissions(user, "update")

            # Usar select_for_update para prevenir condiciones de carrera
            try:
                periodo = Periodo.objects.select_for_update().get(id=periodo_id)
            except Periodo.DoesNotExist:
                raise PeriodoNotFoundError()

            if periodo.estado == EstadoPeriodoChoices.CERRADO:
                raise PeriodoAlreadyClosedError(anio=periodo.anio, mes=periodo.mes)

            cerrar_anteriores = data.get("cerrar_periodos_anteriores", False)
            periodos_a_cerrar = PeriodoService._get_periodos_a_cerrar(
                periodo, cerrar_anteriores
            )
            periodos_cerrados = PeriodoService._cerrar_periodos_batch(periodos_a_cerrar)

            serializer = PeriodoSerializer(periodos_cerrados, many=True)
            return {"message": "Período cerrado", "data": serializer.data}

        except (
            PeriodoPermissionError,
            PeriodoNotFoundError,
            PeriodoAlreadyClosedError,
        ):
            raise
        except Exception as e:
            raise PeriodoUpdateError(
                mensaje=str(e),
                solucion="Verificar período no se haya eliminado. Recargar datos.",
            )

    @staticmethod
    @atomic_tenant
    def reaperturar_periodo(
        user: "AbstractUser", periodo_id: int, data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Reaperturar período"""
        try:
            PeriodoService.validate_permissions(user, "update")

            try:
                periodo = Periodo.objects.select_for_update().get(id=periodo_id)
            except Periodo.DoesNotExist:
                raise PeriodoNotFoundError()

            if periodo.estado == EstadoPeriodoChoices.ABIERTO:
                raise PeriodoAlreadyOpenError(anio=periodo.anio, mes=periodo.mes)

            periodos_a_reaperturar = PeriodoService._get_periodos_a_reaperturar(periodo)
            periodos_reaperturados = PeriodoService._reaperturar_periodos_batch(
                periodos_a_reaperturar
            )

            serializer = PeriodoSerializer(periodos_reaperturados, many=True)
            return {"message": "Período reaperturado", "data": serializer.data}

        except (
            PeriodoPermissionError,
            PeriodoNotFoundError,
            PeriodoAlreadyOpenError,
        ):
            raise
        except Exception as e:
            raise PeriodoUpdateError(
                mensaje=str(e),
                solucion="Verificar período no se haya eliminado. Recargar datos.",
            )

    @staticmethod
    def get_periodos_anteriores_by_id(
        user: "AbstractUser", periodo_id: int
    ) -> Dict[str, Any]:
        """Obtener períodos anteriores por ID con validación de permisos"""
        try:
            PeriodoService.validate_permissions(user, "read")

            try:
                periodo = Periodo.objects.get(id=periodo_id)
            except Periodo.DoesNotExist:
                raise PeriodoNotFoundError()

            if Periodo.objects.filter(
                (Q(anio__lt=periodo.anio) | Q(anio=periodo.anio, mes__lt=periodo.mes))
                & Q(estado=EstadoPeriodoChoices.ABIERTO)
            ).exists():
                return {"message": "Tiene períodos anteriores", "data": True}
            else:
                return {"message": "No tiene períodos anteriores", "data": False}

        except (PeriodoPermissionError, PeriodoNotFoundError):
            raise

    @staticmethod
    def crear_periodo_especifico(
        user: "AbstractUser", anio: int, mes: int
    ) -> Dict[str, Any]:
        """Crear un período específico"""
        try:
            PeriodoService.validate_permissions(user, "create")
            PeriodoService.validate_business_rules(anio, mes)
            PeriodoService.validate_unique_periodo(anio, mes)
            serializer = PeriodoSerializer(data={"anio": anio, "mes": mes})
            serializer.is_valid(raise_exception=True)
            serializer.save()
            return {"message": "Período creado exitosamente", "data": serializer.data}
        except (
            PeriodoPermissionError,
            PeriodoRequiredFieldError,
            PeriodoAlreadyExistsError,
            PeriodoCreateError,
        ) as e:
            raise
        except Exception as e:
            raise PeriodoCreateError(
                mensaje=str(e),
                solucion="Verificar período no se haya eliminado. Recargar datos.",
            )
