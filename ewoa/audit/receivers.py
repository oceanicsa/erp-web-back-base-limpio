import json


def log_create(sender, instance, created, **kwargs):
    """
    Signal receiver that creates a log entry when a model instance is first saved to the database.
    Direct use is discouraged, connect your model through :py:func:`auditlog.registry.register` instead.
    """
    if created:
        # Import moved inside to avoid circular import
        from .diff import model_instance_diff
        from .models import LogEntry

        changes = model_instance_diff(None, instance)

        LogEntry.objects.log_create(
            instance,
            action=LogEntry.ACTIONS.create,
            changes=json.dumps(changes),
        )


def log_update(sender, instance, **kwargs):
    """
    Signal receiver that creates a log entry when a model instance is changed and saved to the database.
    Direct use is discouraged, connect your model through :py:func:`auditlog.registry.register` instead.
    """
    if instance.pk is not None:
        try:
            db = getattr(instance._state, "db", None)
            qs = sender.objects
            if db:
                qs = qs.using(db)
            old = qs.get(pk=instance.pk)
        except sender.DoesNotExist:
            pass
        else:
            new = instance

            # Import moved inside to avoid circular import
            from .diff import model_instance_diff
            from .models import LogEntry

            changes = model_instance_diff(old, new)

            # Log an entry only if there are changes
            if changes:
                LogEntry.objects.log_create(
                    instance,
                    action=LogEntry.ACTIONS.update,
                    changes=json.dumps(changes),
                )


def log_delete(sender, instance, **kwargs):
    """
    Signal receiver that creates a log entry when a model instance is deleted from the database.
    Direct use is discouraged, connect your model through :py:func:`auditlog.registry.register` instead.
    """
    if instance.pk is not None:
        # Import moved inside to avoid circular import
        from .diff import model_instance_diff
        from .models import LogEntry

        changes = model_instance_diff(instance, None)

        LogEntry.objects.log_create(
            instance,
            action=LogEntry.ACTIONS.delete,
            changes=json.dumps(changes),
        )
