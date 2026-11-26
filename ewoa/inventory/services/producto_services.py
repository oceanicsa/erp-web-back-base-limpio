"""
Servicios para el modelo Producto.
"""

import uuid
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Dict, Iterable, List, Optional, Set, Tuple

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.db.models.deletion import ProtectedError, RestrictedError
from rest_framework.serializers import BaseSerializer

from ewoa.audit.utils import create_log_manual
from ewoa.common.errors.errores_generales import AccionInvalidaError
from ewoa.common.services.delete_many_service import DeleteManyService
from ewoa.core.models.configuracion_general import ConfiguracionGeneral
from ewoa.core.models.unidad_medida import UnidadDeMedida
from ewoa.core.utils.plan_modulo import empresa_tiene_modulo_contabilidad_para_usuario
from ewoa.inventory.errors.errores_producto import (
    ProductoAlreadyExistsError,
    ProductoCreateError,
    ProductoDeleteError,
    ProductoForeignKeyError,
    ProductoInUseError,
    ProductoNotFoundError,
    ProductoPermissionError,
    ProductoRequiredFieldError,
    ProductoSerializerValidationError,
    ProductoUpdateError,
    ProductoValidationError,
)
from ewoa.inventory.models.grupo import Grupo, Subgrupo
from ewoa.inventory.models.productos import KitComponente, PrecioEtiqueta, Producto
from ewoa.inventory.models.tasa_impuestos import (
    DianIbuaTarifa,
    DianTarifaInc,
    DianTarifaIva,
)
from ewoa.inventory.models.tipo_inventario import TipoDeInventario
from ewoa.inventory.serializers.productos import ProductoReadSerializer
from ewoa.inventory.services.kit_costo_services import KitCostoService
from ewoa.inventory.services.producto_codigo_barra_helpers import (
    ProductoCodigoBarraHelpers,
)
from ewoa.inventory.services.producto_etiqueta_helpers import ProductoEtiquetaHelpers
from ewoa.inventory.services.producto_papelera_services import ProductoPapeleraService
from ewoa.inventory.services.producto_precio_helpers import ProductoPrecioHelpers
from ewoa.inventory.utils.s3_productos import (
    delete_producto_foto_from_s3,
    is_base64_image,
    is_s3_key,
    upload_producto_foto_base64_to_s3,
)

if TYPE_CHECKING:
    from django.contrib.auth.models import AbstractUser


