from django.contrib.auth.models import BaseUserManager

from ewoa.core.middleware import get_current_user


class UserManager(BaseUserManager):
    """
    Manager personalizado para el modelo User que filtra usuarios por empresa.
    """

    def get_queryset(self):
        """
        Filtra automáticamente los usuarios por empresa del usuario actual.
        """
        queryset = super().get_queryset()

        # Obtener el usuario actual del middleware
        current_user = get_current_user()

        # No mostrar usuarios marcados como eliminados (soft delete)
        queryset = queryset.filter(is_deleted=False)

        # Si no hay usuario autenticado o es superusuario, mostrar todos
        if not current_user or current_user.is_superuser:
            return queryset

        # Filtrar por empresa_id (evita DoesNotExist si la FK está huérfana)
        empresa_id = getattr(current_user, "empresa_id", None)
        if empresa_id:
            return queryset.filter(empresa_id=empresa_id)

        # Si no tiene empresa, mostrar solo usuarios sin empresa
        return queryset.filter(empresa__isnull=True)

    def create_user(self, username, email, password=None, **extra_fields):
        """
        Crea un usuario normal con asignación automática de empresa.
        """
        if not username:
            raise ValueError("El nombre de usuario es obligatorio")
        if not email:
            raise ValueError("El email es obligatorio")

        # Asignar empresa automáticamente si no se especifica
        if not extra_fields.get("empresa") and not extra_fields.get("empresa_id"):
            current_user = get_current_user()
            empresa_id = (
                getattr(current_user, "empresa_id", None) if current_user else None
            )
            if empresa_id:
                extra_fields["empresa_id"] = empresa_id

        email = self.normalize_email(email)
        user = self.model(username=username, email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, username, email, password=None, **extra_fields):
        """
        Crea un superusuario.
        """
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")

        return self.create_user(username, email, password, **extra_fields)


class AllUsersManager(BaseUserManager):
    """
    Manager que muestra todos los usuarios sin filtrar por empresa.
    Incluye soft-deleted; filtrar con is_deleted=False cuando solo interesen vigentes.
    """

    def get_queryset(self):
        """Retorna todos los usuarios sin filtrar por empresa ni por is_deleted."""
        return super().get_queryset()
