"""Población de datos demo realistas para Servicio al Cliente."""

from __future__ import annotations

import random
import secrets
import string
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Iterable, Optional

from django.db import transaction
from django.utils import timezone

from ewoa.common.models.pais import Ciudad
from ewoa.common.models.tercero import (
    Etiqueta,
    Tercero,
    TerceroEmail,
    TipoDeIdentificacion,
)
from ewoa.marketing.models.base import (
    CanalCampaniaChoices,
    EstadoCuponChoices,
    OrigenVisitaChoices,
    TipoCampaniaChoices,
    TipoDescuentoChoices,
    TipoEventoCampaniaChoices,
)
from ewoa.marketing.models.configuracion import ConfiguracionMarketing
from ewoa.marketing.models.cupon import Cupon
from ewoa.marketing.models.envio import EnvioMarketing
from ewoa.marketing.models.evento import EventoCampaniaMarketing
from ewoa.marketing.models.opt_out import OptOutMarketing
from ewoa.marketing.models.plantilla import PlantillaMensajeMarketing
from ewoa.marketing.models.regla import ReglaCampania
from ewoa.marketing.models.segmento import SegmentoMarketing
from ewoa.marketing.models.visita import VisitaCliente

CORREOS_PRINCIPALES = (
    "demo1@example.com",
    "demo2@example.com",
    "demo3@example.com",
    "demo4@example.com",
    "demo5@example.com",
)

CLIENTES_PRINCIPALES = (
    {
        "email": "demo1@example.com",
        "nombre_1": "Cliente",
        "nombre_2": "Demo",
        "apellido_1": "Uno",
        "apellido_2": "Prueba",
        "identificacion": "900000001",
    },
    {
        "email": "demo2@example.com",
        "nombre_1": "Cliente",
        "nombre_2": "Demo",
        "apellido_1": "Dos",
        "apellido_2": "Prueba",
        "identificacion": "900000002",
    },
    {
        "email": "demo3@example.com",
        "nombre_1": "Cliente",
        "nombre_2": "Demo",
        "apellido_1": "Tres",
        "apellido_2": "Prueba",
        "identificacion": "900000003",
    },
    {
        "email": "demo4@example.com",
        "nombre_1": "Cliente",
        "nombre_2": "Demo",
        "apellido_1": "Cuatro",
        "apellido_2": "Prueba",
        "identificacion": "900000004",
    },
    {
        "email": "demo5@example.com",
        "nombre_1": "Cliente",
        "nombre_2": "Demo",
        "apellido_1": "Cinco",
        "apellido_2": "Prueba",
        "identificacion": "900000005",
    },
)

NOMBRES_EXTRA = (
    ("María", "Camila", "Rodríguez", "Pérez"),
    ("Carlos", "Andrés", "Gómez", "López"),
    ("Laura", "Sofía", "Martínez", "Díaz"),
    ("Diego", "Alejandro", "Herrera", "Ruiz"),
    ("Valentina", "Isabel", "Torres", "Vega"),
    ("Santiago", "Felipe", "Castro", "Mora"),
    ("Daniela", "Lucía", "Ríos", "Salazar"),
    ("Andrés", "Mauricio", "Ortiz", "Jiménez"),
    ("Paula", "Andrea", "Navarro", "Cárdenas"),
    ("Felipe", "Esteban", "Mejía", "Quintero"),
    ("Camila", "Alejandra", "Suárez", "Parra"),
    ("Juan", "David", "Ramírez", "Giraldo"),
    ("Ana", "María", "Vargas", "Osorio"),
    ("Sebastián", "Iván", "Muñoz", "Franco"),
    ("Juliana", "Paola", "Cortés", "Rentería"),
)

