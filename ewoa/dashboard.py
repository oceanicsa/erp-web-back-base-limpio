"""
This file was generated with the customdashboard management command and
contains the class for the main dashboard.

To activate your index dashboard add the following to your settings.py::
    GRAPPELLI_INDEX_DASHBOARD = 'app.dashboard.CustomIndexDashboard'
"""

from django.utils.translation import gettext_lazy as _
from grappelli.dashboard import Dashboard, modules


class CustomIndexDashboard(Dashboard):

    def init_with_context(self, context):

        self.children.append(
            modules.Group(
                title=_("admin").upper(),
                column=1,
                collapsible=True,
                children=[
                    modules.ModelList(
                        collapsible=True,
                        column=1,
                        css_classes=("collapse closed",),
                        models=(
                            "django.contrib.auth.*",
                            "ewoa.users.*",
                        ),
                    ),
                    modules.ModelList(
                        collapsible=True,
                        column=1,
                        css_classes=("collapse closed",),
                        models=("constance.*",),
                    ),
                    modules.ModelList(
                        collapsible=True,
                        column=1,
                        css_classes=("collapse closed",),
                        models=("ewoa.audit.*",),
                    ),
                ],
            )
        )

        self.children.append(
            modules.Group(
                title=_("core").upper(),
                column=2,
                collapsible=True,
                children=[
                    modules.ModelList(
                        collapsible=True,
                        column=2,
                        css_classes=("collapse closed",),
                        models=("ewoa.core.*",),
                        exclude=(
                            "ewoa.core.models.referencias_y_items.*",
                            "ewoa.core.models.tercero.*",
                        ),
                    ),
                ],
            )
        )
        self.children.append(
            modules.Group(
                title="Terceros",
                column=3,
                collapsible=True,
                children=[
                    modules.ModelList(
                        collapsible=True,
                        column=2,
                        css_classes=("collapse closed",),
                        models=("ewoa.core.models.tercero.*",),
                    ),
                ],
            )
        )
        self.children.append(
            modules.Group(
                title="Productos (experimental)",
                column=3,
                collapsible=True,
                children=[
                    modules.ModelList(
                        collapsible=True,
                        column=2,
                        css_classes=("collapse closed",),
                        models=("ewoa.core.models.referencias_y_items.*",),
                    ),
                ],
            )
        )
        self.children.append(
            modules.ModelList(
                "Inventario",
                collapsible=True,
                column=3,
                css_classes=("collapse closed",),
                models=("ewoa.inventory.*",),
            )
        )
        self.children.append(
            modules.ModelList(
                "Producción",
                collapsible=True,
                column=3,
                css_classes=("collapse closed",),
                models=("ewoa.producccion.*",),
            )
        )