class ProductoService:
    bulk_delete_method = "delete_producto"
    bulk_delete_model_name_plural = "productos"
    """
    Servicio para manejo de productos.
    """

    @staticmethod
    def validate_permissions(user: "AbstractUser", action: str) -> None:
        """
        Validar permisos del usuario.
        """
        permission_map = {
            "create": "inventory.add_producto",
            "read": "inventory.view_producto",
            "update": "inventory.change_producto",
            "delete": "inventory.delete_producto",
        }

        permission = permission_map.get(action)
        if not permission:
            raise AccionInvalidaError(action)

        if not user.has_perm(permission):
            raise ProductoPermissionError()

    @staticmethod
    def _codigo_enviado_como_texto(data: Any) -> str:
        """
        Obtiene el código del payload como string ya recortado (vacío si no aplica).
        """
        if not hasattr(data, "get"):
            return ""
        raw = data.get("codigo")
        if raw is None:
            return ""
        if isinstance(raw, str):
            return raw.strip()
        return str(raw).strip()

    @staticmethod
    def _resolver_codigo_disponible(
        codigo_inicial: str, *, max_intentos: int = 500
    ) -> str:
        """
        Devuelve un código libre en BD, incrementando n+1 si el inicial ya existe (solo
        para códigos numéricos; sufijo -N en otros casos).
        """
        codigo = (codigo_inicial or "").strip()[:100]
        if not codigo:
            return codigo
        if not Producto.objects.filter(codigo=codigo).exists():
            return codigo

        if codigo.isdigit():
            n = int(codigo)
            for _ in range(max_intentos):
                n += 1
                candidato = str(n)
                if len(candidato) > 100:
                    break
                if not Producto.objects.filter(codigo=candidato).exists():
                    return candidato

        base = codigo[:90]
        for i in range(1, max_intentos):
            candidato = f"{base}-{i}"
            if len(candidato) > 100:
                candidato = candidato[:100]
            if not Producto.objects.filter(codigo=candidato).exists():
                return candidato

        return f"{codigo[:80]}-{uuid.uuid4().hex[:8]}"

    @staticmethod
    def _calcular_siguiente_consecutivo_libre() -> str:
        """Menor entero positivo (1, 2, 3…) cuyo código no está en uso.

        Rellena huecos: si existen 1, 2 y 4, devuelve 3.
        Códigos numéricos grandes aislados no desplazan la serie.

        Usa ORM (BD tenant), no cursor sobre ``default``.
        """
        from django.db.models import BigIntegerField
        from django.db.models.functions import Cast

        numeros = (
            Producto.objects.filter(codigo__regex=r"^[0-9]+$")
            .annotate(n=Cast("codigo", BigIntegerField()))
            .order_by("n")
            .values_list("n", flat=True)
        )
        esperado = 1
        for num in numeros.iterator(chunk_size=2000):
            if num is None:
                continue
            if num > esperado:
                break
            if num == esperado:
                esperado += 1
        return str(esperado)

    @staticmethod
    def obtener_siguiente_codigo_sugerido() -> str:
        """
        Sugerencia para alta: primer hueco libre en la serie numérica 1, 2, 3…
        """
        candidato = ProductoService._calcular_siguiente_consecutivo_libre()
        return ProductoService._resolver_codigo_disponible(candidato)

    @staticmethod
    def _asignar_codigo_placeholder_si_vacio(data: Any) -> bool:
        """Si `codigo` viene vacío u omisión, asigna un placeholder único (slug válido)
        para poder persistir el producto; luego se reemplaza por el id del registro.

        Returns:
            True si se debe asignar el id como código definitivo tras `save()`.
        """
        if ProductoService._codigo_enviado_como_texto(data):
            return False
        placeholder = f"tmp{uuid.uuid4().hex}"[:100]
        if hasattr(data, "__setitem__"):
            data["codigo"] = placeholder
        return True

    @staticmethod
    def _aplicar_codigo_autogenerado_por_id(producto: Producto) -> None:
        """
        Asigna el siguiente código consecutivo libre (serie 1, 2, 3…).
        """
        candidato = ProductoService.obtener_siguiente_codigo_sugerido()
        producto.codigo = candidato
        try:
            producto.save(update_fields=["codigo"])
        except IntegrityError:
            producto.codigo = ProductoService._resolver_codigo_disponible(candidato)
            producto.save(update_fields=["codigo"])

    @staticmethod
    def validate_required_fields(
        data: Dict[str, Any],
        user: Any | None = None,
        *,
        es_actualizacion: bool = False,
    ) -> None:
        """
        Validar campos requeridos.
        """
        # Mapeo de campos técnicos a nombres amigables
        campos_amigables = {
            "codigo": "Código",
            "descripcion": "Descripción",
            "activo": "Activo",
            "maneja_existencias": "Maneja Existencias",
            "usar_en_facturacion": "Usar en Facturación",
            "tarifa_iva": "Tarifa de IVA",
            "tipo_inventario": "Tipo de contabilización",
        }

        campos_requeridos = [
            "codigo",
            "descripcion",
            "activo",
            "maneja_existencias",
            "usar_en_facturacion",
            "tarifa_iva",
        ]

        exigir_tipo = empresa_tiene_modulo_contabilidad_para_usuario(user)
        omitir_tipo_en_patch = es_actualizacion and "tipo_inventario" not in data
        if exigir_tipo and not omitir_tipo_en_patch:
            campos_requeridos.append("tipo_inventario")

        for campo in campos_requeridos:
            if campo not in data or data[campo] is None or data[campo] == "":
                campo_amigable = campos_amigables.get(campo, campo)
                raise ProductoRequiredFieldError(
                    campo=campo,
                    mensaje=f"El campo {campo_amigable} es requerido",
                    solucion=f"Proporcione un valor válido para el campo {campo_amigable}",
                )

    @staticmethod
    def validate_unique_fields(
        data: Dict[str, Any], exclude_id: Optional[int] = None
    ) -> None:
        """
        Validar campos únicos.
        """
        codigo = data.get("codigo")
        descripcion = data.get("descripcion")

        if codigo:
            queryset = Producto.objects.filter(codigo=codigo)
            if exclude_id:
                queryset = queryset.exclude(id=exclude_id)
            if queryset.exists():
                raise ProductoAlreadyExistsError(
                    campo="codigo",
                    mensaje=f"Ya existe un producto con el código '{codigo}'",
                    solucion="Utilice un código diferente para el producto",
                )

        if descripcion:
            queryset = Producto.objects.filter(descripcion=descripcion)
            if exclude_id:
                queryset = queryset.exclude(id=exclude_id)
            if queryset.exists():
                raise ProductoAlreadyExistsError(
                    campo="descripcion",
                    mensaje=f"Ya existe un producto con la descripción '{descripcion}'",
                    solucion="Utilice una descripción diferente para el producto",
                )

    @staticmethod
    def _normalizar_fks_vacias(data: Dict[str, Any]) -> None:
        """
        Convierte '' en None para FKs opcionales (evita PRO_008 con id='').
        """
        campos_fk = (
            "unidad_medida",
            "grupo",
            "subgrupo",
            "tipo_inventario",
            "tarifa_iva",
            "tarifa_inc",
            "tarifa_ibua",
            "tipo_impuesto_licor",
        )
        for campo in campos_fk:
            if campo in data and data[campo] == "":
                data[campo] = None

    @staticmethod
    def resolver_unidad_medida_por_defecto() -> UnidadDeMedida:
        """
        Unidad de medida por defecto del catálogo: descripción «Unidad» (código UND).
        """
        unidad = (
            UnidadDeMedida.objects.filter(descripcion__iexact="Unidad")
            .order_by("id")
            .first()
            or UnidadDeMedida.objects.filter(codigo__iexact="UND")
            .order_by("id")
            .first()
        )
        if unidad is None:
            raise ProductoForeignKeyError(
                campo="unidad_medida",
                mensaje=("No se encontró la unidad de medida por defecto «Unidad»."),
                solucion=(
                    "Ejecute el poblado de unidades de medida o cree la unidad "
                    "«Unidad» (código UND)."
                ),
            )
        return unidad

    @staticmethod
    def _asignar_unidad_medida_por_defecto_si_vacia(data: Dict[str, Any]) -> None:
        """
        Si no viene unidad_medida en la creación, asigna «Unidad».
        """
        if "unidad_medida" in data and data.get("unidad_medida") not in (None, ""):
            return
        # Si el campo no viene en el payload, también aplicar default.
        if hasattr(data, "__setitem__"):
            data["unidad_medida"] = (
                ProductoService.resolver_unidad_medida_por_defecto().id
            )

    @staticmethod
    def _asignar_tarifa_iva_por_defecto_si_vacia(data: Dict[str, Any]) -> None:
        """
        Si no viene tarifa_iva, usa producto_default_tarifa_iva (parametrización).
        """
        if "tarifa_iva" in data and data.get("tarifa_iva") not in (None, ""):
            return
        default_id = ConfiguracionGeneral.producto_default_tarifa_iva_id()
        if not default_id:
            from ewoa.core.errors.errores_parametrizacion_inicial import (
                ParametrizacionTarifaIvaNoEncontradaError,
            )
            from ewoa.core.services.parametrizacion_inicial_service import (
                resolver_tarifa_iva_por_defecto,
            )
            from ewoa.inventory.services.tarifa_iva_regimen import (
                empresa_es_responsable_de_iva,
            )

            responsable = empresa_es_responsable_de_iva()
            try:
                default_id = resolver_tarifa_iva_por_defecto(responsable).id
            except ParametrizacionTarifaIvaNoEncontradaError:
                default_id = None
        if default_id and hasattr(data, "__setitem__"):
            data["tarifa_iva"] = default_id

    @staticmethod
    def _tarifa_iva_activa_desde_valor(tarifa_val: Any) -> Optional[DianTarifaIva]:
        if tarifa_val in (None, ""):
            return None
        if isinstance(tarifa_val, DianTarifaIva):
            return tarifa_val if tarifa_val.activo else None
        return DianTarifaIva.objects.filter(pk=tarifa_val, activo=True).first()

    @staticmethod
    def _validar_tarifa_iva_regimen_producto(data: Dict[str, Any]) -> None:
        tarifa = ProductoService._tarifa_iva_activa_desde_valor(data.get("tarifa_iva"))
        if tarifa is None:
            return
        from ewoa.core.errors.errores_parametrizacion_inicial import (
            ParametrizacionTarifaIvaRegimenError,
        )
        from ewoa.inventory.services.tarifa_iva_regimen import (
            empresa_es_responsable_de_iva,
            validar_tarifa_iva_para_regimen,
        )

        try:
            validar_tarifa_iva_para_regimen(
                tarifa, responsable_iva=empresa_es_responsable_de_iva()
            )
        except ParametrizacionTarifaIvaRegimenError as exc:
            err = exc.detail["errors"][0]
            raise ProductoValidationError(
                campo="tarifa_iva",
                mensaje=err["message"],
                solucion=err["solution"],
            ) from exc

    @staticmethod
    def _asignar_tarifa_inc_por_defecto_si_vacia(data: Dict[str, Any]) -> None:
        """
        Si no viene tarifa_inc, usa producto_default_tarifa_inc (parametrización).
        """
        if "tarifa_inc" in data and data.get("tarifa_inc") not in (None, ""):
            return
        default_id = ConfiguracionGeneral.producto_default_tarifa_inc_id()
        if default_id and hasattr(data, "__setitem__"):
            data["tarifa_inc"] = default_id

    @staticmethod
    def _asignar_maneja_existencias_por_defecto_si_vacia(data: Dict[str, Any]) -> None:
        """
        Si no viene maneja_existencias, usa producto_default_maneja_existencias.
        """
        if "maneja_existencias" in data and data.get("maneja_existencias") is not None:
            return
        if hasattr(data, "__setitem__"):
            data["maneja_existencias"] = (
                ConfiguracionGeneral.producto_default_maneja_existencias()
            )

    @staticmethod
    def _asignar_tipo_inventario_por_defecto_si_vacia(
        data: Dict[str, Any], user: Any | None = None
    ) -> None:
        """
        Si no viene tipo_inventario y hay módulo contabilidad, usa la config.
        """
        if "tipo_inventario" in data and data.get("tipo_inventario") not in (
            None,
            "",
        ):
            return
        if not empresa_tiene_modulo_contabilidad_para_usuario(user):
            return
        default_id = ConfiguracionGeneral.producto_default_tipo_inventario_id()
        if default_id and hasattr(data, "__setitem__"):
            data["tipo_inventario"] = default_id

    @staticmethod
    def validate_foreign_keys(data: Dict[str, Any]) -> None:
        """
        Validar existencia de llaves foráneas.
        """
        foreign_keys = {
            "unidad_medida": UnidadDeMedida,
            "grupo": Grupo,
            "subgrupo": Subgrupo,
            "tipo_inventario": TipoDeInventario,
            "tarifa_iva": DianTarifaIva,
            "tarifa_inc": DianTarifaInc,
            "tarifa_ibua": DianIbuaTarifa,
        }

        for campo, modelo in foreign_keys.items():
            valor = data.get(campo) if campo in data else None
            if valor in (None, ""):
                continue
            if isinstance(valor, modelo):
                continue
            if not modelo.objects.filter(pk=valor).exists():
                raise ProductoForeignKeyError(
                    campo=campo,
                    mensaje=f"El {campo} especificado no existe",
                    solucion=f"Verificar que el {campo} existe en el sistema",
                )

    @staticmethod
    def validate_numeric_fields(data: Dict[str, Any]) -> None:
        """
        Validar que los campos numéricos sean positivos o cero.
        """
        costo_ultimo = data.get("costo_ultimo")
        costo_adicional = data.get("costo_adicional")
        contenido_mililitros = data.get("contenido_mililitros")

        if costo_ultimo is not None:
            try:
                costo_decimal = Decimal(str(costo_ultimo))
                if costo_decimal < Decimal("0"):
                    raise ProductoValidationError(
                        campo="costo_ultimo",
                        mensaje="El costo último debe ser un valor positivo o cero.",
                        solucion="Proporcione un valor mayor o igual a cero para el costo último.",
                    )
            except (ValueError, TypeError):
                # Si no se puede convertir a Decimal, el serializer lo manejará
                pass

        if costo_adicional is not None:
            try:
                adicional_decimal = Decimal(str(costo_adicional))
                if adicional_decimal < Decimal("0"):
                    raise ProductoValidationError(
                        campo="costo_adicional",
                        mensaje="El costo adicional debe ser un valor positivo o cero.",
                        solucion="Proporcione un valor mayor o igual a cero.",
                    )
            except (ValueError, TypeError):
                pass

        if contenido_mililitros is not None:
            try:
                contenido_decimal = Decimal(str(contenido_mililitros))
                if contenido_decimal < Decimal("0"):
                    raise ProductoValidationError(
                        campo="contenido_mililitros",
                        mensaje="El contenido en mililitros debe ser un valor positivo o cero.",
                        solucion="Proporcione un valor mayor o igual a cero para el contenido en mililitros.",
                    )
            except (ValueError, TypeError):
                # Si no se puede convertir a Decimal, el serializer lo manejará
                pass

    @staticmethod
    def validate_business_rules(data: Dict[str, Any]) -> None:
        """
        Validar reglas de negocio (falla si excede máximos del modelo).
        """
        limites = (
            ("descripcion", 250),
            ("referencia", 250),
            ("detalles", 500),
            ("codigo", 100),
        )
        for campo, max_len in limites:
            valor = data.get(campo, "")
            if valor and len(str(valor)) > max_len:
                raise ProductoValidationError(
                    campo=campo,
                    mensaje=(
                        f"El campo '{campo}' no puede superar {max_len} caracteres "
                        f"(recibidos {len(str(valor))})."
                    ),
                    solucion=f"Acorte el valor de '{campo}' a {max_len} caracteres o menos.",
                )

    @staticmethod
    def extract_request_data(
        request_data: Dict[str, Any],
    ) -> Tuple[
        Dict[str, Any],
        Optional[List[Dict[str, Any]]],
        Optional[List[str]],
        Optional[List[str]],
    ]:
        """Extraer y separar datos del request en datos principales, precios, etiquetas
        y códigos de barras.

        Args:
            request_data: Diccionario con datos del request

        Returns:
            Tupla con (datos_principales, precios_data, etiquetas_data, codigos_barra_data)
        """
        data = request_data.copy()
        precios_data = data.pop("precios", None)
        etiquetas_data = data.pop("etiquetas", None)
        codigos_barra_data = data.pop("codigos_de_barra", None)
        return data, precios_data, etiquetas_data, codigos_barra_data

    @staticmethod
    @transaction.atomic
    def create_producto(
        user: "AbstractUser",
        serializer: BaseSerializer,
        precios_data: Optional[List[Dict[str, Any]]] = None,
        etiquetas_data: Optional[List[str]] = None,
        codigos_barra_data: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Crear nuevo producto con precios, etiquetas y códigos de barras.
        """
        try:
            ProductoService.validate_permissions(user, "create")

            precios_data = ProductoPrecioHelpers.sanitize_precios_data_for_user(
                user, precios_data
            )

            data = serializer.initial_data
            codigo_texto = ProductoService._codigo_enviado_como_texto(data)
            if codigo_texto:
                # Código enviado por el cliente: no reescribir en silencio.
                # Si está ocupado, validate_unique_fields lanza ProductoAlreadyExistsError.
                if hasattr(data, "__setitem__"):
                    data["codigo"] = codigo_texto
                codigo_autogenerado = False
            else:
                codigo_autogenerado = (
                    ProductoService._asignar_codigo_placeholder_si_vacio(data)
                )
                if codigo_autogenerado:
                    # Placeholder solo para poder persistir; el código final es post-save.
                    pass

            # Validar precios si están presentes
            ProductoPrecioHelpers.validate_precios(precios_data)

            # Validar etiquetas si están presentes
            ProductoEtiquetaHelpers.validate_etiquetas(etiquetas_data or [])

            # Validar códigos de barras si están presentes
            ProductoCodigoBarraHelpers.validate_codigos_barra(codigos_barra_data)

            ProductoService._normalizar_fks_vacias(data)

            ProductoService._asignar_unidad_medida_por_defecto_si_vacia(data)

            ProductoService._asignar_tarifa_iva_por_defecto_si_vacia(data)

            ProductoService._asignar_tarifa_inc_por_defecto_si_vacia(data)

            ProductoService._asignar_maneja_existencias_por_defecto_si_vacia(data)

            ProductoService._asignar_tipo_inventario_por_defecto_si_vacia(data, user)

            ProductoService._validar_tarifa_iva_regimen_producto(data)

            ProductoService.validate_required_fields(data, user=user)

            ProductoService.validate_unique_fields(data)

            ProductoService.validate_foreign_keys(data)

            ProductoService.validate_numeric_fields(data)

            ProductoService.validate_business_rules(data)

            # Crear producto principal
            if not serializer.is_valid():
                raise ProductoSerializerValidationError(serializer.errors)

            # Si el serializer ya estaba validado con unidad/código vacío (p. ej. tests),
            # inyectar vía save() en lugar de mutar _validated_data.
            save_kwargs: Dict[str, Any] = {}
            if serializer.validated_data.get("unidad_medida") in (None, ""):
                unidad_id = data.get("unidad_medida")
                if unidad_id not in (None, ""):
                    try:
                        save_kwargs["unidad_medida"] = UnidadDeMedida.objects.get(
                            pk=unidad_id
                        )
                    except (
                        UnidadDeMedida.DoesNotExist,
                        TypeError,
                        ValueError,
                    ):
                        save_kwargs["unidad_medida"] = (
                            ProductoService.resolver_unidad_medida_por_defecto()
                        )
                else:
                    save_kwargs["unidad_medida"] = (
                        ProductoService.resolver_unidad_medida_por_defecto()
                    )

            codigo_para_save = data.get("codigo")
            if (
                codigo_para_save not in (None, "")
                and serializer.validated_data.get("codigo") != codigo_para_save
            ):
                save_kwargs["codigo"] = codigo_para_save

            producto = serializer.save(**save_kwargs)

            if codigo_autogenerado:
                ProductoService._aplicar_codigo_autogenerado_por_id(producto)

            # Si la foto viene en base64, subirla a S3 y guardar la key en `foto`.
            foto_raw = data.get("foto")
            if foto_raw not in (None, "") and not (
                is_base64_image(foto_raw) or is_s3_key(foto_raw)
            ):
                raise ProductoValidationError(
                    campo="foto",
                    mensaje="Formato de foto inválido.",
                    solucion=(
                        "Envíe la imagen en base64 (data:image/...;base64,...) "
                        "o una key válida de S3."
                    ),
                )
            if is_base64_image(foto_raw):
                s3_key = upload_producto_foto_base64_to_s3(
                    foto_base64=foto_raw,
                    user=user,
                    producto_id=producto.id,
                )
                if not s3_key:
                    raise ProductoCreateError(
                        "No fue posible subir la foto del producto a S3."
                    )
                producto.foto = s3_key
                producto.save(update_fields=["foto"])

            # Crear precios relacionados
            ProductoPrecioHelpers.create_precios(producto, precios_data or [])

            # Crear etiquetas relacionadas
            ProductoEtiquetaHelpers.create_etiquetas(producto, etiquetas_data or [])

            # Crear códigos de barras relacionados
            ProductoCodigoBarraHelpers.create_codigos_barra(
                producto, codigos_barra_data or []
            )

            # Preparar respuesta con precios, etiquetas y códigos de barras
            response_data = ProductoPrecioHelpers.prepare_response_with_precios(
                producto, precios_data, user=user
            )
            response_data.update(
                ProductoEtiquetaHelpers.prepare_response_with_etiquetas(producto)
            )
            response_data.update(
                ProductoCodigoBarraHelpers.prepare_response_with_codigos_barra(producto)
            )

            return {
                "message": "Producto creado exitosamente",
                "data": response_data,
            }

        except (
            ProductoPermissionError,
            ProductoRequiredFieldError,
            ProductoAlreadyExistsError,
            ProductoForeignKeyError,
            ProductoValidationError,
            ProductoSerializerValidationError,
        ):
            raise
        except Exception as e:
            raise ProductoCreateError(str(e))

    @staticmethod
    def get_producto_by_id(user: "AbstractUser", producto_id: int) -> Dict[str, Any]:
        """
        Obtener producto por ID para consulta.
        """
        try:
            ProductoService.validate_permissions(user, "read")

            try:
                producto = (
                    Producto.objects.select_related(
                        "unidad_medida",
                        "grupo",
                        "subgrupo",
                        "tipo_inventario",
                        "tarifa_iva",
                        "tarifa_inc",
                        "tarifa_ibua",
                        "tipo_impuesto_licor",
                    )
                    .prefetch_related(
                        "etiquetas", "producto_precio", "producto_codigo_barra"
                    )
                    .get(id=producto_id)
                )
            except Producto.DoesNotExist:
                raise ProductoNotFoundError(
                    producto_id=producto_id,
                    mensaje="No existe producto",
                    solucion="Verificar producto no se haya eliminado. Recargar datos.",
                )

            etiquetas_map = {
                e.numero_precio: e.etiqueta for e in PrecioEtiqueta.objects.all()
            }
            serializer = ProductoReadSerializer(
                producto,
                context={"user": user, "precio_etiquetas_map": etiquetas_map},
            )
            response_data = serializer.data

            return {
                "message": "Información de producto",
                "data": response_data,
            }

        except (
            ProductoPermissionError,
            ProductoNotFoundError,
        ):
            raise
        except Exception as e:
            raise ProductoValidationError(
                mensaje=f"Error al obtener producto: {str(e)}",
                solucion="Verifique el ID del producto e intente nuevamente",
            )

    @staticmethod
    def extract_update_request_data(
        request_data: Dict[str, Any],
    ) -> Tuple[
        Dict[str, Any],
        Optional[List[Dict[str, Any]]],
        Optional[List[str]],
        Optional[List[str]],
        Optional[List[str]],
        Optional[List[int]],
    ]:
        """Extraer y separar datos del request para actualización.

        Args:
            request_data: Diccionario con datos del request

        Returns:
            Tupla con (datos_principales, precios_data, etiquetas_nuevas, etiquetas_removidas, codigos_barra_adicionados, codigos_barra_removidos)
        """
        data = request_data.copy()
        precios_data = data.pop("precios", None)
        etiquetas_nuevas = data.pop("etiquetas_nuevas", None)
        etiquetas_removidas = data.pop("etiquetas_removidas", None)
        codigos_barra_adicionados = data.pop("codigos_barra_adicionados", None)
        codigos_barra_removidos = data.pop("codigos_barra_removidos", None)
        return (
            data,
            precios_data,
            etiquetas_nuevas,
            etiquetas_removidas,
            codigos_barra_adicionados,
            codigos_barra_removidos,
        )

    @staticmethod
    @transaction.atomic
    def update_producto(
        user: "AbstractUser",
        producto_id: int,
        serializer: BaseSerializer,
        precios_data: Optional[List[Dict[str, Any]]] = None,
        etiquetas_nuevas: Optional[List[str]] = None,
        etiquetas_removidas: Optional[List[str]] = None,
        codigos_barra_adicionados: Optional[List[str]] = None,
        codigos_barra_removidos: Optional[List[int]] = None,
    ) -> Dict[str, Any]:
        """
        Actualizar producto existente con precios, etiquetas y códigos de barras.
        """
        try:
            ProductoService.validate_permissions(user, "update")

            precios_data = ProductoPrecioHelpers.sanitize_precios_data_for_user(
                user, precios_data
            )

            try:
                producto_actual = Producto.objects.get(id=producto_id)
            except Producto.DoesNotExist:
                raise ProductoNotFoundError(
                    producto_id=producto_id,
                )

            data = serializer.initial_data

            # Validar precios si están presentes
            ProductoPrecioHelpers.validate_precios(precios_data)

            # Validar etiquetas si están presentes
            ProductoEtiquetaHelpers.validate_etiquetas(etiquetas_nuevas or [])
            ProductoEtiquetaHelpers.validate_etiquetas(etiquetas_removidas or [])

            # Validar códigos de barras si están presentes (excluir el producto actual)
            ProductoCodigoBarraHelpers.validate_codigos_barra(
                codigos_barra_adicionados or [], exclude_producto_id=producto_id
            )
            ProductoCodigoBarraHelpers.validate_codigos_barra_removidos(
                codigos_barra_removidos or []
            )

            ProductoService._normalizar_fks_vacias(data)

            ProductoService._validar_tarifa_iva_regimen_producto(data)

            ProductoService.validate_required_fields(
                data, user=user, es_actualizacion=True
            )

            ProductoService.validate_unique_fields(data, exclude_id=producto_id)

            ProductoService.validate_foreign_keys(data)

            ProductoService.validate_numeric_fields(data)

            ProductoService.validate_business_rules(data)

            if producto_actual.es_kit and "costo_ultimo" in data:
                if not KitCostoService.costo_ultimo_enviado_es_editable(
                    producto_actual, data.get("costo_ultimo")
                ):
                    raise ProductoValidationError(
                        campo="costo_ultimo",
                        mensaje=(
                            "El costo último de un kit se calcula desde sus componentes "
                            "y no puede editarse manualmente."
                        ),
                        solucion=(
                            "Modifique los componentes del kit o el costo último de los insumos."
                        ),
                    )

            costo_ultimo_anterior = producto_actual.costo_ultimo

            # Actualizar producto principal
            if not serializer.is_valid():
                raise ProductoSerializerValidationError(serializer.errors)

            producto_actualizado = serializer.save()

            # Manejo de foto en update:
            # - base64: subir nueva a S3, reemplazar key y eliminar anterior.
            # - null/empty: eliminar en S3 y limpiar campo.
            # - key S3: mantener tal cual.
            foto_en_payload = "foto" in data
            if foto_en_payload:
                foto_raw = data.get("foto")
                foto_anterior = getattr(producto_actual, "foto", None)

                if foto_raw in (None, ""):
                    if is_s3_key(foto_anterior):
                        delete_producto_foto_from_s3(foto_anterior)
                    producto_actualizado.foto = None
                    producto_actualizado.save(update_fields=["foto"])
                elif is_base64_image(foto_raw):
                    nueva_key = upload_producto_foto_base64_to_s3(
                        foto_base64=foto_raw,
                        user=user,
                        producto_id=producto_actualizado.id,
                    )
                    if not nueva_key:
                        raise ProductoUpdateError(
                            "No fue posible subir la nueva foto del producto a S3."
                        )
                    if is_s3_key(foto_anterior):
                        delete_producto_foto_from_s3(foto_anterior)
                    producto_actualizado.foto = nueva_key
                    producto_actualizado.save(update_fields=["foto"])
                elif not is_s3_key(foto_raw):
                    raise ProductoValidationError(
                        campo="foto",
                        mensaje="Formato de foto inválido.",
                        solucion=(
                            "Envíe la imagen en base64 (data:image/...;base64,...) "
                            "o una key válida de S3."
                        ),
                    )

            # Actualizar precios relacionados
            ProductoPrecioHelpers.update_precios(producto_actualizado, precios_data)

            # Actualizar etiquetas relacionadas
            ProductoEtiquetaHelpers.update_etiquetas(
                producto_actualizado, etiquetas_nuevas, etiquetas_removidas
            )

            # Actualizar códigos de barras relacionados
            ProductoCodigoBarraHelpers.update_codigos_barra(
                producto_actualizado, codigos_barra_adicionados, codigos_barra_removidos
            )

            # Preparar respuesta con precios, etiquetas y códigos de barras
            response_data = ProductoPrecioHelpers.prepare_response_with_precios(
                producto_actualizado, precios_data, user=user
            )
            response_data.update(
                ProductoEtiquetaHelpers.prepare_response_with_etiquetas(
                    producto_actualizado
                )
            )
            response_data.update(
                ProductoCodigoBarraHelpers.prepare_response_with_codigos_barra(
                    producto_actualizado
                )
            )

            if producto_actualizado.es_kit:
                KitCostoService.sincronizar_costo_ultimo_kit(producto_actualizado.id)
                producto_actualizado.refresh_from_db()
            elif producto_actualizado.costo_ultimo != costo_ultimo_anterior:
                KitCostoService.propagar_costo_a_kits_padre(producto_actualizado.id)

            return {
                "message": "Producto modificado exitosamente",
                "data": response_data,
            }

        except (
            ProductoPermissionError,
            ProductoNotFoundError,
            ProductoRequiredFieldError,
            ProductoAlreadyExistsError,
            ProductoForeignKeyError,
            ProductoValidationError,
            ProductoSerializerValidationError,
        ):
            raise
        except Exception as e:
            raise ProductoUpdateError(str(e))

    @staticmethod
    def delete_producto(user: "AbstractUser", producto_id: int) -> Dict[str, Any]:
        """
        Eliminar producto.
        """
        try:
            ProductoService.validate_permissions(user, "delete")

            try:
                producto = Producto.objects.get(id=producto_id)
            except Producto.DoesNotExist:
                raise ProductoNotFoundError(
                    producto_id=producto_id,
                )

            foto_s3 = producto.foto if is_s3_key(producto.foto) else None
            result = ProductoPapeleraService.mover_a_papelera(producto, user)

            # Borrar S3 solo tras soft-delete exitoso (evita producto vivo sin foto).
            if foto_s3:
                delete_producto_foto_from_s3(foto_s3)

            return result

        except (
            ProductoPermissionError,
            ProductoNotFoundError,
            ProductoDeleteError,
            ProductoInUseError,
        ):
            raise
        except ProtectedError as e:
            error_message = (
                ProductoPapeleraService.construir_mensaje_producto_no_eliminable(e)
            )

            detail = {
                "message": "Producto está siendo usado, no se permite eliminar",
                "errors": [
                    {
                        "code": "PRO_012",
                        "message": error_message,
                        "solution": ProductoPapeleraService.SOLUCION_PRODUCTO_EN_USO,
                        "field": "producto",
                    }
                ],
            }
            raise ProductoInUseError(detail=detail)
        except RestrictedError as e:
            error_message = (
                ProductoPapeleraService.construir_mensaje_producto_no_eliminable(e)
            )

            detail = {
                "message": "Producto está siendo usado, no se permite eliminar",
                "errors": [
                    {
                        "code": "PRO_012",
                        "message": error_message,
                        "solution": ProductoPapeleraService.SOLUCION_PRODUCTO_EN_USO,
                        "field": "producto",
                    }
                ],
            }
            raise ProductoInUseError(detail=detail)
        except IntegrityError as e:
            # Manejar IntegrityError directamente
            error_str = str(e)
            error_message = ProductoService._extraer_mensaje_error_legible(error_str)
            raise ProductoDeleteError(
                mensaje=error_message,
                solucion="Verifique que el producto no esté siendo utilizado en otras operaciones. Si el problema persiste, contacte al administrador del sistema.",
            )
        except Exception as e:
            # Capturar cualquier otro error
            error_message = ProductoService._extraer_mensaje_error_legible(str(e))
            raise ProductoDeleteError(
                mensaje=error_message,
                solucion="Verifique que el producto no esté siendo utilizado en otras operaciones. Si el problema persiste, contacte al administrador del sistema.",
            )

    @staticmethod
    def _extraer_mensaje_error_legible(error_message: str) -> str:
        """Extrae un mensaje de error legible de un mensaje técnico.

        Args:
            error_message: Mensaje de error técnico

        Returns:
            Mensaje de error legible para el usuario
        """
        import re

        pattern = (
            r"Cannot delete some instances of model '(\w+)' because they are "
            r"referenced through restricted foreign keys:"
        )
        if re.search(pattern, error_message):
            return ProductoPapeleraService.MENSAJE_PRODUCTO_EN_USO

        mensaje_limpio = error_message
        if mensaje_limpio.startswith("Error al mover producto a papelera: "):
            mensaje_limpio = mensaje_limpio.replace(
                "Error al mover producto a papelera: ", ""
            )
        if mensaje_limpio.startswith("Error al eliminar producto: "):
            mensaje_limpio = mensaje_limpio.replace("Error al eliminar producto: ", "")

        if not mensaje_limpio or mensaje_limpio.strip() == "Error al eliminar producto":
            return "Ha ocurrido un error inesperado al eliminar el producto."

        return mensaje_limpio.strip()

    @staticmethod
    def _eliminar_relaciones_kit_para_borrado_masivo(
        producto_ids: Optional[Iterable[int]] = None,
    ) -> int:
        """Quita líneas de kit que bloquean el borrado (RESTRICT en componente).

        Si producto_ids es None, elimina todas las relaciones de kit del tenant.
        """
        qs = KitComponente.objects.all()
        if producto_ids is not None:
            ids = list(producto_ids)
            if not ids:
                return 0
            qs = qs.filter(
                Q(producto_kit_id__in=ids) | Q(producto_componente_id__in=ids)
            )
        eliminados, _ = qs.delete()
        return eliminados

    @staticmethod
    def delete_many(request):
        """
        Eliminación masiva por ids (desarma kits afectados antes de cada producto).
        """
        ids = DeleteManyService.parse_ids(request)
        ProductoService._eliminar_relaciones_kit_para_borrado_masivo(producto_ids=ids)
        return DeleteManyService.delete_many_for_service(
            request,
            ProductoService,
            model_name_plural="productos",
        )

    @staticmethod
    def _producto_ids_con_uso_operativo() -> Set[int]:
        """
        Dependencias que impiden borrado (no precios/códigos hijos en CASCADE).
        """
        from ewoa.inventory.models.documentos import DocumentoItem, SaldoProducto

        ids: Set[int] = set()
        ids.update(DocumentoItem.objects.values_list("producto_id", flat=True))
        ids.update(SaldoProducto.objects.values_list("producto_id", flat=True))
        ids.update(KitComponente.objects.values_list("producto_kit_id", flat=True))
        ids.update(
            KitComponente.objects.values_list("producto_componente_id", flat=True)
        )
        return ids

    @staticmethod
    def delete_all(request):
        """
        Eliminar todos los productos sin uso operativo (documentos, saldos, kits).
        """
        try:
            if not request.user.has_perm("inventory.delete_producto"):
                raise AccionInvalidaError("delete_all")

            kits_eliminados = (
                ProductoService._eliminar_relaciones_kit_para_borrado_masivo()
            )

            total_records = Producto.objects.count()
            if total_records == 0:
                return {
                    "message": "No hay productos para eliminar",
                    "data": {
                        "eliminados": 0,
                        "no_eliminados": 0,
                        "kits_componentes_eliminados": kits_eliminados,
                    },
                }

            records_en_uso_ids = ProductoService._producto_ids_con_uso_operativo()
            no_eliminados = len(records_en_uso_ids)
            records_eliminables = Producto.objects.exclude(id__in=records_en_uso_ids)
            eliminados = records_eliminables.count()
            records_eliminables.delete()

            create_log_manual(
                request=request,
                action_description="Eliminación masiva de productos",
                additional_data={
                    "tipo_accion": "eliminacion_masiva_productos",
                    "user_id": request.user.id,
                    "username": request.user.username,
                    "eliminados": eliminados,
                    "no_eliminados": no_eliminados,
                    "kits_componentes_eliminados": kits_eliminados,
                },
            )

            return {
                "message": "productos eliminados exitosamente",
                "data": {
                    "eliminados": eliminados,
                    "no_eliminados": no_eliminados,
                    "kits_componentes_eliminados": kits_eliminados,
                },
            }

        except AccionInvalidaError:
            raise
        except Exception as e:
            raise ProductoDeleteError(str(e))
