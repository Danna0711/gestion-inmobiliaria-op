"""Ficha del inmueble en PDF para compartir con los clientes (RF15).

La ficha muestra solo información comercial. Los datos internos de la empresa
(propietario, matrículas, margen de negociación, impuesto predial, ID de
captación y estado) NO se incluyen.
"""
import base64
import io
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.template.loader import render_to_string
from django.utils.text import slugify
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFilter, ImageOps
from pypdf import PdfReader, PdfWriter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from xhtml2pdf import pisa

from . import formato, portada

# Datos de contacto de la inmobiliaria que aparecen al pie de la ficha.
# Completa el teléfono y el correo; si se dejan vacíos, no se muestran.
EMPRESA = {
    "nombre": "OP Agente Inmobiliario",
    "telefono": "311 553 7531",
    "correo": "op.agenteinmobiliario@gmail.com",
    # Asesores que aparecen en el pie de la portada (nombre, celular)
    "asesores": [("Paola Gómez", "311 553 7531"), ("Orlando Rodríguez", "301 692 3535")],
    "whatsapp": "573115537531",  # número con indicativo de Colombia, para el enlace de WhatsApp
    "facebook_nombre": "Opagenteinmobiliario",
    # Perfiles de la inmobiliaria: en la portada salen como códigos QR con enlace
    "redes": [
        ("Facebook", "https://www.facebook.com/people/Opagenteinmobiliario/100067528661881/"),
        ("Finca Raíz", "https://www.fincaraiz.com.co/inmobiliarias/perfil/174573484-op-agente-inmobiliario"),
        ("Metrocuadrado", "https://www.metrocuadrado.com/inmobiliaria/op-agente-inmobiliario-sas/7524"),
    ],
}

MAX_FOTOS = 9  # 3 en la portada + hasta 6 en la galería de las páginas siguientes
FOTOS_PORTADA = 3

# Marca de agua: el logo de la inmobiliaria, muy tenue, en el centro de cada página
# (también queda sobre las fotos). Si el archivo no existe, la ficha sale sin marca de agua.
MARCA_DE_AGUA = Path(__file__).resolve().parent / "static" / "inmuebles" / "marca_agua.png"
OPACIDAD_MARCA = 0.22  # 0 = invisible, 1 = colores completos. Sube o baja este número para ajustarla.
ANCHO_MARCA = 0.55     # proporción del ancho de la página que ocupa el logo

# Logo de la inmobiliaria para el encabezado. Si el archivo no existe, la ficha sale sin logo.
LOGO = Path(__file__).resolve().parent / "static" / "inmuebles" / "logo_op.png"
ALTO_LOGO = 84  # alto del logo en el encabezado de la ficha técnica (puntos)
DIFUMINADO_LOGO = 0.16  # ancho del degradado alrededor del logo (proporción de su tamaño)

# Secciones de la ficha: solo se muestran los campos con valor
SECCIONES_FICHA = [
    ("Ubicación", ["direccion", "barrio", "ciudad", "departamento", "nombre_conjunto"]),
    (
        "Características",
        [
            "estrato", "piso", "anos_construccion", "remodelado", "area_construida",
            "area_privada", "habitaciones", "oficinas", "banos", "garajes", "depositos", "ascensores",
        ],
    ),
    ("Servicios", ["servicio_agua", "servicio_luz", "servicio_gas"]),
    (
        "Zonas comunes",
        [
            "aptos_por_piso", "total_unidades", "no_pisos", "vigilancia",
            "parqueadero_visitantes", "areas_comunes", "club_house",
        ],
    ),
    (
        "Datos técnicos",
        [
            "kva", "altura", "uso_suelo", "area_libre", "area_administrativa",
            "capacidad_piso", "muelles", "entradas_nivel",
        ],
    ),
]

# Campos que nunca deben aparecer en la ficha (se verifica en las pruebas)
CAMPOS_INTERNOS = {
    "propietario", "id_captacion", "nombre_agente", "estado", "matricula_1", "matricula_2",
    "margen_negociacion", "impuesto_predial",
}