ASUNTOS = {
    TipoCampaniaChoices.FECHA_ESPECIAL: (
        "🎂 {{cliente}}, un regalo especial de {{empresa}}",
        "Celebramos contigo este día tan especial",
        "Feliz día especial, {{cliente}}",
    ),
    TipoCampaniaChoices.INACTIVIDAD: (
        "Te extrañamos, {{cliente}}",
        "{{cliente}}, queremos verte de nuevo",
        "Hace {{dias_inactividad}} días sin verte en {{empresa}}",
    ),
    TipoCampaniaChoices.VISITAS: (
        "¡Gracias por tu fidelidad! {{visitas}} visitas en {{empresa}}",
        "{{cliente}}, premiamos tus visitas a {{empresa}}",
        "Tu constancia tiene recompensa",
    ),
}


@dataclass
class ResumenPoblacionMarketing:
    plantillas: int = 0
    segmentos: int = 0
    reglas: int = 0
    terceros: int = 0
    cupones: int = 0
    envios: int = 0
    visitas: int = 0
    eventos: int = 0
    bajas: int = 0

    def como_dict(self) -> dict:
        return {
            "plantillas": self.plantillas,
            "segmentos": self.segmentos,
            "reglas": self.reglas,
            "terceros": self.terceros,
            "cupones": self.cupones,
            "envios": self.envios,
            "visitas": self.visitas,
            "eventos": self.eventos,
            "bajas": self.bajas,
        }


def _generar_codigo_cupon(prefix: str = "OCN") -> str:
    sufijo = "".join(random.choices(string.ascii_uppercase + string.digits, k=6))
    return f"{prefix}{sufijo}"


def _generar_token() -> str:
    return secrets.token_urlsafe(24)


def _meses_atras(n: int) -> date:
    hoy = timezone.localdate()
    mes = hoy.month - n
    anio = hoy.year
    while mes <= 0:
        mes += 12
        anio -= 1
    return date(anio, mes, 1)


def limpiar_marketing_demo() -> None:
    EventoCampaniaMarketing.objects.all().delete()
    EnvioMarketing.objects.all().delete()
    VisitaCliente.objects.all().delete()
    Cupon.objects.all().delete()
    OptOutMarketing.objects.all().delete()
    ReglaCampania.objects.all().delete()
    for segmento in SegmentoMarketing.objects.prefetch_related("etiquetas"):
        segmento.etiquetas.clear()
    SegmentoMarketing.objects.all().delete()
    PlantillaMensajeMarketing.objects.all().delete()


def _tipo_identificacion_default() -> TipoDeIdentificacion:
    tipo = TipoDeIdentificacion.objects.filter(activo=True).first()
    if tipo:
        return tipo
    return TipoDeIdentificacion.objects.first()


def _ciudad_default() -> Optional[Ciudad]:
    return Ciudad.objects.order_by("id").first()


def _descripcion_natural(
    nombre_1: str,
    nombre_2: str,
    apellido_1: str,
    apellido_2: str,
) -> str:
    partes = [nombre_1, nombre_2, apellido_1, apellido_2]
    return " ".join(parte.strip() for parte in partes if parte and parte.strip())


def _asegurar_tercero(
    *,
    email: str,
    nombre_1: str,
    nombre_2: str,
    apellido_1: str,
    apellido_2: str,
    identificacion: str,
    ciudad: Optional[Ciudad],
    tipo_id: TipoDeIdentificacion,
    fecha_nacimiento: Optional[date] = None,
) -> Tercero:
    existente = (
        TerceroEmail.objects.filter(email__iexact=email)
        .select_related("tercero")
        .first()
    )
    if existente:
        return existente.tercero

    tercero = Tercero.objects.filter(identificacion=identificacion).first()
    if tercero:
        TerceroEmail.objects.update_or_create(
            tercero=tercero,
            email=email,
            defaults={},
        )
        return tercero

    descripcion_esperada = _descripcion_natural(
        nombre_1, nombre_2, apellido_1, apellido_2
    )
    if descripcion_esperada:
        existente_desc = Tercero.objects.filter(
            descripcion=descripcion_esperada
        ).first()
        if existente_desc:
            TerceroEmail.objects.update_or_create(
                tercero=existente_desc,
                email=email,
                defaults={},
            )
            return existente_desc

    tercero = Tercero.objects.create(
        identificacion=identificacion,
        tipo_identificacion=tipo_id,
        nombre_1=nombre_1,
        nombre_2=nombre_2,
        apellido_1=apellido_1,
        apellido_2=apellido_2,
        es_cliente=True,
        activo=True,
        ciudad=ciudad,
        fecha_nacimiento=fecha_nacimiento,
    )
    TerceroEmail.objects.update_or_create(
        tercero=tercero,
        email=email,
        defaults={},
    )
    return tercero


