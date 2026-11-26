import json
import logging
from typing import List

from django.conf import settings
from django.contrib.contenttypes.fields import GenericRelation
from django.contrib.contenttypes.models import ContentType
from django.db import DEFAULT_DB_ALIAS, models
from django.db.models import Q, QuerySet
from django.db.utils import ProgrammingError
from django.utils.encoding import smart_str
from django.utils.translation import gettext_lazy as _
from model_utils import Choices

from ewoa.core.utils.exporter_excel_pdf import ExportarColumnaProp

logger = logging.getLogger(__name__)


def _reset_audit_target_connection(target_db: str | None) -> None:
    if not target_db:
        return
    try:
        from ewoa.users.utils import reset_company_db_connection

        reset_company_db_connection(target_db)
    except Exception:
        pass


class LogEntryManager(models.Manager):
    """
    Custom manager for the :py:class:`LogEntry` model.
    """

    def log_create(self, instance, **kwargs):
        """
        Helper method to create a new log entry. This method automatically populates some fields when no explicit value
        is given.
        :param instance: The model instance to log a change for.
        :type instance: Model
        :param kwargs: Field overrides for the :py:class:`LogEntry` object.
        :return: The new log entry or `None` if there were no changes.
        :rtype: LogEntry
        """
        from .registry import auditlog

        changes = kwargs.get("changes", None)
        pk = self._get_pk_value(instance)
        human_identification_field = auditlog.get_human_identification_field(
            type(instance)
        )

        if changes is not None:
            try:
                kwargs.setdefault(
                    "content_type", ContentType.objects.get_for_model(instance)
                )
                kwargs.setdefault("object_pk", pk)
                kwargs.setdefault("object_repr", smart_str(instance))
                kwargs.setdefault("tabla", type(instance).__name__)

                human_identification_value = None
                if human_identification_field:
                    human_identification_value = getattr(
                        instance, human_identification_field, None
                    )
                if not human_identification_value:
                    human_identification_value = str(pk)
                kwargs.setdefault("human_identification", human_identification_value)

                if isinstance(pk, int):
                    kwargs.setdefault("object_id", pk)

                get_additional_data = getattr(instance, "get_additional_data", None)
                if callable(get_additional_data):
                    kwargs.setdefault("additional_data", get_additional_data())

                target_db = self._resolve_audit_target_db(instance, kwargs)

                if kwargs.get("action", None) is LogEntry.ACTIONS.create:
                    qs = self.using(target_db) if target_db else self
                    if (
                        kwargs.get("object_id", None) is not None
                        and qs.filter(
                            content_type=kwargs.get("content_type"),
                            object_id=kwargs.get("object_id"),
                        ).exists()
                    ):
                        qs.filter(
                            content_type=kwargs.get("content_type"),
                            object_id=kwargs.get("object_id"),
                        ).delete()
                    else:
                        qs.filter(
                            content_type=kwargs.get("content_type"),
                            object_pk=kwargs.get("object_pk", ""),
                        ).delete()

                if "actor" not in kwargs:
                    from .middleware import threadlocal

                    audit_ctx = getattr(threadlocal, "auditlog", None) or {}
                    if audit_ctx.get("sin_actor_auditoria"):
                        pass
                    elif hasattr(threadlocal, "auditlog") and threadlocal.auditlog.get(
                        "user"
                    ):
                        user = threadlocal.auditlog["user"]
                        if hasattr(user, "is_authenticated"):
                            if hasattr(user, "_wrapped"):
                                user = user._wrapped
                            if user and user.is_authenticated:
                                kwargs["actor"] = user
                                target_db = (
                                    self._resolve_audit_target_db(instance, kwargs)
                                    or target_db
                                )

                if target_db:
                    return self.using(target_db).create(**kwargs)
                return self.create(**kwargs)
            except ProgrammingError as exc:
                if "audit_logentry" in str(exc) and "does not exist" in str(exc):
                    logger.debug(
                        "Audit omitido: audit_logentry aún no existe en BD tenant "
                        "(migrate en curso)"
                    )
                    _reset_audit_target_connection(
                        self._resolve_audit_target_db(instance, kwargs)
                    )
                    return None
                raise
        return None

    def _resolve_audit_target_db(self, instance, kwargs):
        db = instance._state.db
        target_db = db if db not in (None, "", DEFAULT_DB_ALIAS) else None

        actor = kwargs.get("actor")
        actor_empresa_id = getattr(actor, "empresa_id", None) if actor else None
        if actor_empresa_id:
            try:
                from ewoa.core.services.company_db_resolver import get_company_db_name

                company_db = get_company_db_name(actor_empresa_id)
                if company_db:
                    target_db = company_db
            except Exception:
                pass
        return target_db

    def get_for_object(self, instance):
        """
        Get log entries for the specified model instance.
        :param instance: The model instance to get log entries for.
        :type instance: Model
        :return: QuerySet of log entries for the given model instance.
        :rtype: QuerySet
        """
        # Return empty queryset if the given model instance is not a model instance.
        if not isinstance(instance, models.Model):
            return self.none()

        content_type = ContentType.objects.get_for_model(instance.__class__)
        pk = self._get_pk_value(instance)

        if isinstance(pk, int):
            return self.filter(content_type=content_type, object_id=pk)
        else:
            return self.filter(content_type=content_type, object_pk=smart_str(pk))

    def get_for_objects(self, queryset):
        """
        Get log entries for the objects in the specified queryset.
        :param queryset: The queryset to get the log entries for.
        :type queryset: QuerySet
        :return: The LogEntry objects for the objects in the given queryset.
        :rtype: QuerySet
        """
        if not isinstance(queryset, QuerySet) or queryset.count() == 0:
            return self.none()

        content_type = ContentType.objects.get_for_model(queryset.model)
        primary_keys = list(
            queryset.values_list(queryset.model._meta.pk.name, flat=True)
        )

        if isinstance(primary_keys[0], int):
            return (
                self.filter(content_type=content_type)
                .filter(Q(object_id__in=primary_keys))
                .distinct()
            )
        elif isinstance(queryset.model._meta.pk, models.UUIDField):
            primary_keys = [smart_str(pk) for pk in primary_keys]
            return (
                self.filter(content_type=content_type)
                .filter(Q(object_pk__in=primary_keys))
                .distinct()
            )
        else:
            return (
                self.filter(content_type=content_type)
                .filter(Q(object_pk__in=primary_keys))
                .distinct()
            )

    def get_for_model(self, model):
        """
        Get log entries for all objects of a specified type.
        :param model: The model to get log entries for.
        :type model: class
        :return: QuerySet of log entries for the given model.
        :rtype: QuerySet
        """
        # Return empty queryset if the given object is not valid.
        if not issubclass(model, models.Model):
            return self.none()

        content_type = ContentType.objects.get_for_model(model)

        return self.filter(content_type=content_type)

    def _get_pk_value(self, instance):
        """
        Get the primary key field value for a model instance.
        :param instance: The model instance to get the primary key for.
        :type instance: Model
        :return: The primary key value of the given model instance.
        """
        pk_field = instance._meta.pk.name
        pk = getattr(instance, pk_field, None)

        # Check to make sure that we got an pk not a model object.
        if isinstance(pk, models.Model):
            pk = self._get_pk_value(pk)
        return pk

    @property
    def display_name(self) -> str:
        return str(self)

    def __str__(self):
        return f"{self.changes} - {self.pk}"


