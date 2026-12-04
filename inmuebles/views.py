import io
import mimetypes
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import CreateView, DeleteView, DetailView, ListView, UpdateView

from . import ficha, formato
from .forms import (
    BusquedaInmuebleForm, DocumentoSubirForm, FotografiaSubirForm, InmuebleForm, OfertaFormSet,
    ContratoForm, PolizaForm, PropietarioForm,
)
from .models import (
    ArchivoContrato, ArchivoPoliza, Contrato, Documento, Fotografia, Inmueble, OfertaComercial, Poliza, Propietario,
)


def polizas_en_alerta():
    """Pólizas vencidas o que vencen en los próximos días (ver formato.DIAS_AVISO_POLIZA)."""
    limite = timezone.localdate() + timedelta(days=formato.DIAS_AVISO_POLIZA)
    return Poliza.objects.filter(fecha_vencimiento__lte=limite)


def contratos_en_alerta():
    """Contratos vencidos o que vencen en los próximos días (ver formato.DIAS_AVISO_CONTRATO)."""
    limite = timezone.localdate() + timedelta(days=formato.DIAS_AVISO_CONTRATO)
    return Contrato.objects.filter(fecha_vencimiento__lte=limite)


def _guardar_adjuntos(request, objeto, modelo_archivo, campo, archivos):
    """Guarda los documentos nuevos de una póliza o un contrato y quita los que se marcaron.

    Los marcados para quitar llegan en la lista «quitar_archivo» (ids) y solo se aceptan
    si pertenecen a este objeto. Al quitarlos también se borran del disco.
    """
    for archivo in archivos:
        modelo_archivo.objects.create(**{campo: objeto}, archivo=archivo)
    ids = [i for i in request.POST.getlist("quitar_archivo") if i.isdigit()]
    for adjunto in modelo_archivo.objects.filter(**{campo: objeto}, pk__in=ids):
        adjunto.archivo.delete(save=False)
        adjunto.delete()


def _borrar_adjuntos(objeto):
    """Borra del disco todos los documentos de una póliza o un contrato."""
    for adjunto in objeto.archivos.all():
        adjunto.archivo.delete(save=False)


# ----------------------------- INMUEBLES -----------------------------

class InmuebleListView(LoginRequiredMixin, ListView):
    """Listado con búsqueda y filtros combinados (RF14)."""

    model = Inmueble
    template_name = "inmuebles/inmueble_list.html"
    context_object_name = "inmuebles"
    paginate_by = 15

    ORDENES = {
        "": ["-id"],
        "precio_asc": ["valor_transaccion", "-id"],
        "precio_desc": ["-valor_transaccion", "-id"],
        "habitaciones_desc": ["-habitaciones", "-id"],
    }

    def get_queryset(self):
        self.form_busqueda = BusquedaInmuebleForm(self.request.GET or None)
        qs = Inmueble.objects.select_related("propietario").annotate(num_ofertas=Count("ofertas"))
        if not self.form_busqueda.is_bound:
            return qs.order_by(*self.ORDENES[""])
        self.form_busqueda.is_valid()
        # Si algún filtro tiene error se muestra el mensaje y se aplican solo los filtros válidos
        f = self.form_busqueda.cleaned_data
        q = (f.get("q") or "").strip()
        if q:
            qs = qs.filter(
                Q(direccion__icontains=q)
                | Q(ciudad__icontains=q)
                | Q(barrio__icontains=q)
                | Q(nombre_conjunto__icontains=q)
                | Q(id_captacion__icontains=q)
                | Q(propietario__nombre_completo__icontains=q)
            )
        if f.get("tipo"):
            qs = qs.filter(tipo_inmueble=f["tipo"])
        if f.get("estado"):
            qs = qs.filter(estado=f["estado"])
        if f.get("ciudad"):
            qs = qs.filter(ciudad__iexact=f["ciudad"])
        barrio = (f.get("barrio") or "").strip()
        if barrio:
            qs = qs.filter(barrio__icontains=barrio)
        # Precio y modalidad se buscan en las ofertas: basta con que UNA oferta cumpla todo
        condiciones = {}
        if f.get("modalidad"):
            condiciones["modalidad"] = f["modalidad"]
        if f.get("precio_min") is not None:
            condiciones["valor__gte"] = f["precio_min"]
        if f.get("precio_max") is not None:
            condiciones["valor__lte"] = f["precio_max"]
        if condiciones:
            qs = qs.filter(
                Exists(OfertaComercial.objects.filter(inmueble=OuterRef("pk"), **condiciones))
            )
        if f.get("habitaciones_min") is not None:
            qs = qs.filter(habitaciones__gte=f["habitaciones_min"])
        return qs.order_by(*self.ORDENES.get(f.get("orden") or "", self.ORDENES[""]))

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        form = self.form_busqueda
        ctx["form_busqueda"] = form
        ctx["filtros_activos"] = form.is_bound and any(
            (v or "").strip() for k, v in self.request.GET.items() if k != "page"
        )
        ctx["mostrar_avanzados"] = form.is_bound and (form.hay_avanzados() or bool(form.errors))
        ctx["total"] = ctx["paginator"].count if ctx.get("paginator") else len(ctx["inmuebles"])
        # conserva los filtros al cambiar de página
        params = self.request.GET.copy()
        params.pop("page", None)
        ctx["filtros_url"] = params.urlencode()
        ctx["polizas_alerta"] = polizas_en_alerta().count()
        return ctx