SERVICIOS = {"servicio_agua", "servicio_luz", "servicio_gas"}


def _valor_legible(inmueble, campo):
    """Devuelve el valor listo para mostrar, o None si no debe mostrarse."""
    f = inmueble._meta.get_field(campo)
    valor = getattr(inmueble, campo)
    if valor in (None, ""):
        return None
    if isinstance(valor, bool):
        # Los servicios se muestran siempre (Sí/No); los demás sí/no solo cuando son "Sí"
        if campo in SERVICIOS:
            return "Sí" if valor else "No"
        return "Sí" if valor else None
    if f.choices:
        return getattr(inmueble, f"get_{campo}_display")()
    if campo in formato.CAMPOS_DINERO:
        return formato.pesos(valor)
    if isinstance(valor, Decimal):
        return formato.numero(valor)
    if isinstance(valor, date):
        return formato.fecha(valor)
    return str(valor)


def contexto_ficha(inmueble, usuario=None):
    secciones = []
    no_aplican = inmueble.campos_que_no_aplican()
    for titulo, campos in SECCIONES_FICHA:
        filas = []
        for campo in campos:
            if campo in no_aplican:
                continue
            valor = _valor_legible(inmueble, campo)
            if valor is not None:
                etiqueta = formato.ETIQUETAS.get(campo, campo)
                # la fuente del PDF no tiene el símbolo ², por eso se escribe m2
                filas.append((etiqueta.replace("m²", "m2"), valor))
        if filas:
            secciones.append({"titulo": titulo, "filas": filas})

    lugar = ", ".join(p for p in [inmueble.barrio, inmueble.ciudad] if p)

    # Ofertas comerciales (la fuente del PDF no tiene ², por eso m2)
    registros = list(inmueble.ofertas.all())
    ofertas = []
    for n, oferta in enumerate(registros, 1):
        resumen = formato.resumen_oferta(oferta, n)
        for clave in ("area", "titulo", "descripcion", "ventajas"):
            resumen[clave] = resumen[clave].replace("m²", "m2")
        ofertas.append(resumen)

    # Precio del encabezado
    if len(registros) == 1:
        etiqueta_precio = ofertas[0]["etiqueta_valor"]
        valor = ofertas[0]["valor"]
        administracion = ofertas[0]["administracion"]
    elif len(registros) > 1:
        # con varias ofertas solo se muestra el precio más bajo, sin «Desde» ni el número
        # de opciones (pedido de la empresa); el detalle de cada oferta va más abajo
        etiqueta_precio = ""
        valor = formato.pesos(min(o.valor for o in registros))
        administracion = ""
    else:  # inmueble sin ofertas registradas: se usa el valor guardado en el inmueble
        etiqueta_precio = ""
        valor = formato.pesos(inmueble.valor_transaccion)
        administracion = formato.pesos(inmueble.valor_administracion)

    return {
        "inmueble": inmueble,
        "titulo": f"{inmueble.get_tipo_inmueble_display()} en {lugar}",
        "etiqueta_precio": etiqueta_precio,
        "valor": valor,
        "administracion": administracion,
        "ofertas": ofertas,
        "secciones": secciones,
        "informacion_adicional": inmueble.informacion_adicional or "",
        "fotos": list(inmueble.fotografias.all()[:MAX_FOTOS]),
        "empresa": EMPRESA,
        "fecha": formato.fecha(timezone.localdate()),
    }


def nombre_archivo(inmueble):
    """ficha_apartamento_cedritos_12.pdf"""
    partes = [inmueble.get_tipo_inmueble_display(), inmueble.barrio or inmueble.ciudad, str(inmueble.pk)]
    return "ficha_" + slugify("_".join(partes)).replace("-", "_") + ".pdf"


