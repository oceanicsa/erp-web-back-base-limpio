from typing import Any, Sequence

import factory
from django.contrib.auth import get_user_model
from factory.django import DjangoModelFactory, Password


class UserFactory(DjangoModelFactory):

    username = factory.Faker("user_name")
    email = factory.Faker("email")
    name = factory.Faker("name")

    @factory.post_generation
    def password(self, create: bool, extracted: Sequence[Any], **kwargs):
        self.password = (
            extracted
            if extracted
            else Password(
                "password",
            )
        )

    class Meta:
        model = get_user_model()
        django_get_or_create = ["username"]


class AdminFactory(UserFactory):
    is_superuser = True
    is_staff = True