def _crear_terceros_demo(cantidad_extra: int) -> list[Tercero]:
    tipo_id = _tipo_identificacion_default()
    if not tipo_id:
        raise ValueError("No hay tipos de identificación en la BD tenant.")

    ciudad = _ciudad_default()
    terceros: list[Tercero] = []
    hoy = timezone.localdate()

    for idx, cliente in enumerate(CLIENTES_PRINCIPALES):
        mes = (idx % 12) + 1
        terceros.append(
            _asegurar_tercero(
                email=cliente["email"],
                nombre_1=cliente["nombre_1"],
                nombre_2=cliente["nombre_2"],
                apellido_1=cliente["apellido_1"],
                apellido_2=cliente["apellido_2"],
                identificacion=cliente["identificacion"],
                ciudad=ciudad,
                tipo_id=tipo_id,
                fecha_nacimiento=date(hoy.year - 28 - idx, mes, min(10 + idx, 28)),
            )
        )

    base_id = 1088250000
    for i in range(cantidad_extra):
        n1, n2, a1, a2 = NOMBRES_EXTRA[i % len(NOMBRES_EXTRA)]
        identificacion = str(base_id + i)
        apellido_2 = f"{a2} [{identificacion}]"
        email = (
            f"{n1.lower()}.{a1.lower()}{i}@"
            f"{random.choice(['gmail.com', 'hotmail.com', 'outlook.com', 'yahoo.com'])}"
        )
        terceros.append(
            _asegurar_tercero(
                email=email,
                nombre_1=n1,
                nombre_2=n2,
                apellido_1=a1,
                apellido_2=apellido_2,
                identificacion=identificacion,
                ciudad=ciudad,
                tipo_id=tipo_id,
                fecha_nacimiento=date(
                    random.randint(1975, 2002),
                    random.randint(1, 12),
                    random.randint(1, 28),
                ),
            )
        )
    return terceros


def _cuerpo_plantilla(tipo: str) -> str:
    if tipo == TipoCampaniaChoices.FECHA_ESPECIAL:
        return (
            "Hola {{cliente}},\n\n"
            "En {{empresa}} queremos celebrar contigo este día tan especial.\n\n"
            "Con cariño,\nEquipo {{empresa}}"
        )
    if tipo == TipoCampaniaChoices.INACTIVIDAD:
        return (
            "Hola {{cliente}},\n\n"
            "Han pasado {{dias_inactividad}} días desde tu última visita a {{empresa}} "
            "y nos encantaría verte de nuevo.\n\n"
            "Te esperamos pronto.\nEquipo {{empresa}}"
        )
    return (
        "Hola {{cliente}},\n\n"
        "Gracias por acumular {{visitas}} visitas en {{empresa}}.\n"
        "Como reconocimiento a tu fidelidad, queremos celebrarlo contigo.\n\n"
        "¡Seguimos premiando tu preferencia!\nEquipo {{empresa}}"
    )


