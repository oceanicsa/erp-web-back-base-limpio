"""
Servicio de parametrización de widgets del dashboard (por empresa / tenant).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from django.contrib.auth import get_user_model

from ewoa.common.constants.dashboard_widgets import (
    DASHBOARD_WIDGETS_CATALOGO,
    DASHBOARD_WIDGETS_CODIGOS,
    mapa_visibilidad_por_defecto,
)
from ewoa.common.errors.errores_parametrizacion_dashboard import (
    ParametrizacionDashboardCodigoInvalidoError,
    ParametrizacionDashboardPermissionError,
)
from ewoa.common.models.parametrizacion_dashboard import ParametrizacionDashboard

User = get_user_model()


class ParametrizacionDashboardService:
    @staticmethod
    def _validar_codigo(codigo: str) -> str:
        codigo_norm = (codigo or "").strip()
        if codigo_norm not in DASHBOARD_WIDGETS_CODIGOS:
            raise ParametrizacionDashboardCodigoInvalidoError(codigo_norm)
        return codigo_norm

    @classmethod
    def widget_es_visible(cls, codigo: str) -> bool:
        codigo_norm = cls._validar_codigo(codigo)
        registro = ParametrizacionDashboard.objects.filter(codigo=codigo_norm).first()
        if registro is None:
            return True
        return bool(registro.visualizar)

    @classmethod
    def obtener_mapa_visibilidad(cls) -> Dict[str, bool]:
        mapa = mapa_visibilidad_por_defecto()
        for row in ParametrizacionDashboard.objects.filter(
            codigo__in=DASHBOARD_WIDGETS_CODIGOS
        ):
            mapa[row.codigo] = bool(row.visualizar)
        return mapa

    @classmethod
    def obtener_listado_widgets(cls) -> List[Dict[str, Any]]:
        mapa = cls.obtener_mapa_visibilidad()
        registros = {
            r.codigo: r
            for r in ParametrizacionDashboard.objects.filter(
                codigo__in=DASHBOARD_WIDGETS_CODIGOS
            )
        }
        items: List[Dict[str, Any]] = []
        for widget in sorted(DASHBOARD_WIDGETS_CATALOGO, key=lambda w: w.orden):
            registro = registros.get(widget.codigo)
            visible = mapa[widget.codigo]
            items.append(
                {
                    "codigo": widget.codigo,
                    "nombre": widget.nombre,
                    "descripcion": widget.descripcion,
                    "orden": widget.orden,
                    "visible": visible,
                    "en_bd": registro is not None,
                    "visualizar": registro.visualizar if registro else None,
                }
            )
        return items

    @staticmethod
    def _usuario_puede_configurar(user: User) -> bool:
        return bool(
            user
            and user.is_authenticated
            and (
                getattr(user, "is_superuser", False) or getattr(user, "is_staff", False)
            )
        )

    @classmethod
    def establecer_visibilidad(
        cls,
        *,
        user: User,
        codigo: str,
        visualizar: bool,
    ) -> Dict[str, bool]:
        if not cls._usuario_puede_configurar(user):
            raise ParametrizacionDashboardPermissionError()

        codigo_norm = cls._validar_codigo(codigo)
        if visualizar:
            ParametrizacionDashboard.objects.filter(codigo=codigo_norm).delete()
        else:
            registro, created = ParametrizacionDashboard.objects.get_or_create(
                codigo=codigo_norm,
                defaults={"visualizar": False},
            )
            if not created and registro.visualizar:
                registro.visualizar = False
                registro.save(update_fields=["visualizar", "updated_at"])
        return cls.obtener_mapa_visibilidad()

    @classmethod
    def agregar_a_payload_usuario(cls, data: dict) -> dict:
        try:
            data["dashboard_widgets"] = cls.obtener_mapa_visibilidad()
        except Exception:
            data["dashboard_widgets"] = mapa_visibilidad_por_defecto()
        return data
