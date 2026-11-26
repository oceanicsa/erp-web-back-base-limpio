"""
Django management command para crear un superadmin por defecto.

Uso:
    python manage.py crear_superadmin
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

User = get_user_model()


class Command(BaseCommand):
    """Management command para crear un superadmin por defecto."""

    help = "Crea un superadmin por defecto (solo si no existe ningún superadmin)"

    def handle(self, *args, **options):
        """Ejecutar el comando."""
        # Verificar si ya existe algún superadmin
        # Crear superadmin por defecto
        username = "admin"
        email = "admin@gmail.com"
        password = "ocsxxi"

        # Verificar si el usuario ya existe
        if User.objects.filter(email=email).exists():
            self.stdout.write(
                self.style.WARNING(
                    f"⚠️  El usuario {email} ya existe. Actualizando a superadmin..."
                )
            )
            user = User.objects.get(email=email)
            user.is_superuser = True
            user.is_staff = True
            user.set_password(password)
            user.save()
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Usuario {username} actualizado a superadmin exitosamente"
                )
            )
        else:
            User.objects.create_superuser(
                username=username,
                email=email,
                password=password,
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Superadmin creado exitosamente!\n"
                    f"   Username: {username}\n"
                    f"   Email: {email}\n"
                    f"   Password: {password}"
                )
            )

        username = "braulio"
        email = "braulioosoriomartinez@gmail.com"
        password = "ocsxxi"

        # Verificar si el usuario ya existe
        if User.objects.filter(email=email).exists():
            self.stdout.write(
                self.style.WARNING(
                    f"⚠️  El usuario {email} ya existe. Actualizando a superadmin..."
                )
            )
            user = User.objects.get(email=email)
            user.is_superuser = True
            user.is_staff = True
            user.set_password(password)
            user.save()
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Usuario {username} actualizado a superadmin exitosamente"
                )
            )
        else:
            User.objects.create_superuser(
                username=username,
                email=email,
                password=password,
            )
            self.stdout.write(
                self.style.SUCCESS(
                    f"✅ Superadmin creado exitosamente!\n"
                    f"   Username: {username}\n"
                    f"   Email: {email}\n"
                    f"   Password: {password}"
                )
            )
