from django.db import models


class Base64Field(models.TextField):
    def __init__(self, *args, **kwargs):
        # Establecer max_length por defecto si no se proporciona
        max_length = kwargs.get("max_length", 3145728)  # 3MB por defecto
        kwargs["max_length"] = max_length
        super().__init__(*args, **kwargs)
