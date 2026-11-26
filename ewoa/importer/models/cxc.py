"""Modelos de importación Excel — catálogos CxC/CxP (bancos y cuentas bancarias)."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Type

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.db import IntegrityError, models, transaction

from ewoa.cxc.models.banco_caja import BancoCaja, CuentaBancariaCaja
from ewoa.importer.models.interface import ImportModelInterface

# Separadores aceptados en una celda con varios números de cuenta.
_SPLIT_NUMEROS_CUENTA = re.compile(r"[,;|/\n]+")


def _parsear_numeros_cuenta(valor: Any) -> List[str]:
    """Separa uno o varios números de cuenta (coma, punto y coma, |, / o salto de línea)."""
    texto = str(valor or "").strip()
    if not texto:
        return []
    vistos: set[str] = set()
    resultado: List[str] = []
    for parte in _SPLIT_NUMEROS_CUENTA.split(texto):
        numero = parte.strip()
        if not numero or numero in vistos:
            continue
        vistos.add(numero)
        resultado.append(numero)
    return resultado


class ImportarCxcBancoCaja(ImportModelInterface):
    """Importación de bancos/cajas (compartidos CxC y CxP). Siempre activos."""

    descripcion = models.CharField(max_length=250)

    class Meta:
        app_label = "importer"

    def __str__(self) -> str:
        return f"ImportarCxcBancoCaja({self.descripcion})"

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return BancoCaja

    def load_instance(self) -> BancoCaja:
        desc = str(self.descripcion or "").strip()
        if not desc:
            raise ObjectDoesNotExist()
        return BancoCaja.objects.get(descripcion__iexact=desc)

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        desc = str(self.descripcion or "").strip()
        if not desc:
            raise ValidationError("La descripción del banco/caja es obligatoria.")
        return {
            "descripcion": desc,
            "activo": True,
        }


class ImportarCxcCuentaBancariaCaja(ImportModelInterface):
    """
    Importación de cuentas bancarias (compartidas CxC y CxP).

    En «Número cuenta» se acepta un número o varios separados por coma,
    punto y coma, barra o salto de línea. Todas se crean activas.

    ``only_create=True``: si alguna cuenta de la fila ya existe, falla toda la
    fila sin crear parciales (contrato multi-cuenta atómico).
    """

    banco_caja_descripcion = models.CharField(max_length=250)
    # Celda puede traer varios números; se ensancha respecto al destino (50 c/u).
    numero_cuenta = models.CharField(max_length=500)

    class Meta:
        app_label = "importer"

    def __str__(self) -> str:
        return (
            f"ImportarCxcCuentaBancariaCaja("
            f"{self.banco_caja_descripcion} - {self.numero_cuenta})"
        )

    @property
    def display_name(self) -> str:
        return str(self)

    def destination_model(self) -> Type[models.Model]:
        return CuentaBancariaCaja

    @classmethod
    def map_excel_header_aliases(cls) -> Dict[str, str]:
        return {
            "banco / caja": "banco_caja_descripcion",
            "banco": "banco_caja_descripcion",
            "caja": "banco_caja_descripcion",
            "número cuenta": "numero_cuenta",
            "numero cuenta": "numero_cuenta",
            "números de cuenta": "numero_cuenta",
            "numeros de cuenta": "numero_cuenta",
            "números cuenta": "numero_cuenta",
            "numeros cuenta": "numero_cuenta",
            "nro cuenta": "numero_cuenta",
            "nros cuenta": "numero_cuenta",
            "cuenta": "numero_cuenta",
            "cuentas": "numero_cuenta",
        }

    def _resolver_banco(self) -> BancoCaja:
        desc = str(self.banco_caja_descripcion or "").strip()
        if not desc:
            raise ValidationError("El banco/caja es obligatorio.")
        banco = BancoCaja.objects.filter(descripcion__iexact=desc).first()
        if banco is not None:
            return banco
        try:
            return BancoCaja.objects.create(descripcion=desc, activo=True)
        except IntegrityError:
            return BancoCaja.objects.filter(descripcion__iexact=desc).get()

    def _numeros(self) -> List[str]:
        numeros = _parsear_numeros_cuenta(self.numero_cuenta)
        if not numeros:
            raise ValidationError(
                "Indique al menos un número de cuenta "
                "(varios separados por coma, punto y coma o barra)."
            )
        for numero in numeros:
            if len(numero) > 50:
                raise ValidationError(
                    f"El número de cuenta «{numero[:40]}…» supera 50 caracteres."
                )
        return numeros

    def load_instance(self) -> CuentaBancariaCaja:
        """Si hay un solo número, detecta duplicado; con varios se usa add_or_create."""
        numeros = _parsear_numeros_cuenta(self.numero_cuenta)
        if len(numeros) != 1:
            raise ObjectDoesNotExist()
        banco = BancoCaja.objects.filter(
            descripcion__iexact=str(self.banco_caja_descripcion or "").strip()
        ).first()
        if banco is None:
            raise ObjectDoesNotExist()
        return CuentaBancariaCaja.objects.get(
            banco_caja=banco,
            numero_cuenta=numeros[0],
        )

    def obtener_campos_con_valor(self) -> Dict[str, Any]:
        numeros = self._numeros()
        return {
            "banco_caja": self._resolver_banco(),
            "numero_cuenta": numeros[0],
            "activo": True,
        }

    @transaction.atomic
    def add_or_create(
        self, only_create: bool = False, save_import_instance: bool = True
    ):
        numeros = self._numeros()
        banco = self._resolver_banco()
        creados = 0
        existentes: List[str] = []

        if only_create:
            ya = list(
                CuentaBancariaCaja.objects.filter(
                    banco_caja=banco, numero_cuenta__in=numeros
                ).values_list("numero_cuenta", flat=True)
            )
            if ya:
                raise self.FoundExistingInstance(
                    f"Ya existen las cuentas {', '.join(ya)} "
                    f"para el banco «{banco.descripcion}». "
                    "Con only_create no se crean filas parciales."
                )

        for numero in numeros:
            try:
                _, created = CuentaBancariaCaja.objects.get_or_create(
                    banco_caja=banco,
                    numero_cuenta=numero,
                    defaults={"activo": True},
                )
            except IntegrityError:
                created = False
                if not CuentaBancariaCaja.objects.filter(
                    banco_caja=banco, numero_cuenta=numero
                ).exists():
                    raise

            if created:
                creados += 1
            else:
                existentes.append(numero)

        if creados == 0:
            raise self.FoundExistingInstance(
                f"Ya existen las cuentas {', '.join(existentes)} "
                f"para el banco «{banco.descripcion}»."
            )

        if save_import_instance:
            self.imported = True
            self.save()
