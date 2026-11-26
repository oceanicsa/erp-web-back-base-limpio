"""Servicios para Saldos de Productos."""

import re
from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict, List

from django.contrib.auth import get_user_model
from django.db import connections, transaction
from django.db.utils import DatabaseError, IntegrityError

from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.core.services.company_db_resolver import get_company_db_name
from ewoa.inventory.errors.errores_saldos import (
    SaldoProductoLogPermissionError,
    SaldoProductoPermissionError,
    TmpSaldosVerificacionPermissionError,
    VerificacionSaldosAnioInvalidoError,
    VerificacionSaldosBodegasInvalidasError,
    VerificacionSaldosErrorInesperadoError,
    VerificacionSaldosErrorSQLError,
    VerificacionSaldosIdentificadorInvalidoError,
    VerificacionSaldosMesInvalidoError,
    VerificacionSaldosPeriodoCerradoError,
    VerificacionSaldosPeriodoNoExisteError,
    VerificacionSaldosPeriodoPosteriorCerradoError,
    VerificacionSaldosProductoInvalidoError,
)
from ewoa.inventory.models.documentos import TmpSaldosVerificacion

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser

User = get_user_model()


class SaldoProductoService:
    """Servicio para manejar la lógica de negocio de SaldoProducto."""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario."""
        if not user.is_authenticated:
            raise SaldoProductoPermissionError()

        permission_map = {
            "create": "inventory.add_saldoproducto",
            "read": "inventory.view_saldoproducto",
            "update": "inventory.change_saldoproducto",
            "delete": "inventory.delete_saldoproducto",
        }

        permission = permission_map.get(action)
        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise SaldoProductoPermissionError()


class SaldoProductoLogService:
    """Servicio para manejar la lógica de negocio de SaldoProductoLog."""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise SaldoProductoLogPermissionError()

        permission_map = {
            "create": "inventory.add_saldoproductolog",
            "read": "inventory.view_saldoproductolog",
            "update": "inventory.change_saldoproductolog",
            "delete": "inventory.delete_saldoproductolog",
        }

        permission = permission_map.get(action)
        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise SaldoProductoLogPermissionError(action=action)


class TmpSaldosVerificacionService:
    """Servicio para manejar la lógica de negocio de TmpSaldosVerificacion."""

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """Validar permisos del usuario para la acción especificada"""
        if not user.is_authenticated:
            raise TmpSaldosVerificacionPermissionError()

        permission_map = {
            "create": "inventory.add_tmpsaldosverificacion",
            "read": "inventory.view_tmpsaldosverificacion",
            "update": "inventory.change_tmpsaldosverificacion",
            "delete": "inventory.delete_tmpsaldosverificacion",
        }

        permission = permission_map.get(action)
        if not permission:
            raise AccionInvalidaError(action)

        if permission and not user.has_perm(permission):
            raise TmpSaldosVerificacionPermissionError(action=action)

    @staticmethod
    def verificar_saldos(
        user: "AbstractUser",
        data: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Ejecutar el proceso de verificación de saldos.

        Args:
            user: Usuario que ejecuta el proceso
            data: Datos del request con:
                - año: Año del período (requerido)
                - mes: Mes del período (requerido)
                - bodegas: Lista de IDs de bodegas (requerido)
                - producto: ID del producto (opcional)
                - corregir_saldos: Boolean, True = "Verificar y organizar", False = "Verificar"
                - identificador: Identificador único (requerido, formato YYYYMMDDHHMMSS)

        Returns:
            Dict con los resultados de la verificación
        """
        try:
            # Validar permisos (VERIFSAL_001)
            TmpSaldosVerificacionService.validate_permissions(user, "create")

            # Validar campos requeridos
            anio = data.get("año") or data.get("anio")
            mes = data.get("mes")
            bodegas = data.get("bodegas")
            producto = data.get("producto")
            corregir_saldos = data.get("corregir_saldos", False)
            identificador = data.get("identificador")

            # Validar año (VERIFSAL_002)
            if anio is None:
                raise VerificacionSaldosAnioInvalidoError(anio=None)
            try:
                anio = int(anio)
                if anio < 1900 or anio > 3000:
                    raise VerificacionSaldosAnioInvalidoError(anio=anio)
            except (ValueError, TypeError):
                raise VerificacionSaldosAnioInvalidoError(anio=anio)

            # Validar mes (VERIFSAL_003)
            if mes is None:
                raise VerificacionSaldosMesInvalidoError(mes=None)
            try:
                mes = int(mes)
                if mes < 1 or mes > 12:
                    raise VerificacionSaldosMesInvalidoError(mes=mes)
            except (ValueError, TypeError):
                raise VerificacionSaldosMesInvalidoError(mes=mes)

            # Validar bodegas (VERIFSAL_004)
            if not bodegas or not isinstance(bodegas, list) or len(bodegas) == 0:
                raise VerificacionSaldosBodegasInvalidasError(bodegas=bodegas)
            # Validar que todos los elementos sean números enteros válidos
            try:
                bodegas = [int(b) for b in bodegas]
                if any(b <= 0 for b in bodegas):
                    raise VerificacionSaldosBodegasInvalidasError(bodegas=bodegas)
            except (ValueError, TypeError):
                raise VerificacionSaldosBodegasInvalidasError(bodegas=bodegas)

            # Validar producto si se proporciona (VERIFSAL_005)
            if producto is not None:
                try:
                    producto = int(producto)
                    if producto <= 0:
                        raise VerificacionSaldosProductoInvalidoError(producto=producto)
                except (ValueError, TypeError):
                    raise VerificacionSaldosProductoInvalidoError(producto=producto)

            # Validar identificador (VERIFSAL_006)
            if identificador is None or identificador == "":
                raise VerificacionSaldosIdentificadorInvalidoError(identificador=None)
            # Validar formato YYYYMMDDHHMMSS (14 caracteres, solo números)
            if not isinstance(identificador, str) or len(identificador) != 14:
                raise VerificacionSaldosIdentificadorInvalidoError(
                    identificador=identificador
                )
            if not re.match(r"^\d{14}$", identificador):
                raise VerificacionSaldosIdentificadorInvalidoError(
                    identificador=identificador
                )

            # Determinar modo
            modo = "Verificar y organizar" if corregir_saldos else "Verificar"

            # Ejecutar función SQL en la BD de la empresa del usuario
            empresa = getattr(user, "empresa", None)
            if not empresa:
                raise VerificacionSaldosErrorInesperadoError(
                    mensaje="Usuario sin empresa asignada"
                )
            db_alias = get_company_db_name(empresa.id)
            if not db_alias or db_alias not in connections:
                raise VerificacionSaldosErrorInesperadoError(
                    mensaje="Base de datos de la empresa no disponible"
                )
            with transaction.atomic(using=db_alias):
                with connections[db_alias].cursor() as cursor:
                    try:
                        # Ejecutar la función almacenada en la BD de la empresa
                        # Nota: Hacemos cast explícito de tipos para evitar errores de inferencia de tipos
                        # Para NULL, usamos NULL::BIGINT en lugar de hacer cast de None
                        producto_param = (
                            f"{producto}::BIGINT" if producto else "NULL::BIGINT"
                        )
                        cursor.execute(
                            f"""
                            SELECT * FROM fn_verificar_organizar_saldos(
                                %s::INTEGER,
                                %s::INTEGER,
                                %s::BIGINT[],
                                {producto_param},
                                %s::TEXT,
                                %s::TEXT,
                                %s::BIGINT
                            )
                            """,
                            [
                                anio,
                                mes,
                                bodegas,
                                modo,
                                identificador,
                                user.id,
                            ],
                        )
                    except DatabaseError as e:
                        # Capturar errores específicos de la función SQL
                        error_msg = str(e)

                        # Verificar si es un error de período no existe (VERIFSAL_007)
                        if (
                            "no existe" in error_msg.lower()
                            or "does not exist" in error_msg.lower()
                        ):
                            if (
                                "período" in error_msg.lower()
                                or "periodo" in error_msg.lower()
                            ):
                                raise VerificacionSaldosPeriodoNoExisteError(
                                    anio=anio, mes=mes
                                )

                        # Verificar si es un error de período cerrado (VERIFSAL_008)
                        if (
                            "está cerrado" in error_msg.lower()
                            or "cerrado" in error_msg.lower()
                        ):
                            if (
                                "período posterior" in error_msg.lower()
                                or "periodo posterior" in error_msg.lower()
                            ):
                                # Extraer año y mes del período posterior del mensaje
                                match = re.search(r"(\d{4})-(\d{1,2})", error_msg)
                                if match:
                                    anio_posterior = int(match.group(1))
                                    mes_posterior = int(match.group(2))
                                    raise VerificacionSaldosPeriodoPosteriorCerradoError(
                                        anio_posterior=anio_posterior,
                                        mes_posterior=mes_posterior,
                                    )
                            else:
                                raise VerificacionSaldosPeriodoCerradoError(
                                    anio=anio, mes=mes
                                )

                        # Si no es un error conocido, lanzar error SQL genérico (VERIFSAL_010)
                        raise VerificacionSaldosErrorSQLError(mensaje=error_msg)
                    except IntegrityError as e:
                        # Errores de integridad también se manejan como errores SQL
                        raise VerificacionSaldosErrorSQLError(mensaje=str(e))
                    except Exception as e:
                        # Cualquier otro error de base de datos
                        raise VerificacionSaldosErrorSQLError(mensaje=str(e))

                # Después de ejecutar la función, consultar desde el modelo usando ORM
                resultados = TmpSaldosVerificacion.objects.filter(
                    identificador=identificador,
                    usuario_id=user.id,
                    anio=anio,
                    mes=mes,
                ).select_related("bodega", "producto")

                # Convertir a formato de respuesta
                data = []
                for resultado in resultados:
                    # Solo incluir si tiene ajuste (saldo_ajuste != 0)
                    if abs(resultado.saldo_ajuste) > 0.000001:
                        data.append(
                            {
                                "anio": resultado.anio,
                                "mes": resultado.mes,
                                "bodega": resultado.bodega_id,
                                "bodega_desc": resultado.bodega.descripcion,
                                "producto": resultado.producto_id,
                                "producto_desc": resultado.producto.descripcion,
                                "saldo_sistema": float(resultado.saldo_sistema),
                                "costo_sistema": float(resultado.costo_sistema),
                                "saldo_calculado": float(resultado.saldo_calculado),
                                "costo_calculado": float(resultado.costo_calculado),
                                "saldo_ajuste": float(resultado.saldo_ajuste),
                                "costo_ajuste": float(resultado.costo_ajuste),
                            }
                        )

            return {
                "message": "Verificación realizada",
                "data": data,
            }

        except (
            TmpSaldosVerificacionPermissionError,
            VerificacionSaldosAnioInvalidoError,
            VerificacionSaldosMesInvalidoError,
            VerificacionSaldosBodegasInvalidasError,
            VerificacionSaldosProductoInvalidoError,
            VerificacionSaldosIdentificadorInvalidoError,
            VerificacionSaldosPeriodoNoExisteError,
            VerificacionSaldosPeriodoCerradoError,
            VerificacionSaldosPeriodoPosteriorCerradoError,
            VerificacionSaldosErrorSQLError,
        ):
            # Re-lanzar errores conocidos
            raise
        except Exception as e:
            # Capturar cualquier error inesperado (VERIFSAL_999)
            raise VerificacionSaldosErrorInesperadoError(mensaje=str(e)) from e
