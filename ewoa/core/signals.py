"""
Signals para el manejo automático de bases de datos de suscriptores.
"""

import logging

from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from ewoa.core.models.suscriptor import SuscriptorEmpresa
from ewoa.core.services.database_service import DatabaseService

logger = logging.getLogger(__name__)


@receiver(post_save, sender=SuscriptorEmpresa)
def crear_base_datos_empresa(sender, instance, created, **kwargs):
    """
    Signal que se ejecuta cuando se crea una nueva SuscriptorEmpresa.
    Crea automáticamente la base de datos para la empresa con todas las migraciones.
    También guarda la empresa en la base de datos principal para registro centralizado.
    Envía correo de bienvenida con credenciales.
    """
    if not created:
        return  # Solo ejecutar cuando se crea una nueva empresa

    try:
        logger.info(f"Iniciando creación de base de datos para empresa: {instance.nit}")

        # Ejecutar la creación de la base de datos SOLO después de que la transacción
        # haya sido confirmada exitosamente para evitar problemas de rollback.
        def _create_db():
            result = DatabaseService().crear_base_datos_empresa(instance)

            if result["success"]:
                logger.info(
                    f"Base de datos creada exitosamente para empresa: {instance.nit}"
                )

                # Guardar la empresa en la base de datos principal para registro centralizado
                try:
                    DatabaseService().guardar_empresa_en_bd_principal(instance)
                    logger.info(
                        f"Empresa guardada en base de datos principal: {instance.nit}"
                    )
                except Exception as e:
                    logger.error(
                        f"Error al guardar empresa en BD principal {instance.nit}: {str(e)}"
                    )

                # Enviar correo de bienvenida después de crear la BD exitosamente
                try:
                    # Obtener las credenciales reales del usuario creado
                    credenciales_admin = result.get("credentials", {})
                    correo_enviado = instance._enviar_correo_bienvenida_empresa(
                        credenciales_admin
                    )
                    if correo_enviado:
                        logger.info(
                            f"Correo de bienvenida enviado exitosamente para empresa: {instance.nit}"
                        )
                    else:
                        logger.warning(
                            f"No se pudo enviar correo de bienvenida para empresa: {instance.nit}"
                        )
                except Exception as e:
                    logger.error(
                        f"Error al enviar correo de bienvenida para empresa {instance.nit}: {str(e)}"
                    )
                    # No lanzar excepción para no interrumpir el flujo

            else:
                error_msg = result.get("error", "Error desconocido")
                logger.error(
                    f"Error al crear base de datos para empresa: {instance.nit} - {error_msg}"
                )

        transaction.on_commit(_create_db)

    except Exception as e:
        logger.error(
            f"Error al crear base de datos para empresa {instance.nit}: {str(e)}"
        )
        # No lanzar la excepción para no interrumpir el flujo de creación de la empresa
        # pero registrar el error para debugging


@receiver(post_delete, sender=SuscriptorEmpresa)
def eliminar_base_datos_empresa(sender, instance, **kwargs):
    """
    Signal que se ejecuta cuando se elimina físicamente una SuscriptorEmpresa.
    Elimina la base de datos correspondiente.
    """
    try:
        logger.info(
            f"Iniciando eliminación de base de datos para empresa: {instance.nit}"
        )

        def _drop_db():
            success = DatabaseService().eliminar_base_datos_empresa(instance)

            if success:
                logger.info(
                    f"Base de datos eliminada exitosamente para empresa: {instance.nit}"
                )
            else:
                logger.error(
                    f"Error al eliminar base de datos para empresa: {instance.nit}"
                )

        transaction.on_commit(_drop_db)

    except Exception as e:
        logger.error(
            f"Error al eliminar base de datos para empresa {instance.nit}: {str(e)}"
        )
        # No lanzar la excepción para no interrumpir el flujo