def _crear_plantillas() -> dict[str, PlantillaMensajeMarketing]:
    datos = (
        (
            "cumpleanos-premium",
            "Cumpleaños — mensaje especial",
            TipoCampaniaChoices.FECHA_ESPECIAL,
        ),
        (
            "te-extranamos-retorno",
            "Te extrañamos — mensaje de retorno",
            TipoCampaniaChoices.INACTIVIDAD,
        ),
        (
            "visitas-fidelidad",
            "Visitas — mensaje de fidelidad",
            TipoCampaniaChoices.VISITAS,
        ),
    )
    plantillas: dict[str, PlantillaMensajeMarketing] = {}
    for codigo, nombre, tipo in datos:
        plantilla, _ = PlantillaMensajeMarketing.objects.update_or_create(
            codigo=codigo,
            defaults={
                "nombre": nombre,
                "tipo_campania": tipo,
                "asunto": random.choice(ASUNTOS[tipo]),
                "cuerpo": _cuerpo_plantilla(tipo),
                "activa": True,
            },
        )
        plantillas[tipo] = plantilla
    return plantillas


def _crear_segmentos(ciudad: Optional[Ciudad]) -> dict[str, SegmentoMarketing]:
    etiqueta_vip, _ = Etiqueta.objects.get_or_create(descripcion="Cliente VIP")
    etiqueta_frecuente, _ = Etiqueta.objects.get_or_create(
        descripcion="Comprador frecuente"
    )

    segmentos_data = (
        ("Clientes Cartagena activos", ciudad, None, None),
        ("VIP con compras recientes", None, 3, 90),
        ("Ticket alto última compra", None, None, None),
        ("Base general", None, None, None),
    )
    segmentos: dict[str, SegmentoMarketing] = {}
    for nombre, seg_ciudad, compras, dias in segmentos_data:
        segmento, _ = SegmentoMarketing.objects.update_or_create(
            nombre=nombre,
            defaults={
                "activo": True,
                "ciudad": seg_ciudad,
                "compras_minimas": compras,
                "dias_periodo_compras": dias,
                "monto_minimo_ultima_compra": (
                    Decimal("250000") if "Ticket" in nombre else None
                ),
            },
        )
        if "VIP" in nombre:
            segmento.etiquetas.set([etiqueta_vip, etiqueta_frecuente])
        segmentos[nombre] = segmento
    return segmentos


def _crear_reglas(
    plantillas: dict[str, PlantillaMensajeMarketing],
    segmentos: dict[str, SegmentoMarketing],
) -> list[ReglaCampania]:
    reglas_data = (
        {
            "nombre": "Cumpleaños y aniversario 2026",
            "tipo": TipoCampaniaChoices.FECHA_ESPECIAL,
            "plantilla": plantillas[TipoCampaniaChoices.FECHA_ESPECIAL],
            "valor_descuento": Decimal("15.00"),
            "segmento": None,
        },
        {
            "nombre": "Te extrañamos — 45 días sin compra",
            "tipo": TipoCampaniaChoices.INACTIVIDAD,
            "plantilla": plantillas[TipoCampaniaChoices.INACTIVIDAD],
            "valor_descuento": Decimal("20.00"),
            "dias_inactividad": 45,
            "segmento": segmentos.get("Clientes Cartagena activos"),
        },
        {
            "nombre": "Fidelidad 5 visitas — premio automático",
            "tipo": TipoCampaniaChoices.VISITAS,
            "plantilla": plantillas[TipoCampaniaChoices.VISITAS],
            "valor_descuento": Decimal("10.00"),
            "visitas_requeridas": 5,
            "segmento": None,
        },
        {
            "nombre": "VIP — fecha especial exclusiva",
            "tipo": TipoCampaniaChoices.FECHA_ESPECIAL,
            "plantilla": plantillas[TipoCampaniaChoices.FECHA_ESPECIAL],
            "valor_descuento": Decimal("25.00"),
            "segmento": segmentos.get("VIP con compras recientes"),
        },
        {
            "nombre": "Retorno clientes inactivos VIP",
            "tipo": TipoCampaniaChoices.INACTIVIDAD,
            "plantilla": plantillas[TipoCampaniaChoices.INACTIVIDAD],
            "valor_descuento": Decimal("30.00"),
            "dias_inactividad": 60,
            "segmento": segmentos.get("Ticket alto última compra"),
        },
    )
    reglas: list[ReglaCampania] = []
    for data in reglas_data:
        regla, _ = ReglaCampania.objects.update_or_create(
            nombre=data["nombre"],
            defaults={
                "tipo": data["tipo"],
                "plantilla": data["plantilla"],
                "activa": True,
                "tipo_descuento": TipoDescuentoChoices.PORCENTAJE,
                "valor_descuento": data["valor_descuento"],
                "vigencia_cupon_dias": 14,
                "dias_inactividad": data.get("dias_inactividad"),
                "visitas_requeridas": data.get("visitas_requeridas"),
                "frecuencia_maxima_dias": 30,
                "limite_redenciones_cliente": 3,
                "segmento": data.get("segmento"),
                "canal": CanalCampaniaChoices.EMAIL,
            },
        )
        reglas.append(regla)
    return reglas