class LogEntry(models.Model):
    ACTIONS = Choices(
        (0, "delete", _("delete")),
        (1, "update", _("update")),
        (2, "create", _("create")),
        (3, "custom", _("custom")),
    )

    action = models.PositiveSmallIntegerField(choices=ACTIONS, verbose_name=_("action"))
    changes = models.TextField(blank=True, verbose_name=_("change message"))
    actor = models.ForeignKey(
        to=settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        blank=True,
        null=True,
        related_name="+",
        verbose_name=_("actor"),
    )
    remote_addr = models.GenericIPAddressField(
        blank=True, null=True, verbose_name=_("remote address")
    )
    timestamp = models.DateTimeField(auto_now_add=True, verbose_name=_("timestamp"))

    additional_data = models.JSONField(
        blank=True, null=True, verbose_name=_("additional data")
    )
    human_identification = models.CharField(
        db_index=True,
        max_length=255,
        verbose_name=_("human identification"),
        blank=True,
    )
    tabla = models.CharField(
        db_index=True,
        max_length=255,
        verbose_name=_("tabla"),
        blank=True,
        default="",
    )

    content_type = models.ForeignKey(
        to="contenttypes.ContentType",
        on_delete=models.CASCADE,
        related_name="+",
        verbose_name=_("content type"),
        null=True,
        blank=True,
    )
    object_id = models.BigIntegerField(
        blank=True, db_index=True, null=True, verbose_name=_("object id")
    )
    object_pk = models.CharField(
        db_index=True, max_length=255, verbose_name=_("object pk"), blank=True
    )
    object_repr = models.TextField(verbose_name=_("object representation"), blank=True)

    objects = LogEntryManager()

    class Meta:
        ordering = ["-timestamp"]
        verbose_name = _("log entry")
        verbose_name_plural = _("log entries")

    @property
    def cambios_unidos(self):
        if self.changes:
            try:
                cambios_dict = json.loads(self.changes)
                formatted_changes = []

                for campo, cambio in cambios_dict.items():
                    # Ignorar valores None cuando la acción es Crear o Eliminar
                    if self.action == 2 and cambio[1] is not None:  # Crear
                        formatted_changes.append(f"{campo}: Nuevo valor: {cambio[1]}")
                    elif self.action == 0 and cambio[0] is not None:  # Eliminar
                        formatted_changes.append(f"{campo}: Eliminado: {cambio[0]}")
                    elif self.action == 1:  # Actualizar
                        if cambio[0] is not None and cambio[1] is not None:
                            formatted_changes.append(
                                f"{campo}: De: {cambio[0]} A: {cambio[1]}"
                            )
                        elif cambio[0] is None and cambio[1] is not None:
                            formatted_changes.append(
                                f"{campo}: Nuevo valor: {cambio[1]}"
                            )
                        elif cambio[1] is None and cambio[0] is not None:
                            formatted_changes.append(f"{campo}: Eliminado: {cambio[0]}")
                return ", ".join(formatted_changes)
            except json.JSONDecodeError:
                return self.changes
        else:
            return None

    @property
    def nombre_espanol(self):
        """Retorna el nombre en español del modelo"""
        return "Auditorías"

    @property
    def actor_username_sin_prefijo(self):
        """Username del actor sin prefijo de empresa, para exportación y listados."""
        if self.actor_id and self.actor:
            return (
                getattr(self.actor, "username_sin_prefijo", self.actor.username) or ""
            )
        return ""

    @classmethod
    def obtener_columnas_exportar(cls) -> List[ExportarColumnaProp]:
        return [
            ExportarColumnaProp(
                llave="human_identification",
                titulo="Código",
                ancho_porcentaje=10,
            ),
            ExportarColumnaProp(
                llave="actor_username_sin_prefijo", titulo="actor", ancho_porcentaje=10
            ),
            ExportarColumnaProp(
                llave="cambios_unidos", titulo="Cambios", ancho_porcentaje=40
            ),
            ExportarColumnaProp(llave="action", titulo="Acción", ancho_porcentaje=10),
            ExportarColumnaProp(llave="tabla", titulo="Tabla", ancho_porcentaje=15),
            ExportarColumnaProp(
                llave="object_id", titulo="Objeto id", ancho_porcentaje=10
            ),
            ExportarColumnaProp(
                llave="object_repr", titulo="Objeto Representación", ancho_porcentaje=10
            ),
            ExportarColumnaProp(
                llave="timestamp",
                titulo="Fecha",
                ancho_porcentaje=15,
                es_fecha=True,
            ),
        ]


