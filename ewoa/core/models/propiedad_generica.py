from django.core.exceptions import ValidationError
from django.db import models
from django.utils.text import slugify
from django.utils.translation import gettext_lazy as _

from ewoa.audit.registry import auditlog


@auditlog.register()
class PropiedadGenericaGrupoOpciones(models.Model):
    """
    ChoiceGroup objects have two fields: a *name* ``CharField`` and *choices*,
    a ``ManyToManyField`` to :class:`GenericPropertyChoice`.
    """

    codigo = models.SlugField(_("name"), unique=True, max_length=100)
    descripcion = models.TextField(_("descripcion"), max_length=500, blank=True)
    seleccion_multiple = models.BooleanField(_("es selección múltiple"), default=False)

    class Meta:
        app_label = "core"
        ordering = ["codigo"]
        verbose_name = _("grupo de opciones de propiedad genérica")
        verbose_name_plural = _("grupos de opciones de propiedades genéricas")

    def __str__(self):
        return self.codigo

    @property
    def display_name(self) -> str:
        return str(self)


@auditlog.register()
class PropiedadGenericaOpcion(models.Model):
    """
    These are the available choices for the enduser when
    the field type is Select or Select multiple.
    Choices with the same name should be reused in different Choice Groups (m2m)
    instead of creating repeated values.
    """

    valor = models.CharField(_("valor"), db_index=True, max_length=50)
    grupo = models.ForeignKey(
        to=PropiedadGenericaGrupoOpciones,
        on_delete=models.CASCADE,
        verbose_name=_("grupo"),
    )

    class Meta:
        app_label = "core"
        ordering = ["valor"]
        unique_together = [("valor", "grupo")]
        verbose_name = _("opción de propiedad genérica")
        verbose_name_plural = _("opciones de propiedades genéricas")

    def __str__(self):
        return self.valor

    @property
    def display_name(self) -> str:
        return str(self)


@auditlog.register()
class PropiedadGenerica(models.Model):
    TYPE_BOOL = "bool"
    TYPE_DATE = "date"
    TYPE_INT = "int"
    TYPE_FLOAT = "float"
    TYPE_TEXT = "text"
    TYPE_CHOICE = "choice"

    CHOICES = [
        (TYPE_BOOL, _("True / False")),
        (TYPE_DATE, _("Date")),
        (TYPE_INT, _("Integer")),
        (TYPE_FLOAT, _("Decimal")),
        (TYPE_TEXT, _("Text")),
        (TYPE_CHOICE, _("List")),
    ]
    codigo = models.SlugField(_("código"), max_length=50)
    descripcion = models.TextField(_("descripción"), max_length=500, blank=True)
    # The slug is used to store the field as the key in the JSON Field
    slug = models.SlugField(
        _("slug"),
        max_length=50,
        db_index=True,
        unique=True,
        blank=True,
        help_text=_("etiqueta corta única"),
    )
    tipo_campo = models.CharField(
        _("tipo de campo"), max_length=50, blank=False, choices=CHOICES
    )
    valor = models.CharField(_("valor inicial"), max_length=300, blank=True)
    grupo_opciones = models.ForeignKey(
        PropiedadGenericaGrupoOpciones,
        verbose_name=_("grupo de opciones"),
        blank=True,
        null=True,
        on_delete=models.SET_NULL,
    )
    requerido = models.BooleanField(_("requerido"), default=False)

    class Meta:
        app_label = "core"
        ordering = ["codigo"]
        verbose_name = _("propiedad genérica")
        verbose_name_plural = _("propiedades genéricas")

    def __str__(self):
        return self.codigo

    @property
    def display_name(self) -> str:
        return str(self)

    def save(self, *args, **kwargs):
        """
        Saves the Attribute and auto-generates a slug field if one wasn't
        provided.
        """
        if not self.slug:
            self.slug = slugify(self.codigo)
        self.full_clean()
        super().save(*args, **kwargs)

    def clean(self):
        """
        Validates the attribute.  Will raise ``ValidationError`` if
        the attribute's datatype is *TYPE_CHOICE* and choice_group is not set,
        or if the attribute is not *TYPE_CHOICE* and the choice_group is set.
        """
        if self.tipo_campo == self.TYPE_CHOICE and not self.grupo_opciones:
            raise ValidationError(
                _(
                    "Debes configurar el grupo de opciones para los atributos de opción múltiple"
                )
            )

        if self.tipo_campo != self.TYPE_CHOICE and self.grupo_opciones:
            raise ValidationError(
                _(
                    "Solo puedes asignar un grupo de opciones a atributos de opción múltiple"
                )
            )
