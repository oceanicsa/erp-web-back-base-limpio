"""Datos de tercero para el Excel de información exógena."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional

from django.core.exceptions import ObjectDoesNotExist

from ewoa.common.models.tercero import Tercero
from ewoa.contabilidad.constants.dian_exogena_generar import (
    NIT_EXTERIOR,
    NIT_MENOR_CUANTIA,
)

_SOLO_DIGITOS = re.compile(r"\D+")


@dataclass
class InfoNitExogena:
    nit_display: str
    codigo_dian: str
    apellido_1: str
    apellido_2: str
    nombre_1: str
    nombre_2: str
    razon_social: str
    direccion_telefono: str
    codigo_dane_dpto: str
    codigo_dane_mcp: str
    codigo_pais: str


class DianExogenaTerceroInfoService:
    @classmethod
    def obtener_info_nit(
        cls,
        nit: str,
        *,
        incluir_telefono_en_dir: bool,
        empresa,
    ) -> InfoNitExogena:
        nit_norm = str(nit or "").strip()
        if nit_norm in (NIT_MENOR_CUANTIA, NIT_EXTERIOR):
            return cls._info_nit_especial(nit_norm, incluir_telefono_en_dir, empresa)

        tercero = cls._buscar_tercero_por_nit(nit_norm)
        if tercero is None:
            return InfoNitExogena(
                nit_display=nit_norm,
                codigo_dian="",
                apellido_1="",
                apellido_2="",
                nombre_1="",
                nombre_2="",
                razon_social="",
                direccion_telefono="",
                codigo_dane_dpto="",
                codigo_dane_mcp="",
                codigo_pais="",
            )

        tipo = tercero.tipo_identificacion
        codigo_dian = cls._normalizar_codigo_dian(
            (tipo.codigo_dian or "") if tipo else ""
        )
        requiere_nombres = bool(tipo and tipo.requiere_nombre_completo)
        reportar_dir = bool(tipo and tipo.reportar_direccion)

        razon = (tercero.descripcion or "").strip()
        nom1 = (tercero.nombre_1 or "").strip()
        nom2 = (tercero.nombre_2 or "").strip()
        ape1 = (tercero.apellido_1 or "").strip()
        ape2 = (tercero.apellido_2 or "").strip()

        if requiere_nombres:
            razon = ""
            # Datos legacy: persona natural solo con descripción completa.
            if not (nom1 or nom2 or ape1 or ape2):
                desc = (tercero.descripcion or "").strip()
                if desc:
                    nom1 = desc[:30]
        else:
            nom1 = nom2 = ape1 = ape2 = ""

        direccion = (tercero.direccion or "").strip() if reportar_dir else ""
        telefono = cls._telefono_tercero(tercero) if reportar_dir else ""
        dir_tel = direccion
        if telefono and incluir_telefono_en_dir:
            dir_tel = f"{direccion}  Telefono {telefono}".strip()

        codigo_dane = ""
        codigo_pais = ""
        dpto = ""
        mcp = ""
        try:
            ciudad = tercero.ciudad
        except ObjectDoesNotExist:
            ciudad = None
        if reportar_dir and ciudad and ciudad.codigo_dane:
            codigo_dane = str(ciudad.codigo_dane).zfill(5)[:5]
            dpto = codigo_dane[:2]
            mcp = codigo_dane[2:]
            try:
                region = ciudad.region
                pais = region.pais if region else None
                if pais and pais.codigo_dane:
                    codigo_pais = str(pais.codigo_dane).zfill(3)[:3]
            except ObjectDoesNotExist:
                codigo_pais = ""

        return InfoNitExogena(
            nit_display=str(tercero.identificacion or "").strip() or nit_norm,
            codigo_dian=codigo_dian,
            apellido_1=ape1,
            apellido_2=ape2,
            nombre_1=nom1,
            nombre_2=nom2,
            razon_social=razon,
            direccion_telefono=dir_tel,
            codigo_dane_dpto=dpto,
            codigo_dane_mcp=mcp,
            codigo_pais=codigo_pais,
        )

    @classmethod
    def _buscar_tercero_por_nit(cls, nit_norm: str) -> Optional[Tercero]:
        qs = Tercero.objects.select_related(
            "tipo_identificacion",
            "ciudad",
            "ciudad__region",
            "ciudad__region__pais",
        )
        tercero = qs.filter(identificacion=nit_norm).first()
        if tercero is not None:
            return tercero

        digits = _SOLO_DIGITOS.sub("", nit_norm)
        if digits and digits != nit_norm:
            tercero = qs.filter(identificacion=digits).first()
            if tercero is not None:
                return tercero

        # NIT con dígito de verificación concatenado.
        if len(digits) >= 6:
            base, dv = digits[:-1], digits[-1]
            tercero = qs.filter(identificacion=base, digito_verificacion=dv).first()
            if tercero is not None:
                return tercero
            tercero = qs.filter(identificacion=base).first()
            if tercero is not None:
                return tercero

        return None

    @staticmethod
    def _normalizar_codigo_dian(codigo: Optional[str]) -> str:
        raw = str(codigo or "").strip()
        if not raw:
            return ""
        if raw.isdigit():
            return raw.zfill(2)[:2]
        return raw[:2]

    @staticmethod
    def _info_nit_especial(
        nit: str,
        incluir_telefono_en_dir: bool,
        empresa,
    ) -> InfoNitExogena:
        if nit == NIT_MENOR_CUANTIA:
            razon = "Cuantías menores"
            codigo_dian = "43"
        else:
            razon = "Extranjeros"
            codigo_dian = "44"

        direccion = ""
        telefono = ""
        dpto = ""
        mcp = ""
        codigo_pais = ""
        if empresa is not None:
            direccion = (getattr(empresa, "direccion", None) or "").strip()
            telefono = (getattr(empresa, "telefono", None) or "").strip()
            try:
                ciudad = getattr(empresa, "ciudad", None)
            except ObjectDoesNotExist:
                ciudad = None
            if ciudad and ciudad.codigo_dane:
                codigo_dane = str(ciudad.codigo_dane).zfill(5)[:5]
                dpto = codigo_dane[:2]
                mcp = codigo_dane[2:]
            try:
                region = ciudad.region if ciudad else None
                pais = region.pais if region else None
                if pais and pais.codigo_dane:
                    codigo_pais = str(pais.codigo_dane).zfill(3)[:3]
            except ObjectDoesNotExist:
                codigo_pais = ""

        dir_tel = direccion
        if telefono and incluir_telefono_en_dir:
            dir_tel = f"{direccion}  Telefono {telefono}".strip()

        return InfoNitExogena(
            nit_display=nit,
            codigo_dian=codigo_dian,
            apellido_1="",
            apellido_2="",
            nombre_1="",
            nombre_2="",
            razon_social=razon,
            direccion_telefono=dir_tel,
            codigo_dane_dpto=dpto,
            codigo_dane_mcp=mcp,
            codigo_pais=codigo_pais,
        )

    @staticmethod
    def _telefono_tercero(tercero: Tercero) -> str:
        tel = (
            tercero.telefonos_tercero.order_by("id")
            .values_list("telefono", flat=True)
            .first()
        )
        return (tel or "").strip()

    @classmethod
    def codigo_pais_dian(cls, codigo: Optional[str]) -> str:
        if not codigo:
            return ""
        return str(codigo).zfill(3)[:3]

    @classmethod
    def codigos_ubicacion_empresa(cls, empresa) -> tuple[str, str, str]:
        dpto = ""
        mcp = ""
        pais = ""
        if empresa is None:
            return dpto, mcp, pais
        try:
            ciudad = getattr(empresa, "ciudad", None)
        except ObjectDoesNotExist:
            ciudad = None
        if ciudad and ciudad.codigo_dane:
            codigo_dane = str(ciudad.codigo_dane).zfill(5)[:5]
            dpto = codigo_dane[:2]
            mcp = codigo_dane[2:]
        try:
            if ciudad and ciudad.region and ciudad.region.pais:
                pais = cls.codigo_pais_dian(ciudad.region.pais.codigo_dane)
        except ObjectDoesNotExist:
            pais = ""
        return dpto, mcp, pais

    @classmethod
    def datos_tercero_1647(cls, tercero: Tercero) -> dict[str, str]:
        tipo = tercero.tipo_identificacion
        codigo_dian = cls._normalizar_codigo_dian(
            (tipo.codigo_dian or "") if tipo else ""
        )
        requiere_nombres = bool(tipo and tipo.requiere_nombre_completo)
        razon = (tercero.descripcion or "").strip()
        nom1 = (tercero.nombre_1 or "").strip()
        nom2 = (tercero.nombre_2 or "").strip()
        ape1 = (tercero.apellido_1 or "").strip()
        ape2 = (tercero.apellido_2 or "").strip()
        if requiere_nombres:
            razon = ""
            if (
                not (nom1 or nom2 or ape1 or ape2)
                and (tercero.descripcion or "").strip()
            ):
                nom1 = (tercero.descripcion or "").strip()[:30]
        else:
            nom1 = nom2 = ape1 = ape2 = ""
        direccion = (tercero.direccion or "").strip()
        dpto = ""
        mcp = ""
        pais = ""
        try:
            ciudad = tercero.ciudad
        except ObjectDoesNotExist:
            ciudad = None
        if ciudad and ciudad.codigo_dane:
            codigo_dane = str(ciudad.codigo_dane).zfill(5)[:5]
            dpto = codigo_dane[:2]
            mcp = codigo_dane[2:]
            try:
                region = ciudad.region
                if region and region.pais:
                    pais = cls.codigo_pais_dian(region.pais.codigo_dane)
            except ObjectDoesNotExist:
                pais = ""
        return {
            "tipo_ident": codigo_dian,
            "apellido1": ape1,
            "apellido2": ape2,
            "nombre1": nom1,
            "nombre2": nom2,
            "razon_social": razon,
            "direccion": direccion,
            "departamento": dpto,
            "municipio": mcp,
            "pais": pais,
            "dv": (tercero.digito_verificacion or "").strip(),
        }
