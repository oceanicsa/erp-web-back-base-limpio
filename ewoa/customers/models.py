from django.db import models


# Create your models here.
class Client(models.Model):
    name = models.CharField(max_length=100)
    paid_until = models.DateField()
    on_trial = models.BooleanField()
    created_on = models.DateField(auto_now_add=True)

    # default true, schema will be automatically created and synced when it is saved
    # auto_create_schema = True

    class Meta:
        app_label = "customers"

    def __str__(self):
        return f"{self.name} - {self.paid_until}"

    @property
    def display_name(self) -> str:
        return str(self)