class InmuebleDetailView(LoginRequiredMixin, DetailView):
    model = Inmueble
    template_name = "inmuebles/inmueble_detail.html"
    context_object_name = "inmueble"

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        obj = self.object
        campos = []
        tiene_ofertas = obj.ofertas.exists()
        no_aplican = obj.campos_que_no_aplican()
        for f in obj._meta.fields:
            if f.name in ("id", "propietario", "informacion_adicional") or f.name in no_aplican:
                continue
            # Con ofertas registradas, los valores se muestran en la tarjeta de ofertas
            if tiene_ofertas and f.name in ("valor_transaccion", "valor_administracion"):
                continue
            valor = getattr(obj, f.name)
            if valor in (None, ""):
                continue
            if f.choices:
                valor = getattr(obj, f"get_{f.name}_display")()
            elif isinstance(valor, bool):
                valor = "Sí" if valor else "No"
            elif f.name in formato.CAMPOS_DINERO:
                valor = formato.pesos(valor)
            elif isinstance(valor, Decimal):
                valor = formato.numero(valor)
            elif isinstance(valor, date):
                valor = formato.fecha(valor)
            campos.append((formato.ETIQUETAS.get(f.name, f.verbose_name.capitalize()), valor))
        ctx["campos"] = campos
        ctx["fotos"] = obj.fotografias.all()
        ctx["ofertas"] = [formato.resumen_oferta(o, n) for n, o in enumerate(obj.ofertas.all(), 1)]
        ctx["ficha_nombre"] = ficha.nombre_archivo(obj)
        ctx["ficha_mensaje"] = ficha.mensaje_compartir(obj)
        ctx["form_foto"] = FotografiaSubirForm()
        ctx["documentos"] = obj.documentos.order_by("tipo_documento", "id")
        ctx["form_doc"] = DocumentoSubirForm()
        hoy = timezone.localdate()
        polizas = []
        for p in obj.polizas.prefetch_related("archivos").order_by("fecha_vencimiento"):
            estado, dias, texto = formato.estado_poliza(p.fecha_vencimiento, hoy)
            polizas.append({"obj": p, "estado": estado, "texto": texto})
        ctx["polizas"] = polizas
        ctx["polizas_alerta"] = sum(1 for p in polizas if p["estado"] != "vigente")
        contratos = []
        for c in obj.contratos.prefetch_related("archivos").order_by("fecha_vencimiento"):
            estado, dias, texto = formato.estado_contrato(c.fecha_vencimiento, hoy)
            contratos.append({"obj": c, "estado": estado, "texto": texto})
        ctx["contratos"] = contratos
        return ctx


