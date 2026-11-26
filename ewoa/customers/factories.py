import factory
from factory.django import DjangoModelFactory

from .models import Client


class ClientFactory(DjangoModelFactory):
    domain_url = factory.Faker("domain_name")
    schema_name = name = factory.Faker("user_name")

    class Meta:
        model = Client
        # django_get_or_create = ["schema_name"]