class AuditlogHistoryRelation(GenericRelation):
    """
    A subclass of py:class:`django.contrib.contenttypes.fields.GenericRelation` that sets some default variables. This
    makes it easier to access Auditlog's log entries, for example in templates.
    By default this field will assume that your primary keys are numeric, simply because this is the most common case.
    However, if you have a non-integer primary key, you can simply pass ``pk_indexable=False`` to the constructor, and
    Auditlog will fall back to using a non-indexed text based field for this model.
    Using this field will not automatically register the model for automatic logging. This is done so you can be more
    flexible with how you use this field.
    :param pk_indexable: Whether the primary key for this model is not an :py:class:`int` or :py:class:`long`.
    :type pk_indexable: bool
    :param delete_related: By default, including a generic relation into a model will cause all related objects to be
        cascade-deleted when the parent object is deleted. Passing False to this overrides this behavior, retaining
        the full auditlog history for the object. Defaults to True, because that's Django's default behavior.
    :type delete_related: bool
    """

    def __init__(self, pk_indexable=True, delete_related=True, **kwargs):
        kwargs["to"] = LogEntry

        if pk_indexable:
            kwargs["object_id_field"] = "object_id"
        else:
            kwargs["object_id_field"] = "object_pk"

        kwargs["content_type_field"] = "content_type"
        self.delete_related = delete_related
        super().__init__(**kwargs)

    def bulk_related_objects(self, objs, using=DEFAULT_DB_ALIAS):
        """
        Return all objects related to ``objs`` via this ``GenericRelation``.
        """
        if self.delete_related:
            return super().bulk_related_objects(objs, using)

        # When deleting, Collector.collect() finds related objects using this
        # method.  However, because we don't want to delete these related
        # objects, we simply return an empty list.
        return []
