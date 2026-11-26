"""Comando para verificar si los usuarios se están guardando correctamente en las bitácoras."""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db.models import Count, Q
from django.utils import timezone

from ewoa.audit.models import LogEntry

User = get_user_model()


class Command(BaseCommand):
    help = "Verifica si los usuarios se están guardando correctamente en las bitácoras"

    def add_arguments(self, parser):
        parser.add_argument(
            "--ultimos",
            type=int,
            default=10,
            help="Número de registros recientes a mostrar (default: 10)",
        )
        parser.add_argument(
            "--dias",
            type=int,
            default=7,
            help="Número de días hacia atrás para analizar (default: 7)",
        )
        parser.add_argument(
            "--crear-prueba",
            action="store_true",
            help="Crea un registro de prueba en la bitácora",
        )

    def handle(self, *args, **options):
        ultimos = options["ultimos"]
        dias = options["dias"]
        crear_prueba = options["crear_prueba"]

        self.stdout.write(self.style.SUCCESS("=" * 80))
        self.stdout.write(self.style.SUCCESS("VERIFICACIÓN DE BITÁCORAS - USUARIOS"))
        self.stdout.write(self.style.SUCCESS("=" * 80))
        self.stdout.write("")

        # Crear registro de prueba si se solicita
        if crear_prueba:
            self.crear_registro_prueba()

        # Estadísticas generales
        self.mostrar_estadisticas_generales(dias)

        # Últimos registros
        self.mostrar_ultimos_registros(ultimos)

        # Registros sin usuario
        self.mostrar_registros_sin_usuario(dias)

        # Registros con usuario
        self.mostrar_registros_con_usuario(dias)

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("=" * 80))
        self.stdout.write(self.style.SUCCESS("VERIFICACIÓN COMPLETADA"))
        self.stdout.write(self.style.SUCCESS("=" * 80))

    def crear_registro_prueba(self):
        """Crea un registro de prueba en la bitácora."""
        self.stdout.write(self.style.WARNING("Creando registro de prueba..."))
        try:
            # Obtener el primer usuario disponible
            usuario = User.objects.first()
            if not usuario:
                self.stdout.write(
                    self.style.ERROR(
                        "No hay usuarios en el sistema para crear la prueba"
                    )
                )
                return

            log_entry = LogEntry.objects.create(
                action=LogEntry.ACTIONS.custom,
                changes=f"Registro de prueba creado por comando - Usuario: {usuario.username}",
                actor=usuario,
                human_identification=f"PRUEBA-{timezone.now().strftime('%Y%m%d%H%M%S')}",
                tabla="Prueba",
                object_repr="Registro de Prueba",
            )

            self.stdout.write(
                self.style.SUCCESS(
                    f"✓ Registro de prueba creado: ID={log_entry.id}, Actor={log_entry.actor.username if log_entry.actor else 'None'}"
                )
            )
        except Exception as e:
            self.stdout.write(
                self.style.ERROR(f"Error al crear registro de prueba: {e}")
            )

    def mostrar_estadisticas_generales(self, dias):
        """Muestra estadísticas generales de las bitácoras."""
        self.stdout.write(self.style.SUCCESS("📊 ESTADÍSTICAS GENERALES"))
        self.stdout.write("-" * 80)

        fecha_limite = timezone.now() - timedelta(days=dias)

        total = LogEntry.objects.filter(timestamp__gte=fecha_limite).count()
        con_usuario = LogEntry.objects.filter(
            timestamp__gte=fecha_limite, actor__isnull=False
        ).count()
        sin_usuario = LogEntry.objects.filter(
            timestamp__gte=fecha_limite, actor__isnull=True
        ).count()

        porcentaje_con_usuario = (con_usuario / total * 100) if total > 0 else 0
        porcentaje_sin_usuario = (sin_usuario / total * 100) if total > 0 else 0

        self.stdout.write(f"Período analizado: Últimos {dias} días")
        self.stdout.write(f"Total de registros: {total}")
        self.stdout.write(
            self.style.SUCCESS(
                f"  ✓ Con usuario: {con_usuario} ({porcentaje_con_usuario:.2f}%)"
            )
        )
        self.stdout.write(
            self.style.WARNING(
                f"  ✗ Sin usuario: {sin_usuario} ({porcentaje_sin_usuario:.2f}%)"
            )
        )
        self.stdout.write("")

    def mostrar_ultimos_registros(self, ultimos):
        """Muestra los últimos registros de bitácora."""
        self.stdout.write(self.style.SUCCESS(f"📋 ÚLTIMOS {ultimos} REGISTROS"))
        self.stdout.write("-" * 80)

        registros = LogEntry.objects.select_related("actor").order_by("-timestamp")[
            :ultimos
        ]

        if not registros.exists():
            self.stdout.write(self.style.WARNING("No hay registros en la bitácora"))
            return

        # Contar registros con y sin usuario
        con_usuario = sum(1 for r in registros if r.actor)
        sin_usuario = sum(1 for r in registros if not r.actor)

        self.stdout.write(
            f"Resumen: {con_usuario} con usuario, {sin_usuario} sin usuario"
        )
        self.stdout.write("")

        for registro in registros:
            actor_info = (
                f"{registro.actor.username} (ID: {registro.actor.id})"
                if registro.actor
                else "❌ SIN USUARIO"
            )
            estado = (
                self.style.SUCCESS("✓") if registro.actor else self.style.ERROR("✗")
            )

            accion_display = dict(LogEntry.ACTIONS).get(registro.action, "Desconocido")

            # Calcular tiempo transcurrido
            tiempo_transcurrido = timezone.now() - registro.timestamp
            if tiempo_transcurrido.days > 0:
                tiempo_str = f"Hace {tiempo_transcurrido.days} días"
            elif tiempo_transcurrido.seconds > 3600:
                horas = tiempo_transcurrido.seconds // 3600
                tiempo_str = f"Hace {horas} horas"
            elif tiempo_transcurrido.seconds > 60:
                minutos = tiempo_transcurrido.seconds // 60
                tiempo_str = f"Hace {minutos} minutos"
            else:
                tiempo_str = "Hace unos segundos"

            self.stdout.write(
                f"{estado} ID: {registro.id:6d} | "
                f"Fecha: {registro.timestamp.strftime('%Y-%m-%d %H:%M:%S')} ({tiempo_str}) | "
                f"Actor: {actor_info} | "
                f"Acción: {accion_display} | "
                f"Tabla: {registro.tabla[:20]}"
            )
        self.stdout.write("")

    def mostrar_registros_sin_usuario(self, dias):
        """Muestra registros que no tienen usuario asignado."""
        self.stdout.write(self.style.WARNING("⚠️  REGISTROS SIN USUARIO"))
        self.stdout.write("-" * 80)

        fecha_limite = timezone.now() - timedelta(days=dias)
        registros_sin_usuario = LogEntry.objects.filter(
            timestamp__gte=fecha_limite, actor__isnull=True
        ).order_by("-timestamp")[:10]

        if not registros_sin_usuario.exists():
            self.stdout.write(self.style.SUCCESS("✓ No hay registros sin usuario"))
        else:
            self.stdout.write(
                self.style.WARNING(
                    f"Se encontraron {registros_sin_usuario.count()} registros sin usuario (mostrando 10 más recientes):"
                )
            )
            for registro in registros_sin_usuario:
                accion_display = dict(LogEntry.ACTIONS).get(
                    registro.action, "Desconocido"
                )
                self.stdout.write(
                    f"  ✗ ID: {registro.id} | "
                    f"Fecha: {registro.timestamp.strftime('%Y-%m-%d %H:%M:%S')} | "
                    f"Acción: {accion_display} | "
                    f"Tabla: {registro.tabla} | "
                    f"Cambios: {registro.changes[:50] if registro.changes else 'N/A'}..."
                )
        self.stdout.write("")

    def mostrar_registros_con_usuario(self, dias):
        """Muestra estadísticas de usuarios más activos."""
        self.stdout.write(self.style.SUCCESS("👥 USUARIOS MÁS ACTIVOS"))
        self.stdout.write("-" * 80)

        fecha_limite = timezone.now() - timedelta(days=dias)
        usuarios_activos = (
            LogEntry.objects.filter(timestamp__gte=fecha_limite, actor__isnull=False)
            .values("actor__username", "actor__id")
            .annotate(total=Count("id"))
            .order_by("-total")[:10]
        )

        if not usuarios_activos.exists():
            self.stdout.write(self.style.WARNING("No hay registros con usuario"))
        else:
            for item in usuarios_activos:
                self.stdout.write(
                    f"  ✓ {item['actor__username']} (ID: {item['actor__id']}): "
                    f"{item['total']} registros"
                )
        self.stdout.write("")