class _InmuebleConOfertasMixin:
    """Guarda el inmueble junto con sus ofertas comerciales (mínimo una)."""

    model = Inmueble
    form_class = InmuebleForm
    template_name = "inmuebles/inmueble_form.html"
    mensaje_exito = ""

    def get_success_url(self):
        return reverse_lazy("inmueble_detail", args=[self.object.pk])

    def get_ofertas(self, data=None):
        instancia = self.object if self.object is not None else Inmueble()
        return OfertaFormSet(data, instance=instancia, prefix="ofertas")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx.setdefault("ofertas", self.get_ofertas())
        ctx.setdefault("nuevo_propietario", PropietarioForm(prefix="nuevo"))
        ctx.setdefault("crear_propietario", False)
        ctx["titulo"] = self.titulo
        return ctx

    def post(self, request, *args, **kwargs):
        self.object = self.get_object() if self.es_edicion else None
        crear = request.POST.get("crear_propietario") == "1"
        form = self.get_form()
        form.crear_propietario = crear
        ofertas = self.get_ofertas(request.POST)
        nuevo = PropietarioForm(request.POST if crear else None, prefix="nuevo")
        validos = [form.is_valid(), ofertas.is_valid(), nuevo.is_valid() if crear else True]
        if all(validos):
            return self.guardar(form, ofertas, nuevo if crear else None)
        return self.render_to_response(self.get_context_data(
            form=form, ofertas=ofertas, nuevo_propietario=nuevo, crear_propietario=crear,
        ))

    @transaction.atomic
    def guardar(self, form, ofertas, nuevo_propietario=None):
        mensaje = self.mensaje_exito
        # El propietario nuevo se guarda en la misma transacción: si algo falla, no queda a medias
        if nuevo_propietario is not None:
            propietario = nuevo_propietario.save()
            form.instance.propietario = propietario
            mensaje += f" También se registró el propietario {propietario.nombre_completo}."
        # El valor principal del inmueble (listado y orden por precio) es el de la primera oferta
        primera = ofertas.ofertas_vigentes()[0].cleaned_data
        form.instance.valor_transaccion = primera["valor"]
        form.instance.valor_administracion = primera.get("valor_administracion")
        self.object = form.save()
        ofertas.instance = self.object
        ofertas.save()
        messages.success(self.request, mensaje)
        return redirect(self.get_success_url())


class InmuebleCreateView(LoginRequiredMixin, _InmuebleConOfertasMixin, CreateView):
    es_edicion = False
    titulo = "Registrar inmueble"
    mensaje_exito = "El inmueble se registró correctamente."


class InmuebleUpdateView(LoginRequiredMixin, _InmuebleConOfertasMixin, UpdateView):
    es_edicion = True
    titulo = "Editar inmueble"
    mensaje_exito = "Los cambios se guardaron correctamente."


def borrar_archivos_de_inmueble(inmueble):
    """Borra del disco las fotografías, documentos y archivos de pólizas de un inmueble."""
    for foto in inmueble.fotografias.all():
        foto.archivo.delete(save=False)
    for doc in inmueble.documentos.all():
        doc.archivo.delete(save=False)
    for adjunto in ArchivoPoliza.objects.filter(poliza__inmueble=inmueble):
        adjunto.archivo.delete(save=False)


class InmuebleDeleteView(LoginRequiredMixin, DeleteView):
    model = Inmueble
    template_name = "inmuebles/inmueble_confirm_delete.html"
    success_url = reverse_lazy("inmueble_list")

    def form_valid(self, form):
        borrar_archivos_de_inmueble(self.object)
        messages.success(self.request, "El inmueble se eliminó.")
        return super().form_valid(form)


# ---------------------------- PROPIETARIOS ----------------------------

class PropietarioListView(LoginRequiredMixin, ListView):
    model = Propietario
    template_name = "inmuebles/propietario_list.html"
    context_object_name = "propietarios"
    paginate_by = 20

    def get_queryset(self):
        # El número de inmuebles se calcula en la misma consulta (evita una consulta por fila)
        qs = Propietario.objects.annotate(num_inmuebles=Count("inmuebles")).order_by("nombre_completo")
        q = self.request.GET.get("q", "").strip()
        if q:
            qs = qs.filter(
                Q(nombre_completo__icontains=q) | Q(numero_identificacion__icontains=q)
            )
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["q"] = self.request.GET.get("q", "")
        return ctx


class _PropietarioSuccessMixin:
    """Si se llegó desde el formulario de inmueble (?next=...), regresa allí."""

    def get_success_url(self):
        destino = self.request.GET.get("next", "")
        if destino and url_has_allowed_host_and_scheme(destino, allowed_hosts=None):
            return destino
        return reverse_lazy("propietario_list")


class PropietarioCreateView(LoginRequiredMixin, _PropietarioSuccessMixin, CreateView):
    model = Propietario
    form_class = PropietarioForm
    template_name = "inmuebles/propietario_form.html"

    def form_valid(self, form):
        messages.success(self.request, "El propietario se registró correctamente.")
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["titulo"] = "Registrar propietario"
        return ctx


class PropietarioUpdateView(LoginRequiredMixin, _PropietarioSuccessMixin, UpdateView):
    model = Propietario
    form_class = PropietarioForm
    template_name = "inmuebles/propietario_form.html"

    def form_valid(self, form):
        messages.success(self.request, "Los cambios se guardaron correctamente.")
        return super().form_valid(form)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["titulo"] = "Editar propietario"
        return ctx


