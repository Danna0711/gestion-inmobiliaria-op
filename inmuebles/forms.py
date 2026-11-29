from django import forms
from django.forms import BaseInlineFormSet, inlineformset_factory

from .formato import ETIQUETAS, ETIQUETAS_OFERTA
from .models import Contrato, Documento, Inmueble, OfertaComercial, Poliza, Propietario


class BootstrapFormMixin:
    """Aplica las clases de Bootstrap 5 a todos los campos del formulario."""

    def aplicar_estilos(self):
        for campo in self.fields.values():
            widget = campo.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs["class"] = "form-check-input"
            elif isinstance(widget, forms.Select):
                widget.attrs["class"] = "form-select"
            else:
                widget.attrs["class"] = "form-control"
            if isinstance(widget, forms.Textarea):
                widget.attrs["rows"] = 2
        for nombre, etiqueta in ETIQUETAS.items():
            if nombre in self.fields:
                self.fields[nombre].label = etiqueta


class PropietarioForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Propietario
        fields = "__all__"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.aplicar_estilos()


class InmuebleForm(BootstrapFormMixin, forms.ModelForm):
    """
    Formulario general del inmueble (una sola ficha para todos los tipos).
    Los campos se agrupan en secciones; algunas secciones solo se muestran
    para ciertos tipos de inmueble (ver 'tipos'), tal como lo definió la
    empresa: KVA, altura y uso de suelo para bodegas y locales. La información
    adicional está disponible para todos los tipos.
    """

    # (titulo, campos, tipos en los que se muestra; None = siempre)
    AYUDAS = {
        "uso_suelo": "Actividad que se realiza en el inmueble.",
        "informacion_adicional": "Notas u observaciones del inmueble que no tengan un campo propio.",
        "capacidad_piso": "Toneladas que soporta el piso por metro cuadrado.",
        "margen_negociacion": "Dato interno: no aparece en la ficha PDF.",
        "impuesto_predial": "Dato interno: no aparece en la ficha PDF.",
    }

    SECCIONES = [
        ("Captación", ["propietario", "id_captacion", "nombre_agente", "estado"], None),
        ("Ubicación", ["ciudad", "departamento", "barrio", "direccion", "propiedad_horizontal", "nombre_conjunto"], None),
        (
            "Características generales",
            [
                "tipo_inmueble", "estrato", "piso", "anos_construccion", "remodelado",
                "area_construida", "area_privada", "habitaciones", "oficinas", "banos",
                "garajes", "depositos", "ascensores",
            ],
            None,
        ),
        ("Servicios", ["servicio_agua", "servicio_luz", "servicio_gas"], None),
        (
            "Zonas comunes de la propiedad horizontal",
            [
                "aptos_por_piso", "total_unidades", "no_pisos",
                "vigilancia", "parqueadero_visitantes", "areas_comunes", "club_house",
            ],
            "ph",  # solo si se marca «Propiedad horizontal (PH)»
        ),
        (
            "Datos de bodega y local",
            [
                "kva", "altura", "uso_suelo", "area_libre", "area_administrativa",
                "capacidad_piso", "muelles", "entradas_nivel",
            ],
            ["bodega", "local"],
        ),
        ("Valores internos", ["margen_negociacion", "impuesto_predial"], None),
        ("Matrículas inmobiliarias", ["matricula_1", "matricula_2"], None),
        ("Información adicional", ["informacion_adicional"], None),
    ]

    class Meta:
        model = Inmueble
        # El valor y la administración se toman de la primera oferta comercial
        exclude = ["valor_transaccion", "valor_administracion"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.aplicar_estilos()
        for nombre, ayuda in self.AYUDAS.items():
            if nombre in self.fields:
                self.fields[nombre].help_text = ayuda
        if "informacion_adicional" in self.fields:
            self.fields["informacion_adicional"].widget.attrs["rows"] = 5
        if "nombre_conjunto" in self.fields:
            self.fields["nombre_conjunto"].label = "Nombre de la PH"
            self.fields["nombre_conjunto"].widget.attrs["placeholder"] = "Ej.: Conjunto Residencial Los Pinos"
        if "propietario" in self.fields:
            self.fields["propietario"].required = False  # se valida en clean(): existente o nuevo

    # La vista lo pone en True cuando el propietario se registra desde este mismo formulario
    crear_propietario = False

    def clean(self):
        datos = super().clean()
        if "propietario" in self.fields and not self.crear_propietario and not datos.get("propietario"):
            self.add_error("propietario", "Elige el propietario o marca «Registrar un propietario nuevo».")
        tipo = datos.get("tipo_inmueble")
        # Oficinas solo para bodegas y locales; en lotes no hay habitaciones ni oficinas
        if tipo in Inmueble.TIPOS_CON_OFICINAS:
            datos["habitaciones"] = 0
        elif tipo in Inmueble.TIPOS_LOTE:
            datos["habitaciones"] = 0
            datos["oficinas"] = None
            datos["ascensores"] = False
        else:
            datos["oficinas"] = None
        # Propiedad horizontal: si se marca, se escribe su nombre; si no, no va nada
        if datos.get("propiedad_horizontal"):
            if not (datos.get("nombre_conjunto") or "").strip():
                self.add_error("nombre_conjunto", "Escribe el nombre de la propiedad horizontal.")
        else:
            for campo in Inmueble.CAMPOS_PH:
                if campo in self.fields:
                    datos[campo] = False if isinstance(self.fields[campo], forms.BooleanField) else None
        return datos

    def secciones(self):
        """Devuelve las secciones con sus campos ya enlazados al formulario."""
        usados = set()
        resultado = []
        for titulo, nombres, tipos in self.SECCIONES:
            campos = [self[n] for n in nombres if n in self.fields]
            usados.update(n for n in nombres if n in self.fields)
            if campos:
                resultado.append({
                    "titulo": titulo, "campos": campos,
                    "tipos": ",".join(tipos) if isinstance(tipos, (list, tuple)) else "",
                    "solo_ph": tipos == "ph",
                })
        restantes = [self[n] for n in self.fields if n not in usados]
        if restantes:
            resultado.append({"titulo": "Otros datos", "campos": restantes, "tipos": ""})
        return resultado


# ----------------------------- FOTOGRAFÍAS -----------------------------

TAMANO_MAXIMO_FOTO = 8 * 1024 * 1024  # 8 MB por fotografía


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    """Campo que acepta varias imágenes en una sola subida."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput(attrs={"accept": "image/*"}))
        kwargs.setdefault(
            "error_messages",
            {
                "invalid_image": "Uno de los archivos no es una imagen válida (usa JPG, PNG o WEBP).",
                "required": "Selecciona al menos una fotografía.",
            },
        )
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        limpiar_uno = super().clean
        if isinstance(data, (list, tuple)):
            resultado = [limpiar_uno(d, initial) for d in data if d]
        else:
            resultado = [limpiar_uno(data, initial)] if data else []
        if not resultado:
            raise forms.ValidationError(self.error_messages["required"], code="required")
        for archivo in resultado:
            if archivo.size > TAMANO_MAXIMO_FOTO:
                raise forms.ValidationError(
                    f"La fotografía «{archivo.name}» supera el tamaño máximo de 8 MB."
                )
        return resultado


class FotografiaSubirForm(forms.Form):
    archivos = MultipleImageField(label="Fotografías")
    etiqueta = forms.CharField(label="Etiqueta (opcional)", max_length=50, required=False)


# ------------------------------ DOCUMENTOS ------------------------------

TAMANO_MAXIMO_DOCUMENTO = 15 * 1024 * 1024  # 15 MB por documento
EXTENSIONES_DOCUMENTO = ("pdf", "doc", "docx", "xls", "xlsx", "jpg", "jpeg", "png")


class MultipleDocumentField(forms.FileField):
    """Campo que acepta varios documentos (PDF, Word, Excel o imagen) en una sola subida."""

    def __init__(self, *args, **kwargs):
        accept = ",".join("." + e for e in EXTENSIONES_DOCUMENTO)
        kwargs.setdefault("widget", MultipleFileInput(attrs={"accept": accept}))
        kwargs.setdefault("error_messages", {"required": "Selecciona al menos un documento."})
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        limpiar_uno = super().clean
        if isinstance(data, (list, tuple)):
            resultado = [limpiar_uno(d, initial) for d in data if d]
        else:
            resultado = [limpiar_uno(data, initial)] if data else []
        if not resultado:
            raise forms.ValidationError(self.error_messages["required"], code="required")
        for archivo in resultado:
            extension = archivo.name.rsplit(".", 1)[-1].lower() if "." in archivo.name else ""
            if extension not in EXTENSIONES_DOCUMENTO:
                raise forms.ValidationError(
                    f"«{archivo.name}» no es un formato permitido (usa PDF, Word, Excel, JPG o PNG)."
                )
            if archivo.size > TAMANO_MAXIMO_DOCUMENTO:
                raise forms.ValidationError(
                    f"El documento «{archivo.name}» supera el tamaño máximo de 15 MB."
                )
        return resultado


class DocumentoSubirForm(forms.Form):
    tipo_documento = forms.ChoiceField(
        label="Tipo de documento",
        choices=Documento.TIPO_DOCUMENTO_CHOICES,
        error_messages={"required": "Selecciona el tipo de documento."},
    )
    archivos = MultipleDocumentField(label="Documentos")


# ------------------------------- PÓLIZAS -------------------------------

def validar_documento_adjunto(archivo):
    """Valida el formato y el tamaño de un documento adjunto (pólizas y contratos)."""
    # Si no se subió uno nuevo (o se marcó "borrar"), no hay nada que validar
    if not archivo or not hasattr(archivo, "size") or not hasattr(archivo, "content_type"):
        return archivo
    extension = archivo.name.rsplit(".", 1)[-1].lower() if "." in archivo.name else ""
    if extension not in EXTENSIONES_DOCUMENTO:
        raise forms.ValidationError(
            f"«{archivo.name}» no es un formato permitido (usa PDF, Word, Excel, JPG o PNG)."
        )
    if archivo.size > TAMANO_MAXIMO_DOCUMENTO:
        raise forms.ValidationError(
            f"El documento «{archivo.name}» supera el tamaño máximo de 15 MB."
        )
    return archivo


class _InmuebleOpcionalMixin:
    """Muestra el inmueble como una lista opcional: se puede dejar sin inmueble."""

    texto_sin_inmueble = "Sin inmueble"

    def preparar_inmueble(self, con_inmueble):
        if not con_inmueble:
            self.fields.pop("inmueble", None)
            return
        campo = self.fields["inmueble"]
        campo.required = False
        campo.empty_label = self.texto_sin_inmueble
        campo.queryset = Inmueble.objects.select_related("propietario").order_by("direccion")
        campo.label = "Inmueble (opcional)"


class PolizaForm(_InmuebleOpcionalMixin, BootstrapFormMixin, forms.ModelForm):
    """Póliza de un inmueble o independiente (con_inmueble=False cuando se registra desde un inmueble)."""

    texto_sin_inmueble = "Sin inmueble (póliza independiente)"

    class Meta:
        model = Poliza
        fields = ["inmueble", "tomador", "nombre_poliza", "valor", "fecha_vencimiento", "numero_contrato", "archivo"]
        widgets = {
            "fecha_vencimiento": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "archivo": forms.ClearableFileInput(
                attrs={"accept": ".pdf,.doc,.docx,.xls,.xlsx,.jpg,.jpeg,.png"}
            ),
        }

    def __init__(self, *args, con_inmueble=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.preparar_inmueble(con_inmueble)
        self.aplicar_estilos()
        self.fields["tomador"].label = "Tomador o asegurado (opcional)"
        self.fields["archivo"].label = "Documento de la póliza (opcional)"
        self.fields["archivo"].help_text = "PDF, Word, Excel, JPG o PNG, hasta 15 MB."

    def clean_archivo(self):
        return validar_documento_adjunto(self.cleaned_data.get("archivo"))

    def clean_valor(self):
        valor = self.cleaned_data["valor"]
        if valor < 0:
            raise forms.ValidationError("El valor de la póliza no puede ser negativo.")
        return valor

    def clean(self):
        datos = super().clean()
        # Una póliza independiente debe decir de quién es
        if "inmueble" in self.fields and not datos.get("inmueble") and not datos.get("tomador"):
            self.add_error("tomador", "Escribe el tomador o asegurado, o elige el inmueble de la póliza.")
        return datos


# ------------------------------ CONTRATOS ------------------------------

class ContratoForm(_InmuebleOpcionalMixin, BootstrapFormMixin, forms.ModelForm):
    texto_sin_inmueble = "Sin inmueble (contrato independiente)"

    class Meta:
        model = Contrato
        fields = ["nombre", "fecha_vencimiento", "inmueble", "archivo"]
        widgets = {
            "fecha_vencimiento": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "archivo": forms.ClearableFileInput(
                attrs={"accept": ".pdf,.doc,.docx,.xls,.xlsx,.jpg,.jpeg,.png"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.preparar_inmueble(True)
        self.aplicar_estilos()
        self.fields["nombre"].widget.attrs["placeholder"] = "Ej.: Arrendamiento local Calle 80, Consignación bodega Funza"
        self.fields["archivo"].label = "Documento del contrato (opcional)"
        self.fields["archivo"].help_text = "PDF, Word, Excel, JPG o PNG, hasta 15 MB."

    def clean_archivo(self):
        return validar_documento_adjunto(self.cleaned_data.get("archivo"))


# --------------------------- BÚSQUEDA Y FILTROS ---------------------------

def _a_entero(texto):
    """'$ 300.000.000' -> 300000000. Acepta puntos, comas, espacios y el signo $."""
    limpio = texto.replace("$", "").replace(".", "").replace(",", "").replace(" ", "")
    if not limpio.isdigit():
        raise forms.ValidationError("Escribe solo números, por ejemplo 300.000.000.")
    return int(limpio)


class BusquedaInmuebleForm(forms.Form):
    """Filtros del listado de inmuebles (RF14). Todos son opcionales y se combinan entre sí."""

    ORDEN_CHOICES = [
        ("", "Más recientes primero"),
        ("precio_asc", "Precio: menor a mayor"),
        ("precio_desc", "Precio: mayor a menor"),
        ("habitaciones_desc", "Más habitaciones primero"),
    ]

    q = forms.CharField(required=False, label="Buscar")
    tipo = forms.ChoiceField(required=False, label="Tipo",
                             choices=[("", "Todos los tipos")] + Inmueble.TIPO_INMUEBLE_CHOICES)
    estado = forms.ChoiceField(required=False, label="Estado",
                               choices=[("", "Todos los estados")] + Inmueble.ESTADO_CHOICES)
    modalidad = forms.ChoiceField(required=False, label="Modalidad",
                                  choices=[("", "Venta o arriendo")] + OfertaComercial.MODALIDAD_CHOICES)
    ciudad = forms.ChoiceField(required=False, label="Ciudad")
    barrio = forms.CharField(required=False, label="Barrio", max_length=100)
    precio_min = forms.CharField(required=False, label="Precio desde")
    precio_max = forms.CharField(required=False, label="Precio hasta")
    habitaciones_min = forms.IntegerField(required=False, label="Habitaciones (mínimo)", min_value=0,
                                          error_messages={"min_value": "Las habitaciones no pueden ser negativas.",
                                                          "invalid": "Escribe un número entero de habitaciones."})
    orden = forms.ChoiceField(required=False, label="Ordenar por", choices=ORDEN_CHOICES)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        ciudades = (
            Inmueble.objects.order_by("ciudad").values_list("ciudad", flat=True).distinct()
        )
        self.fields["ciudad"].choices = [("", "Todas las ciudades")] + [(c, c) for c in ciudades]
        self.fields["q"].widget.attrs["placeholder"] = (
            "Buscar por dirección, ciudad, barrio, conjunto, propietario o ID de captación"
        )
        self.fields["precio_min"].widget.attrs["placeholder"] = "Ej.: 200.000.000"
        self.fields["precio_max"].widget.attrs["placeholder"] = "Ej.: 500.000.000"
        for nombre, campo in self.fields.items():
            campo.widget.attrs["class"] = (
                "form-select" if isinstance(campo.widget, forms.Select) else "form-control"
            )

    def clean_precio_min(self):
        texto = self.cleaned_data.get("precio_min", "").strip()
        return _a_entero(texto) if texto else None

    def clean_precio_max(self):
        texto = self.cleaned_data.get("precio_max", "").strip()
        return _a_entero(texto) if texto else None

    def clean(self):
        datos = super().clean()
        minimo, maximo = datos.get("precio_min"), datos.get("precio_max")
        if minimo is not None and maximo is not None and minimo > maximo:
            self.add_error("precio_max", "El precio hasta debe ser mayor o igual al precio desde.")
        return datos

    # campos que se muestran en el panel de filtros avanzados
    AVANZADOS = ("modalidad", "ciudad", "barrio", "precio_min", "precio_max", "habitaciones_min", "orden")

    def hay_avanzados(self):
        return any(self.data.get(n) for n in self.AVANZADOS)


# ------------------------- OFERTAS COMERCIALES -------------------------

class OfertaForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = OfertaComercial
        exclude = ["inmueble"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.aplicar_estilos()
        for nombre, etiqueta in ETIQUETAS_OFERTA.items():
            self.fields[nombre].label = etiqueta
        self.fields["titulo"].widget.attrs["placeholder"] = "Ej.: Opción 1 - 4.000 m² con estantería"
        self.fields["modalidad"].choices = [("", "Selecciona…")] + OfertaComercial.MODALIDAD_CHOICES

    def clean_valor(self):
        valor = self.cleaned_data["valor"]
        if valor is not None and valor <= 0:
            raise forms.ValidationError("El valor debe ser mayor que cero.")
        return valor

    def clean_area(self):
        area = self.cleaned_data.get("area")
        if area is not None and area <= 0:
            raise forms.ValidationError("El área debe ser mayor que cero.")
        return area


class BaseOfertaFormSet(BaseInlineFormSet):
    def ofertas_vigentes(self):
        """Formularios de oferta diligenciados y no marcados para eliminar, en orden."""
        return [
            f for f in self.forms
            if getattr(f, "cleaned_data", None) and not f.cleaned_data.get("DELETE")
        ]

    def clean(self):
        super().clean()
        if any(self.errors):
            return
        if not self.ofertas_vigentes():
            raise forms.ValidationError("Registra al menos una oferta comercial.")


OfertaFormSet = inlineformset_factory(
    Inmueble, OfertaComercial, form=OfertaForm, formset=BaseOfertaFormSet,
    extra=0, min_num=1, validate_min=False, can_delete=True,
)