def _actualizar_configuracion() -> None:
    config = ConfiguracionMarketing.obtener()
    config.remitente_email = "marketing@oceanicsa.com"
    config.remitente_nombre = "Oceanic — Servicio al Cliente"
    config.hora_envio = 9
    config.tope_diario_correos = 500
    config.texto_legal_baja = (
        "Recibiste este correo porque autorizaste comunicaciones comerciales. "
        "Si deseas dejar de recibirlos, solicita la baja desde el enlace del pie."
    )
    config.save()


def _crear_cupones(
    terceros: Iterable[Tercero],
    reglas: list[ReglaCampania],
    cantidad: int,
) -> list[Cupon]:
    hoy = timezone.localdate()
    estados = (
        [EstadoCuponChoices.EMITIDO] * 5
        + [EstadoCuponChoices.REDIMIDO] * 3
        + [EstadoCuponChoices.VENCIDO] * 2
    )
    cupones: list[Cupon] = []
    terceros_lista = list(terceros)
    for i in range(cantidad):
        tercero = terceros_lista[i % len(terceros_lista)]
        regla = reglas[i % len(reglas)]
        estado = estados[i % len(estados)]
        desde = hoy - timedelta(days=random.randint(0, 45))
        hasta = desde + timedelta(days=regla.vigencia_cupon_dias)
        if estado == EstadoCuponChoices.VENCIDO:
            hasta = hoy - timedelta(days=random.randint(1, 10))
        redimido_en = None
        if estado == EstadoCuponChoices.REDIMIDO:
            redimido_en = timezone.now() - timedelta(days=random.randint(1, 20))
        cupon = Cupon.objects.create(
            codigo=_generar_codigo_cupon(),
            tercero=tercero,
            regla=regla,
            tipo_descuento=regla.tipo_descuento,
            valor_descuento=regla.valor_descuento,
            vigencia_desde=desde,
            vigencia_hasta=hasta,
            estado=estado,
            redimido_en=redimido_en,
        )
        cupones.append(cupon)
    return cupones


def _periodo_para_regla(regla: ReglaCampania, indice: int) -> str:
    hoy = timezone.localdate()
    if regla.tipo == TipoCampaniaChoices.FECHA_ESPECIAL:
        return random.choice([f"cumple-{hoy.year}", f"aniversario-{hoy.year}"])
    if regla.tipo == TipoCampaniaChoices.INACTIVIDAD:
        mes = _meses_atras(indice % 3)
        return f"inactividad-{mes.year}-{mes.month:02d}"
    return f"visitas-{hoy.isoformat()}-{5 + indice}"