class PropietarioDeleteView(LoginRequiredMixin, DeleteView):
    """Elimina un propietario. Si tiene inmuebles, se eliminan también (con sus archivos),
    pero solo después de que el usuario lo confirme marcando la casilla."""

    model = Propietario
    template_name = "inmuebles/propietario_confirm_delete.html"
    success_url = reverse_lazy("propietario_list")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["inmuebles"] = self.object.inmuebles.order_by("direccion")
        return ctx

    def form_valid(self, form):
        inmuebles = list(self.object.inmuebles.all())
        if inmuebles and self.request.POST.get("confirmar_inmuebles") != "1":
            messages.error(
                self.request,
                "Marca la casilla para confirmar que también se eliminarán sus inmuebles.",
            )
            return self.render_to_response(self.get_context_data())
        for inmueble in inmuebles:
            borrar_archivos_de_inmueble(inmueble)
        nombre = self.object.nombre_completo
        respuesta = super().form_valid(form)
        if inmuebles:
            cantidad = "1 inmueble" if len(inmuebles) == 1 else f"{len(inmuebles)} inmuebles"
            messages.success(self.request, f"Se eliminó a {nombre} y su(s) {cantidad}.")
        else:
            messages.success(self.request, f"Se eliminó a {nombre}.")
        return respuesta


# ---------------------------- FOTOGRAFÍAS ----------------------------

LADO_MAXIMO_FOTO = 1920  # píxeles del lado más largo; suficiente para pantalla y para la ficha


def reducir_foto(archivo):
    """Reduce la foto a 1920 px como máximo y la guarda en JPEG, para ahorrar espacio en el servidor.

    Una foto de celular de 4 a 8 MB queda en unos 300 a 600 KB, sin pérdida visible.
    """
    from PIL import Image, ImageOps

    archivo.seek(0)
    with Image.open(archivo) as img:
        img = ImageOps.exif_transpose(img)  # respeta la orientación con que se tomó la foto
        if img.mode in ("RGBA", "LA", "P"):
            fondo = Image.new("RGB", img.size, "white")
            img = img.convert("RGBA")
            fondo.paste(img, mask=img.getchannel("A"))
            img = fondo
        else:
            img = img.convert("RGB")
        img.thumbnail((LADO_MAXIMO_FOTO, LADO_MAXIMO_FOTO), Image.LANCZOS)
        memoria = io.BytesIO()
        img.save(memoria, "JPEG", quality=85, optimize=True)
    nombre = Path(archivo.name).stem + ".jpg"
    return ContentFile(memoria.getvalue(), name=nombre)


class FotografiaSubirView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        inmueble = get_object_or_404(Inmueble, pk=pk)
        form = FotografiaSubirForm(request.POST, request.FILES)
        if form.is_valid():
            etiqueta = form.cleaned_data["etiqueta"].strip()
            archivos = form.cleaned_data["archivos"]
            for archivo in archivos:
                Fotografia.objects.create(inmueble=inmueble, archivo=reducir_foto(archivo), etiqueta=etiqueta)
            if len(archivos) == 1:
                messages.success(request, "Se agregó 1 fotografía.")
            else:
                messages.success(request, f"Se agregaron {len(archivos)} fotografías.")
        else:
            for errores in form.errors.values():
                for error in errores:
                    messages.error(request, error)
        return redirect("inmueble_detail", pk=inmueble.pk)


class FotografiaEliminarView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        foto = get_object_or_404(Fotografia, pk=pk)
        inmueble_pk = foto.inmueble_id
        foto.archivo.delete(save=False)  # borra el archivo del disco
        foto.delete()
        messages.success(request, "La fotografía se eliminó.")
        return redirect("inmueble_detail", pk=inmueble_pk)


# ---------------------------- DOCUMENTOS ----------------------------

class DocumentoSubirView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        inmueble = get_object_or_404(Inmueble, pk=pk)
        form = DocumentoSubirForm(request.POST, request.FILES)
        if form.is_valid():
            tipo = form.cleaned_data["tipo_documento"]
            archivos = form.cleaned_data["archivos"]
            for archivo in archivos:
                Documento.objects.create(inmueble=inmueble, tipo_documento=tipo, archivo=archivo)
            if len(archivos) == 1:
                messages.success(request, "Se agregó 1 documento.")
            else:
                messages.success(request, f"Se agregaron {len(archivos)} documentos.")
        else:
            for errores in form.errors.values():
                for error in errores:
                    messages.error(request, error)
        return redirect("inmueble_detail", pk=inmueble.pk)


