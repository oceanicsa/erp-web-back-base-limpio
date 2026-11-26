import abc

from django.db import models


# This allows to use abc on abstract models
class AbstractModelMeta(abc.ABCMeta, type(models.Model)):  # type: ignore[misc]
    pass