def _crear_envios(
    terceros: list[Tercero],
    reglas: list[ReglaCampania],
    cupones: list[Cupon],
    cantidad: int,
) -> list[EnvioMarketing]:
    hoy = timezone.now()
    envios: list[EnvioMarketing] = []
    correo_por_tercero = {
        t.id: TerceroEmail.objects.filter(tercero=t)
        .values_list("email", flat=True)
        .first()
        for t in terceros
    }
    cupones_por_par = {(c.tercero_id, c.regla_id): c for c in cupones}

    intentos = 0
    i = 0
    while len(envios) < cantidad and intentos < cantidad * 3:
        intentos += 1
        tercero = terceros[i % len(terceros)]
        regla = reglas[i % len(reglas)]
        email = correo_por_tercero.get(tercero.id) or f"cliente{tercero.id}@demo.test"
        periodo = f"{_periodo_para_regla(regla, i)}-{tercero.id}"
        if EnvioMarketing.objects.filter(
            regla=regla, tercero=tercero, periodo_clave=periodo
        ).exists():
            i += 1
            continue

        exito = random.random() > 0.08
        es_excedente = exito and random.random() < 0.06
        cupon = cupones_por_par.get((tercero.id, regla.id))
        envio = EnvioMarketing.objects.create(
            tercero=tercero,
            regla=regla,
            cupon=cupon,
            email=email,
            asunto=regla.plantilla.asunto.replace(
                "{{cliente}}", tercero.nombre_persona_o_empresa
            ),
            periodo_clave=periodo,
            exito=exito,
            message_id=f"ses-demo-{secrets.token_hex(8)}" if exito else "",
            error="" if exito else "Mailbox full — reintento programado",
            es_excedente=es_excedente,
            token_seguimiento=_generar_token() if exito else None,
        )
        creado = hoy - timedelta(
            days=random.randint(0, 25),
            hours=random.randint(0, 23),
            minutes=random.randint(0, 59),
        )
        EnvioMarketing.objects.filter(pk=envio.pk).update(
            created_at=creado, updated_at=creado
        )

        if exito:
            campos = {}
            if random.random() > 0.15:
                entregado = creado + timedelta(minutes=random.randint(2, 45))
                campos["entregado_en"] = entregado
            if random.random() > 0.35:
                abierto = creado + timedelta(hours=random.randint(1, 48))
                campos["abierto_en"] = abierto
                campos["abierto_veces"] = random.randint(1, 4)
            if random.random() > 0.55:
                clic = creado + timedelta(hours=random.randint(2, 72))
                campos["clic_en"] = clic
                campos["clic_veces"] = random.randint(1, 3)
            if campos:
                EnvioMarketing.objects.filter(pk=envio.pk).update(**campos)
                envio.refresh_from_db()

        envios.append(envio)
        i += 1
    return envios


def _crear_visitas(terceros: list[Tercero], cantidad: int) -> list[VisitaCliente]:
    hoy = timezone.localdate()
    visitas: list[VisitaCliente] = []
    for i in range(cantidad):
        tercero = terceros[i % len(terceros)]
        fecha = hoy - timedelta(days=random.randint(0, 90))
        origen = (
            OrigenVisitaChoices.DOCUMENTO
            if random.random() > 0.25
            else OrigenVisitaChoices.MANUAL
        )
        visita = VisitaCliente.objects.create(
            tercero=tercero,
            fecha=fecha,
            origen=origen,
        )
        creado = timezone.now() - timedelta(days=random.randint(0, 90))
        VisitaCliente.objects.filter(pk=visita.pk).update(
            created_at=creado, updated_at=creado
        )
        visitas.append(visita)
    return visitas


