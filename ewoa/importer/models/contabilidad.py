"""
Modelos de importación Excel — módulo contabilidad.
"""

from typing import Any, Dict, Type

from django.db import models

from ewoa.contabilidad.errors import PlanDeCuentasDatosInvalidosError

_VALORES_VACIOS_CUENTA_PADRE = frozenset(
    {"", "n", "no", "s", "si", "sí", "y", "yes", "true", "false", "0", "1"}
)
from ewoa.contabilidad.models.plan_de_cuentas import PlanDeCuentas
from ewoa.contabilidad.services.plan_de_cuentas_service import (
    PlanDeCuentasService,
    _codigo_cuenta_padre_esperado,
    _resolver_cuenta_padre,
    _validar_codigo_cuenta,
    _validar_longitudes,
    _validar_requiere_nit_y_centro_costo_por_tipo,
    _validar_tipo_cuenta_por_nivel,
    _validar_tipo_y_naturaleza,
)
from ewoa.contabilidad.utils.puc_cuenta import normalizar_codigo_cuenta_puc
from ewoa.importer.models.interface import ImportModelInterface


class ImportarContabilidadPlanDeCuentas(ImportModelInterface):
    cuenta_contable = models.CharField(max_length=30, unique=True)
    descripcion = models.CharField(max_length=250)
    tipo_cuenta = models.CharField(max_length=1)
    naturaleza = models.CharField(max_length=1)
    requiere_nit = models.BooleanField(default=False)
    requiere_centro_costo = models.BooleanField(default=False)
    cuenta_padre_contable = models.CharField(max_length=30, blank=True, null=True)

    class Meta:
        app_label = "importer"

    def __str__(self) -> str:
        return f"ImportarContabilidadPlanDeCuentas({self.cuenta_contable})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return PlanDeCuentas

    @classmethod
    def map_excel_header_aliases(cls) -> Dict[str, str]:
        return {
            "descripcion": "descripcion",
            "cuenta padre contable": "cuenta_padre_contable",
            "codigo cuenta padre": "cuenta_padre_contable",
            "cuenta padre (codigo)": "cuenta_padre_contable",
        }

    @staticmethod
    def _normalizar_cuenta_padre_contable(valor: Any) -> str:
        texto = normalizar_codigo_cuenta_puc(valor)
        if texto.lower() in _VALORES_VACIOS_CUENTA_PADRE:
            return ""
        return texto

    def load_instance(self) -> PlanDeCuentas:
        return PlanDeCuentas.objects.get(
            cuenta_contable=normalizar_codigo_cuenta_puc(self.cuenta_contable)
        )

    def obtener_registro_carga_masiva(self) -> Dict[str, Any]:
        """
        Valida fila sin exigir padre en BD (la carga masiva crea en orden jerárquico).
        """
        cuenta_contable = normalizar_codigo_cuenta_puc(self.cuenta_contable)
        if not cuenta_contable:
            raise PlanDeCuentasDatosInvalidosError(
                "La cuenta contable es obligatoria.",
                field="cuenta_contable",
            )
        descripcion = str(self.descripcion).strip()
        _validar_longitudes(cuenta_contable, descripcion)
        _validar_codigo_cuenta(cuenta_contable)
        tipo_cuenta = str(self.tipo_cuenta).strip().upper()
        naturaleza = str(self.naturaleza).strip().upper()
        _validar_tipo_y_naturaleza(tipo_cuenta, naturaleza)
        _validar_tipo_cuenta_por_nivel(cuenta_contable, tipo_cuenta)
        _validar_requiere_nit_y_centro_costo_por_tipo(
            tipo_cuenta,
            bool(self.requiere_nit),
            bool(self.requiere_centro_costo),
        )
        padre_contable = self._normalizar_cuenta_padre_contable(
            self.cuenta_padre_contable
        )
        if padre_contable:
            codigo_esperado = _codigo_cuenta_padre_esperado(cuenta_contable)
            if codigo_esperado and padre_contable != codigo_esperado:
                raise PlanDeCuentasDatosInvalidosError(
                    (
                        f"La cuenta padre {padre_contable} no corresponde al nivel "
                        f"de la cuenta {cuenta_contable}. Debe ser {codigo_esperado}."
                    ),
                    field="cuenta_padre_contable",
                )
        return {
            "cuenta": cuenta_contable,
            "descripcion": descripcion,
            "tipo_cuenta": tipo_cuenta,
            "naturaleza": naturaleza,
            "requiere_nit": bool(self.requiere_nit),
            "requiere_centro_costo": bool(self.requiere_centro_costo),
        }

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        cuenta_contable = normalizar_codigo_cuenta_puc(self.cuenta_contable)
        if not cuenta_contable:
            raise PlanDeCuentasDatosInvalidosError(
                "La cuenta contable es obligatoria.",
                field="cuenta_contable",
            )
        cuenta_padre_enviada = None
        padre_contable = self._normalizar_cuenta_padre_contable(
            self.cuenta_padre_contable
        )
        if padre_contable:
            cuenta_padre_enviada = PlanDeCuentas.objects.filter(
                cuenta_contable=padre_contable
            ).first()
            if cuenta_padre_enviada is None:
                codigo_esperado = _codigo_cuenta_padre_esperado(cuenta_contable)
                if codigo_esperado and padre_contable != codigo_esperado:
                    raise PlanDeCuentasDatosInvalidosError(
                        (
                            f"La cuenta padre {padre_contable} no corresponde al nivel "
                            f"de la cuenta {cuenta_contable}. Debe ser {codigo_esperado}."
                        ),
                        field="cuenta_padre_contable",
                    )

        cuenta_padre = _resolver_cuenta_padre(cuenta_contable, cuenta_padre_enviada)
        return {
            "cuenta_contable": cuenta_contable,
            "descripcion": str(self.descripcion).strip(),
            "tipo_cuenta": str(self.tipo_cuenta).strip(),
            "naturaleza": str(self.naturaleza).strip(),
            "requiere_nit": self.requiere_nit,
            "requiere_centro_costo": self.requiere_centro_costo,
            "cuenta_padre": cuenta_padre,
        }

    def add_or_create(
        self, only_create: bool = False, save_import_instance: bool = True
    ):
        try:
            self.load_instance()
            raise self.FoundExistingInstance(
                f"Ya existe cuenta contable '{self.cuenta_contable}'."
            )
        except PlanDeCuentas.DoesNotExist:
            payload = self.obtener_campos_con_valor()
            destination_instance = PlanDeCuentasService.adicionar(
                user=None,
                payload=payload,
                validar_permiso=False,
                invalidar_cache=False,
            )
            if save_import_instance:
                self.imported = True
                self.save()
            return destination_instance