def mensaje_compartir(inmueble):
    """Texto que acompaña la ficha al compartirla (algunas aplicaciones lo omiten)."""
    lugar = ", ".join(p for p in [inmueble.barrio, inmueble.ciudad] if p)
    del_tipo = {
        "casa": "de la casa", "bodega": "de la bodega", "apartamento": "del apartamento",
        "local": "del local", "lote_vacio": "del lote", "lote_construccion": "del lote",
    }.get(inmueble.tipo_inmueble, "del inmueble")
    lineas = [
        f"Te comparto la ficha {del_tipo} en {lugar}.",
        EMPRESA["nombre"],
    ]
    if EMPRESA["telefono"]:
        lineas.append(f"Cel.: {EMPRESA['telefono']}")
    return "\n".join(lineas)


def _foto_incrustada(origen, ancho, alto):
    """Recorta y reduce la foto (sin deformarla) y la devuelve como imagen incrustada (data URI).

    Así el PDF no queda pesado y no se usan archivos temporales.
    """
    with Image.open(origen) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        img = ImageOps.fit(img, (ancho, alto), Image.LANCZOS)
        memoria = io.BytesIO()
        img.save(memoria, "JPEG", quality=80, optimize=True)
    return "data:image/jpeg;base64," + base64.b64encode(memoria.getvalue()).decode("ascii")


