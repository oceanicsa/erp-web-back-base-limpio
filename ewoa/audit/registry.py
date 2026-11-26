from django.db.models import Model
from django.db.models.signals import post_delete, post_save, pre_save


class AuditlogModelRegistry(object):
    """
    A registry that keeps track of the models that use Auditlog to track changes.
    """

    def __init__(self, create=True, update=True, delete=True, custom=None):
        # Import moved inside to avoid circular import
        from .receivers import log_create, log_delete, log_update

        self._registry = {}
        self._signals = {}

        if create:
            self._signals[post_save] = log_create
        if update:
            self._signals[pre_save] = log_update  # type: ignore[assignment]
        if delete:
            self._signals[post_delete] = log_delete  # type: ignore[assignment]

        if custom is not None:
            self._signals.update(custom)

    def register(
        self,
        model=None,
        include_fields=None,
        exclude_fields=None,
        mapping_fields=None,
        human_identification_field=None,
    ):
        """
        Register a model with auditlog. Auditlog will then track mutations on this model's instances.
        :param model: The model to register.
        :type model: Model
        :param include_fields: The fields to include. Implicitly excludes all other fields.
        :type include_fields: list
        :param exclude_fields: The fields to exclude. Overrides the fields to include.
        :type exclude_fields: list
        """

        if include_fields is None:
            include_fields = []

        if exclude_fields is None:
            exclude_fields = []

        if mapping_fields is None:
            mapping_fields = {}

        if human_identification_field is None:
            human_identification_field = "codigo"

        def registrar(cls):
            """Register models for a given class."""
            if not issubclass(cls, Model):
                raise TypeError("Supplied model is not a valid model.")

            self._registry[cls] = {
                "include_fields": include_fields,
                "exclude_fields": exclude_fields,
                "mapping_fields": mapping_fields,
                "human_identification_field": human_identification_field,
            }
            self._connect_signals(cls)

            # We need to return the class, as the decorator is basically
            # syntactic sugar for:
            # MyClass = auditlog.register(MyClass)
            return cls

        if model is None:
            # If we're being used as a decorator, return a callable with the
            # wrapper.
            return lambda cls: registrar(cls)
        else:
            # Otherwise, just register the model.
            registrar(model)

    def contains(self, model):
        """
        Check if a model is registered with auditlog.
        :param model: The model to check.
        :type model: Model
        :return: Whether the model has been registered.
        :rtype: bool
        """
        return model in self._registry

    def unregister(self, model):
        """
        Unregister a model with auditlog. This will not affect the database.
        :param model: The model to unregister.
        :type model: Model
        """
        try:
            del self._registry[model]
        except KeyError:
            pass
        else:
            self._disconnect_signals(model)

    def _connect_signals(self, model):
        """
        Connect signals for the model.
        """
        for signal, receiver in self._signals.items():
            signal.connect(
                receiver, sender=model, dispatch_uid=self._dispatch_uid(signal, model)
            )

    def _disconnect_signals(self, model):
        """
        Disconnect signals for the model.
        """
        for signal in self._signals:
            signal.disconnect(
                sender=model, dispatch_uid=self._dispatch_uid(signal, model)
            )

    def _dispatch_uid(self, signal, model):
        """
        Generate a dispatch_uid.
        """
        return (self.__class__, model, signal)

    def get_model_fields(self, model):
        return {
            "include_fields": self._registry[model]["include_fields"],
            "exclude_fields": self._registry[model]["exclude_fields"],
            "mapping_fields": self._registry[model]["mapping_fields"],
        }

    def get_human_identification_field(self, model):
        return self._registry[model]["human_identification_field"]


auditlog = AuditlogModelRegistry()
