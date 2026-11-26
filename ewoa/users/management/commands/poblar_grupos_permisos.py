"""
Django management command para poblar grupos y permisos de prueba.

Uso:
    python manage.py poblar_grupos_permisos
"""

from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand
from django.db import transaction


class Command(BaseCommand):
    """Management command para poblar grupos y permisos de prueba."""

    help = "Crea grupos de prueba con permisos asignados para testing"

    def add_arguments(self, parser):
        """Agregar argumentos al comando."""
        parser.add_argument(
            "--limpiar",
            action="store_true",
            help="Eliminar grupos existentes antes de crear nuevos",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        """Ejecutar el comando."""
        limpiar = options.get("limpiar", False)

        if limpiar:
            self.stdout.write("🗑️  Eliminando grupos existentes...")
            Group.objects.all().delete()
            self.stdout.write(self.style.SUCCESS("✅ Grupos eliminados"))

        # Definir grupos con sus permisos
        grupos_config = [
            {
                "name": "Administradores",
                "description": "Grupo con todos los permisos del sistema",
                "permissions": "all",  # Todos los permisos
            },
            {
                "name": "Gerentes",
                "description": "Grupo con permisos de lectura y escritura en inventario y productos",
                "permissions": [
                    "inventory.view_producto",
                    "inventory.add_producto",
                    "inventory.change_producto",
                    "inventory.delete_producto",
                    "inventory.view_grupo",
                    "inventory.add_grupo",
                    "inventory.change_grupo",
                    "inventory.view_subgrupo",
                    "inventory.add_subgrupo",
                    "inventory.change_subgrupo",
                    "marketing.view_configuracionmarketing",
                    "marketing.change_configuracionmarketing",
                    "marketing.view_plantillamensajemarketing",
                    "marketing.add_plantillamensajemarketing",
                    "marketing.change_plantillamensajemarketing",
                    "marketing.view_reglacampania",
                    "marketing.add_reglacampania",
                    "marketing.change_reglacampania",
                    "marketing.view_cupon",
                    "marketing.change_cupon",
                    "marketing.view_visitacliente",
                    "marketing.add_visitacliente",
                    "marketing.view_enviomarketing",
                    "marketing.marketing_enviar",
                    "marketing.marketing_export",
                ],
            },
            {
                "name": "Vendedores",
                "description": "Grupo con permisos de lectura en productos y creación de documentos",
                "permissions": [
                    "inventory.view_producto",
                    "inventory.view_grupo",
                    "inventory.view_subgrupo",
                    "inventory.view_documento",
                    "inventory.add_documento",
                    "inventory.change_documento",
                    "marketing.view_cupon",
                    "marketing.change_cupon",
                    "marketing.view_visitacliente",
                    "marketing.add_visitacliente",
                ],
            },
            {
                "name": "Bodegueros",
                "description": "Grupo con permisos de gestión de bodegas y productos",
                "permissions": [
                    "inventory.view_bodega",
                    "inventory.add_bodega",
                    "inventory.change_bodega",
                    "inventory.view_producto",
                    "inventory.view_documento",
                    "inventory.change_documento",
                ],
            },
            {
                "name": "Contadores",
                "description": "Grupo con permisos de lectura en todos los módulos",
                "permissions": [
                    "inventory.view_producto",
                    "inventory.view_grupo",
                    "inventory.view_subgrupo",
                    "inventory.view_documento",
                    "inventory.view_bodega",
                    "common.view_tercero",
                    "common.view_vendedores",
                ],
            },
            {
                "name": "Auditores",
                "description": "Grupo con permisos de solo lectura para auditoría",
                "permissions": [
                    "inventory.view_producto",
                    "inventory.view_grupo",
                    "inventory.view_subgrupo",
                    "inventory.view_documento",
                    "inventory.view_bodega",
                    "common.view_tercero",
                    "audit.view_logentry",
                ],
            },
        ]

        grupos_creados = []
        grupos_existentes = []

        for grupo_config in grupos_config:
            nombre = grupo_config["name"]
            descripcion = grupo_config.get("description", "")
            permisos_config = grupo_config["permissions"]

            # Verificar si el grupo ya existe
            grupo, creado = Group.objects.get_or_create(name=nombre)

            if creado:
                self.stdout.write(self.style.SUCCESS(f"✅ Grupo '{nombre}' creado"))
                grupos_creados.append(nombre)
            else:
                self.stdout.write(
                    self.style.WARNING(
                        f"⚠️  Grupo '{nombre}' ya existe, actualizando permisos..."
                    )
                )
                grupos_existentes.append(nombre)

            # Asignar permisos
            if permisos_config == "all":
                # Asignar todos los permisos
                todos_permisos = Permission.objects.all()
                grupo.permissions.set(todos_permisos)
                self.stdout.write(
                    f"   📋 Asignados {todos_permisos.count()} permisos (todos)"
                )
            else:
                # Asignar permisos específicos
                permisos_ids = []
                permisos_no_encontrados = []

                for permiso_codename in permisos_config:
                    try:
                        # Buscar permiso por codename completo (app_label.codename)
                        if "." in permiso_codename:
                            app_label, codename = permiso_codename.split(".", 1)
                            permiso = Permission.objects.get(
                                content_type__app_label=app_label, codename=codename
                            )
                            permisos_ids.append(permiso.id)
                        else:
                            # Si no tiene punto, buscar solo por codename
                            permiso = Permission.objects.filter(
                                codename=permiso_codename
                            ).first()
                            if permiso:
                                permisos_ids.append(permiso.id)
                            else:
                                permisos_no_encontrados.append(permiso_codename)
                    except Permission.DoesNotExist:
                        permisos_no_encontrados.append(permiso_codename)

                if permisos_ids:
                    grupo.permissions.set(permisos_ids)
                    self.stdout.write(f"   📋 Asignados {len(permisos_ids)} permisos")

                if permisos_no_encontrados:
                    self.stdout.write(
                        self.style.WARNING(
                            f"   ⚠️  Permisos no encontrados: {', '.join(permisos_no_encontrados)}"
                        )
                    )

        # Resumen
        self.stdout.write("\n" + "=" * 60)
        self.stdout.write(self.style.SUCCESS("📊 RESUMEN"))
        self.stdout.write("=" * 60)
        self.stdout.write(f"✅ Grupos creados: {len(grupos_creados)}")
        if grupos_creados:
            for nombre in grupos_creados:
                self.stdout.write(f"   - {nombre}")

        if grupos_existentes:
            self.stdout.write(
                f"\n⚠️  Grupos existentes actualizados: {len(grupos_existentes)}"
            )
            for nombre in grupos_existentes:
                self.stdout.write(f"   - {nombre}")

        total_grupos = Group.objects.count()
        self.stdout.write(f"\n📈 Total de grupos en el sistema: {total_grupos}")
        self.stdout.write(
            self.style.SUCCESS("\n🎉 ¡Población de grupos y permisos completada!")
        )