def _crear_eventos(
    envios: list[EnvioMarketing],
    cupones: list[Cupon],
    visitas: list[VisitaCliente],
) -> int:
    total = 0
    for envio in envios:
        if envio.exito:
            EventoCampaniaMarketing.objects.create(
                tipo=TipoEventoCampaniaChoices.ENVIO,
                tercero=envio.tercero,
                regla=envio.regla,
                envio=envio,
                cupon=envio.cupon,
                detalle={"email": envio.email, "exito": True},
            )
            total += 1
        if envio.entregado_en:
            EventoCampaniaMarketing.objects.create(
                tipo=TipoEventoCampaniaChoices.ENTREGA,
                tercero=envio.tercero,
                regla=envio.regla,
                envio=envio,
                detalle={"message_id": envio.message_id},
            )
            total += 1
        if envio.abierto_veces:
            EventoCampaniaMarketing.objects.create(
                tipo=TipoEventoCampaniaChoices.APERTURA,
                tercero=envio.tercero,
                regla=envio.regla,
                envio=envio,
                detalle={"veces": envio.abierto_veces},
            )
            total += 1
        if envio.clic_veces:
            EventoCampaniaMarketing.objects.create(
                tipo=TipoEventoCampaniaChoices.CLIC,
                tercero=envio.tercero,
                regla=envio.regla,
                envio=envio,
                detalle={
                    "veces": envio.clic_veces,
                    "destino": "https://tienda.oceanicsa.com/promociones",
                },
            )
            total += 1

    for cupon in cupones:
        EventoCampaniaMarketing.objects.create(
            tipo=TipoEventoCampaniaChoices.CUPON_EMITIDO,
            tercero=cupon.tercero,
            regla=cupon.regla,
            cupon=cupon,
            detalle={"codigo": cupon.codigo},
        )
        total += 1
        if cupon.estado == EstadoCuponChoices.REDIMIDO:
            EventoCampaniaMarketing.objects.create(
                tipo=TipoEventoCampaniaChoices.CUPON_REDIMIDO,
                tercero=cupon.tercero,
                regla=cupon.regla,
                cupon=cupon,
                detalle={"codigo": cupon.codigo},
            )
            total += 1

    for visita in visitas[: min(40, len(visitas))]:
        EventoCampaniaMarketing.objects.create(
            tipo=TipoEventoCampaniaChoices.VISITA,
            tercero=visita.tercero,
            detalle={"origen": visita.origen, "fecha": visita.fecha.isoformat()},
        )
        total += 1
    return total


def _crear_bajas() -> int:
    bajas = (
        ("newsletter-rechazada@cliente-demo.co", "Solicitud vía formulario web"),
        ("spam.trap.demo@mailinator.com", "Reboté permanente SES"),
    )
    for email, motivo in bajas:
        OptOutMarketing.objects.get_or_create(
            email=email,
            defaults={"motivo": motivo},
        )
        EventoCampaniaMarketing.objects.create(
            tipo=TipoEventoCampaniaChoices.BAJA,
            detalle={"email": email, "motivo": motivo},
        )
    return len(bajas)


@transaction.atomic
def poblar_marketing_demo(
    *,
    limpiar: bool = True,
    cantidad_extra_terceros: int = 40,
    cantidad_cupones: int = 120,
    cantidad_envios: int = 100,
    cantidad_visitas: int = 75,
    semilla: int = 202608,
) -> ResumenPoblacionMarketing:
    random.seed(semilla)
    resumen = ResumenPoblacionMarketing()

    if limpiar:
        limpiar_marketing_demo()

    _actualizar_configuracion()
    ciudad = _ciudad_default()
    plantillas = _crear_plantillas()
    resumen.plantillas = len(plantillas)

    segmentos = _crear_segmentos(ciudad)
    resumen.segmentos = len(segmentos)

    reglas = _crear_reglas(plantillas, segmentos)
    resumen.reglas = len(reglas)

    terceros = _crear_terceros_demo(cantidad_extra_terceros)
    resumen.terceros = len(terceros)

    cupones = _crear_cupones(terceros, reglas, cantidad_cupones)
    resumen.cupones = len(cupones)

    envios = _crear_envios(terceros, reglas, cupones, cantidad_envios)
    resumen.envios = len(envios)

    visitas = _crear_visitas(terceros, cantidad_visitas)
    resumen.visitas = len(visitas)

    resumen.eventos = _crear_eventos(envios, cupones, visitas)
    resumen.bajas = _crear_bajas()
    return resumen