class DocumentoEliminarView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        doc = get_object_or_404(Documento, pk=pk)
        inmueble_pk = doc.inmueble_id
        doc.archivo.delete(save=False)  # borra el archivo del disco
        doc.delete()
        messages.success(request, "El documento se eliminó.")
        return redirect("inmueble_detail", pk=inmueble_pk)


# ------------------------------ PÓLIZAS ------------------------------

class _PolizaDestinoMixin:
    """Después de guardar o eliminar: al inmueble si la póliza tiene uno; si no, a la lista de pólizas."""

    @staticmethod
    def destino(inmueble_id):
        if inmueble_id:
            return reverse_lazy("inmueble_detail", args=[inmueble_id])
        return reverse_lazy("poliza_alertas") + "?todas=1"


class PolizaCreateView(LoginRequiredMixin, _PolizaDestinoMixin, CreateView):
    """Registra una póliza. Con pk, desde el detalle de un inmueble; sin pk, póliza independiente."""

    model = Poliza
    form_class = PolizaForm
    template_name = "inmuebles/poliza_form.html"

    def dispatch(self, request, *args, **kwargs):
        self.inmueble = get_object_or_404(Inmueble, pk=kwargs["pk"]) if "pk" in kwargs else None
        return super().dispatch(request, *args, **kwargs)

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["con_inmueble"] = self.inmueble is None
        return kwargs

    @transaction.atomic
    def form_valid(self, form):
        if self.inmueble:
            form.instance.inmueble = self.inmueble
        respuesta = super().form_valid(form)
        _guardar_adjuntos(self.request, self.object, ArchivoPoliza, "poliza", form.cleaned_data["archivos"])
        messages.success(self.request, "La póliza se registró correctamente.")
        return respuesta

    def get_success_url(self):
        return self.destino(self.object.inmueble_id)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["titulo"] = "Registrar póliza"
        ctx["inmueble"] = self.inmueble
        ctx["volver"] = self.destino(self.inmueble.pk if self.inmueble else None)
        return ctx


class PolizaUpdateView(LoginRequiredMixin, _PolizaDestinoMixin, UpdateView):
    model = Poliza
    form_class = PolizaForm
    template_name = "inmuebles/poliza_form.html"

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        # Una póliza de un inmueble conserva su inmueble; una independiente puede asociarse después.
        kwargs["con_inmueble"] = self.object.inmueble_id is None
        return kwargs

    @transaction.atomic
    def form_valid(self, form):
        respuesta = super().form_valid(form)
        _guardar_adjuntos(self.request, self.object, ArchivoPoliza, "poliza", form.cleaned_data["archivos"])
        messages.success(self.request, "Los cambios de la póliza se guardaron correctamente.")
        return respuesta

    def get_success_url(self):
        return self.destino(self.object.inmueble_id)

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["titulo"] = "Editar póliza"
        ctx["inmueble"] = self.object.inmueble
        ctx["volver"] = self.destino(self.object.inmueble_id)
        return ctx