def logo_fundido(ruta=None):
    """Logo con los bordes difuminados para que se funda con la barra verde de la ficha.

    Se le agrega un margen del mismo color de su fondo y ese margen se vuelve
    transparente poco a poco (degradado), así no se ven los cortes de la imagen.
    Devuelve una imagen RGBA, o None si el archivo no está disponible.
    """
    try:
        with Image.open(ruta or LOGO) as img:
            img = img.convert("RGB")
    except (OSError, ValueError):
        return None
    img.thumbnail((360, 360), Image.LANCZOS)
    w, h = img.size
    # color de fondo del logo: el promedio de sus bordes
    borde = [img.getpixel((x, y)) for x in range(w) for y in (0, h - 1)] + \
            [img.getpixel((x, y)) for y in range(h) for x in (0, w - 1)]
    fondo = tuple(sum(c[i] for c in borde) // len(borde) for i in range(3))
    margen = round(min(w, h) * DIFUMINADO_LOGO)
    lienzo = Image.new("RGB", (w + 2 * margen, h + 2 * margen), fondo)
    lienzo.paste(img, (margen, margen))
    mascara = Image.new("L", lienzo.size, 0)
    ImageDraw.Draw(mascara).rounded_rectangle(
        (margen * 0.9, margen * 0.9, lienzo.width - margen * 0.9, lienzo.height - margen * 0.9),
        radius=margen, fill=255,
    )
    mascara = mascara.filter(ImageFilter.GaussianBlur(margen * 0.45))
    lienzo.putalpha(mascara)
    return lienzo


def _logo_incrustado():
    """Devuelve el logo (con bordes difuminados) como imagen incrustada, o None si no está disponible."""
    img = logo_fundido()
    if img is None:
        return None
    memoria = io.BytesIO()
    img.save(memoria, "PNG", optimize=True)
    ancho = round(ALTO_LOGO * img.width / img.height)  # se respeta la proporción del logo
    return {"src": "data:image/png;base64," + base64.b64encode(memoria.getvalue()).decode("ascii"),
            "ancho": ancho, "alto": ALTO_LOGO}


def _foto_valida(ruta):
    try:
        with Image.open(ruta) as img:
            img.verify()
        return True
    except (OSError, ValueError):
        return False


def generar_pdf(inmueble, usuario=None):
    """Devuelve los bytes del PDF de la ficha. Lanza RuntimeError si no se pudo generar.

    Página 1: portada comercial tipo volante (portada.py).
    Páginas siguientes: ficha técnica con todos los datos y el resto de las fotos.
    """
    ctx = contexto_ficha(inmueble, usuario)
    # si un archivo falta o está dañado, se omite esa foto
    validas = [f for f in ctx["fotos"] if _foto_valida(f.archivo.path)]
    logo = logo_fundido()
    try:
        pdf_portada = portada.dibujar_portada(
            inmueble, ctx, [f.archivo.path for f in validas[:FOTOS_PORTADA]], EMPRESA, logo
        )
    except Exception as error:  # noqa: BLE001 - cualquier fallo se informa igual que xhtml2pdf
        raise RuntimeError("No se pudo generar la portada de la ficha.") from error

    galeria = []
    for foto in validas[FOTOS_PORTADA:]:
        try:
            galeria.append({"src": _foto_incrustada(foto.archivo.path, 400, 300), "etiqueta": foto.etiqueta or ""})
        except (OSError, ValueError):
            continue
    ctx["filas_miniaturas"] = [galeria[i:i + 3] for i in range(0, len(galeria), 3)]
    ctx["fotos_incluidas"] = min(len(validas), FOTOS_PORTADA) + len(galeria)
    ctx["logo"] = _logo_incrustado()

    html = render_to_string("inmuebles/ficha_pdf.html", ctx)
    salida = io.BytesIO()
    resultado = pisa.CreatePDF(html, dest=salida, encoding="utf-8")
    if resultado.err:
        raise RuntimeError("No se pudo generar la ficha en PDF.")

    escritor = PdfWriter()
    escritor.append(PdfReader(io.BytesIO(pdf_portada)))
    # Las páginas de la ficha técnica llevan el mismo fondo crema de la portada
    for pagina in PdfReader(io.BytesIO(salida.getvalue())).pages:
        tamano = (float(pagina.mediabox.width), float(pagina.mediabox.height))
        fondo = escritor.add_blank_page(*tamano)
        fondo.merge_page(_pagina_de_color(*tamano))
        fondo.merge_page(pagina)
    escritor.add_metadata({"/Title": ctx["titulo"], "/Author": EMPRESA["nombre"]})
    unido = io.BytesIO()
    escritor.write(unido)
    return _aplicar_marca_de_agua(unido.getvalue())


def _pagina_de_color(ancho, alto, color=portada.CREMA):
    """Página de un solo color (el fondo crema de la ficha)."""
    memoria = io.BytesIO()
    lienzo = canvas.Canvas(memoria, pagesize=(ancho, alto))
    lienzo.setFillColor(color)
    lienzo.rect(0, 0, ancho, alto, stroke=0, fill=1)
    lienzo.save()
    return PdfReader(io.BytesIO(memoria.getvalue())).pages[0]


def _pagina_marca_de_agua(ancho, alto):
    """Crea una página transparente con el logo tenue en el centro."""
    with Image.open(MARCA_DE_AGUA) as img:
        logo = img.convert("RGBA")
    transparencia = logo.getchannel("A").point(lambda v: int(v * OPACIDAD_MARCA))
    logo.putalpha(transparencia)
    w = ancho * ANCHO_MARCA
    h = w * logo.height / logo.width
    memoria = io.BytesIO()
    lienzo = canvas.Canvas(memoria, pagesize=(ancho, alto))
    lienzo.drawImage(ImageReader(logo), (ancho - w) / 2, (alto - h) / 2, w, h, mask="auto")
    lienzo.save()
    return PdfReader(io.BytesIO(memoria.getvalue())).pages[0]


def _aplicar_marca_de_agua(pdf):
    """Superpone la marca de agua en todas las páginas del PDF."""
    if OPACIDAD_MARCA <= 0 or not MARCA_DE_AGUA.exists():
        return pdf
    # Las páginas se copian primero al escritor y se modifican ahí (exigido desde pypdf 7).
    escritor = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
    marcas = {}  # una sola marca por tamaño de página, compartida por todas las páginas
    for pagina in escritor.pages:
        tamano = (float(pagina.mediabox.width), float(pagina.mediabox.height))
        if tamano not in marcas:
            marcas[tamano] = _pagina_marca_de_agua(*tamano)
        pagina.merge_page(marcas[tamano])
        pagina.compress_content_streams()  # mantiene el PDF liviano
    escritor.compress_identical_objects()
    salida = io.BytesIO()
    escritor.write(salida)
    return salida.getvalue()