class PolizaEliminarView(LoginRequiredMixin, _PolizaDestinoMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        poliza = get_object_or_404(Poliza, pk=pk)
        inmueble_pk = poliza.inmueble_id
        _borrar_adjuntos(poliza)  # borra sus documentos del disco
        poliza.delete()
        messages.success(request, "La póliza se eliminó.")
        return redirect(self.destino(inmueble_pk))


class PolizaAlertasView(LoginRequiredMixin, ListView):
    """Pólizas vencidas o por vencer (RF13). Con ?todas=1 muestra todas las pólizas."""

    template_name = "inmuebles/poliza_alertas.html"
    context_object_name = "polizas"
    paginate_by = 25

    def get_queryset(self):
        if self.request.GET.get("todas") == "1":
            qs = Poliza.objects.all()
        else:
            qs = polizas_en_alerta()
        return (qs.select_related("inmueble", "inmueble__propietario").prefetch_related("archivos")
                .order_by("fecha_vencimiento"))

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        hoy = timezone.localdate()
        for p in ctx["polizas"]:
            p.estado, _, p.estado_texto = formato.estado_poliza(p.fecha_vencimiento, hoy)
        ctx["todas"] = self.request.GET.get("todas") == "1"
        ctx["dias_aviso"] = formato.DIAS_AVISO_POLIZA
        return ctx


# ------------------------------ CONTRATOS ------------------------------

class ContratoListView(LoginRequiredMixin, ListView):
    """Contratos con su estado de vencimiento (aviso 90 días antes). Con ?alertas=1, solo los que requieren atención."""

    template_name = "inmuebles/contrato_list.html"
    context_object_name = "contratos"
    paginate_by = 25

    def get_queryset(self):
        qs = contratos_en_alerta() if self.request.GET.get("alertas") == "1" else Contrato.objects.all()
        q = self.request.GET.get("q", "").strip()
        if q:
            qs = qs.filter(Q(nombre__icontains=q) | Q(inmueble__direccion__icontains=q))
        return qs.select_related("inmueble").prefetch_related("archivos").order_by("fecha_vencimiento")

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        hoy = timezone.localdate()
        for c in ctx["contratos"]:
            c.estado, _, c.estado_texto = formato.estado_contrato(c.fecha_vencimiento, hoy)
        ctx["solo_alertas"] = self.request.GET.get("alertas") == "1"
        ctx["q"] = self.request.GET.get("q", "").strip()
        ctx["dias_aviso"] = formato.DIAS_AVISO_CONTRATO
        return ctx


class ContratoCreateView(LoginRequiredMixin, CreateView):
    model = Contrato
    form_class = ContratoForm
    template_name = "inmuebles/contrato_form.html"
    success_url = reverse_lazy("contrato_list")

    def get_initial(self):
        inicial = super().get_initial()
        if self.request.GET.get("inmueble", "").isdigit():
            inicial["inmueble"] = self.request.GET["inmueble"]
        return inicial

    @transaction.atomic
    def form_valid(self, form):
        respuesta = super().form_valid(form)
        _guardar_adjuntos(self.request, self.object, ArchivoContrato, "contrato", form.cleaned_data["archivos"])
        messages.success(self.request, "El contrato se registró correctamente.")
        return respuesta

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["titulo"] = "Registrar contrato"
        return ctx


class ContratoUpdateView(LoginRequiredMixin, UpdateView):
    model = Contrato
    form_class = ContratoForm
    template_name = "inmuebles/contrato_form.html"
    success_url = reverse_lazy("contrato_list")

    @transaction.atomic
    def form_valid(self, form):
        respuesta = super().form_valid(form)
        _guardar_adjuntos(self.request, self.object, ArchivoContrato, "contrato", form.cleaned_data["archivos"])
        messages.success(self.request, "Los cambios del contrato se guardaron correctamente.")
        return respuesta

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx["titulo"] = "Editar contrato"
        return ctx


class ContratoEliminarView(LoginRequiredMixin, View):
    http_method_names = ["post"]

    def post(self, request, pk):
        contrato = get_object_or_404(Contrato, pk=pk)
        _borrar_adjuntos(contrato)  # borra sus documentos del disco
        contrato.delete()
        messages.success(request, "El contrato se eliminó.")
        return redirect("contrato_list")


# ---------------------------- FICHA EN PDF ----------------------------

class InmuebleFichaPDFView(LoginRequiredMixin, View):
    """Genera la ficha del inmueble en PDF (RF15). Con ?descargar=1 se descarga el archivo."""

    def get(self, request, pk):
        inmueble = get_object_or_404(Inmueble, pk=pk)
        try:
            pdf = ficha.generar_pdf(inmueble, request.user)
        except RuntimeError:
            messages.error(request, "No se pudo generar la ficha en PDF. Intenta de nuevo.")
            return redirect("inmueble_detail", pk=inmueble.pk)
        nombre = ficha.nombre_archivo(inmueble)
        respuesta = HttpResponse(pdf, content_type="application/pdf")
        modo = "attachment" if request.GET.get("descargar") == "1" else "inline"
        respuesta["Content-Disposition"] = f'{modo}; filename="{nombre}"'
        return respuesta


# ------------------------ ARCHIVOS PROTEGIDOS ------------------------

class ArchivoProtegidoView(LoginRequiredMixin, View):
    """Entrega fotografías, documentos y pólizas solo a usuarios con sesión iniciada (RNF04)."""

    def get(self, request, ruta):
        base = Path(settings.MEDIA_ROOT).resolve()
        archivo = (base / ruta).resolve()
        # Impide salir de la carpeta media/ con rutas como ../../settings.py
        if base not in archivo.parents or not archivo.is_file():
            raise Http404("Archivo no encontrado")
        tipo, _ = mimetypes.guess_type(archivo.name)
        return FileResponse(open(archivo, "rb"), content_type=tipo or "application/octet-stream")
