"""Portada comercial de la ficha PDF (primera página, estilo volante publicitario).

Se dibuja directamente con ReportLab para tener control total del diseño:
encabezado verde con curva dorada, título grande, precio, fotos con borde dorado,
características con íconos, franja de datos destacados, códigos QR a las redes
de la inmobiliaria y pie con los datos de contacto.

Igual que el resto de la ficha, solo muestra información comercial: nunca el
propietario, las matrículas, el margen de negociación ni el impuesto predial.
"""
import io
from pathlib import Path

from PIL import Image, ImageOps
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import HexColor, white
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from . import formato

FUENTES = Path(__file__).resolve().parent / "fuentes"

# Colores de marca (los mismos del sistema)
VERDE_NOCHE = HexColor("#22351A")
VERDE = HexColor("#33581F")
VERDE_MEDIO = HexColor("#3E6A26")
DORADO = HexColor("#DDB540")
DORADO_CLARO = HexColor("#F2D36A")
CREMA = HexColor("#FBF8EE")
GRIS = HexColor("#5A5A5A")
LINEA = HexColor("#E6DDBE")

# Íconos (Font Awesome Free 6, licencia en fuentes/LICENCIAS.txt)
ICONOS = {
    "area": "\uf546", "habitaciones": "\uf236", "oficinas": "\uf0b1", "banos": "\uf2cd",
    "garajes": "\uf1b9", "estrato": "\uf5fd", "piso": "\ue289", "depositos": "\uf466",
    "anos": "\uf133", "remodelado": "\uf6e3", "area_libre": "\uf065", "ascensores": "\ue16d",
    "vigilancia": "\uf3ed", "parqueadero_visitantes": "\uf540", "areas_comunes": "\uf1bb",
    "club_house": "\uf5c4", "kva": "\uf0e7", "altura": "\uf07d", "muelles": "\uf0d1",
    "capacidad_piso": "\uf5cd", "entradas_nivel": "\uf52b", "servicios": "\uf773",
    "uso_suelo": "\uf279", "asesoria": "\uf2b5", "proceso": "\uf573", "ubicacion": "\uf3c5", "visitas": "\uf274",
    "telefono": "\uf095", "correo": "\uf0e0", "conjunto": "\uf1ad",
}
FACEBOOK = "\uf09a"
WHATSAPP = "\uf232"

FRASES = {
    "casa": "¡El hogar perfecto para ti y tu familia!",
    "apartamento": "¡El hogar perfecto para ti y tu familia!",
    "bodega": "¡El espacio ideal para tu operación!",
    "local": "¡La ubicación ideal para tu negocio!",
    "lote_vacio": "¡El terreno ideal para tu proyecto!",
    "lote_construccion": "¡El terreno ideal para tu proyecto!",
}
FRASE_GENERAL = "¡Una gran oportunidad para ti!"

_fuentes_listas = False


def _registrar_fuentes():
    """Registra las fuentes una sola vez. Si faltan, la portada usa Helvetica."""
    global _fuentes_listas
    if _fuentes_listas:
        return
    for nombre, archivo in [("Anton", "Anton-Regular.ttf"), ("FASolid", "fa-solid-900.ttf"),
                            ("FABrands", "fa-brands-400.ttf")]:
        try:
            pdfmetrics.getFont(nombre)
        except KeyError:
            pdfmetrics.registerFont(TTFont(nombre, str(FUENTES / archivo)))
    _fuentes_listas = True


def _plural(n, singular, plural):
    return f"{n} {singular if n == 1 else plural}"


def _num(valor):
    return formato.numero(valor)


def titulo_comercial(inmueble):
    """«BODEGA EN ARRIENDO», «CASA EN VENTA», «APARTAMENTO EN VENTA Y ARRIENDO»…"""
    tipo = inmueble.get_tipo_inmueble_display().upper()
    modalidades = {o.modalidad for o in inmueble.ofertas.all()}
    if not modalidades and inmueble.estado in ("venta", "arriendo"):
        modalidades = {inmueble.estado}
    if modalidades == {"venta"}:
        return f"{tipo} EN VENTA"
    if modalidades == {"arriendo"}:
        return f"{tipo} EN ARRIENDO"
    if modalidades >= {"venta", "arriendo"}:
        return f"{tipo} EN VENTA Y ARRIENDO"
    return tipo


def caracteristicas(inmueble, ofertas):
    """Lista de la columna izquierda: (ícono, texto). Máximo 7, solo datos con valor."""
    no_aplican = inmueble.campos_que_no_aplican()
    items = []
    area = inmueble.area_construida or inmueble.area_privada
    if area:
        items.append(("area", f"ÁREA: {_num(area)} m²"))
    elif ofertas and ofertas[0].area:
        items.append(("area", f"ÁREA: {_num(ofertas[0].area)} m²"))
    if "habitaciones" not in no_aplican and inmueble.habitaciones:
        items.append(("habitaciones", _plural(inmueble.habitaciones, "HABITACIÓN", "HABITACIONES")))
    if "oficinas" not in no_aplican and inmueble.oficinas:
        items.append(("oficinas", _plural(inmueble.oficinas, "OFICINA", "OFICINAS")))
    if inmueble.banos:
        items.append(("banos", _plural(inmueble.banos, "BAÑO", "BAÑOS")))
    if inmueble.garajes:
        items.append(("garajes", _plural(inmueble.garajes, "PARQUEADERO", "PARQUEADEROS")))
    if inmueble.area_libre:
        items.append(("area_libre", f"ÁREA LIBRE: {_num(inmueble.area_libre)} m²"))
    if inmueble.estrato:
        items.append(("estrato", f"ESTRATO {inmueble.estrato}"))
    if inmueble.piso:
        items.append(("piso", f"PISO {inmueble.piso}"))
    if inmueble.depositos:
        items.append(("depositos", _plural(inmueble.depositos, "DEPÓSITO", "DEPÓSITOS")))
    if inmueble.remodelado:
        items.append(("remodelado", "REMODELADO"))
    elif inmueble.anos_construccion:
        items.append(("anos", _plural(inmueble.anos_construccion, "AÑO DE CONSTRUIDO", "AÑOS DE CONSTRUIDO")))
    return items[:7]


def destacados(inmueble):
    """Franja verde: (ícono, línea 1, línea 2). Entre 3 y 5 elementos."""
    no_aplican = inmueble.campos_que_no_aplican()
    items = []
    if inmueble.vigilancia and "vigilancia" not in no_aplican:
        items.append(("vigilancia", "VIGILANCIA", inmueble.vigilancia.upper()[:18]))
    if inmueble.ascensores and "ascensores" not in no_aplican:
        items.append(("ascensores", "ASCENSOR", ""))
    if inmueble.areas_comunes and "areas_comunes" not in no_aplican:
        items.append(("areas_comunes", "ZONAS", "COMUNES"))
    if inmueble.club_house and "club_house" not in no_aplican:
        items.append(("club_house", "CLUB", "HOUSE"))
    if inmueble.parqueadero_visitantes and "parqueadero_visitantes" not in no_aplican:
        items.append(("parqueadero_visitantes", "PARQUEADERO", "VISITANTES"))
    if inmueble.kva:
        items.append(("kva", "CAPACIDAD", f"{_num(inmueble.kva)} KVA"))
    if inmueble.altura:
        items.append(("altura", "ALTURA", f"{_num(inmueble.altura)} m"))
    if inmueble.muelles:
        items.append(("muelles", _plural(inmueble.muelles, "MUELLE", "MUELLES"), "DE CARGUE"))
    if inmueble.capacidad_piso:
        items.append(("capacidad_piso", "PISO", f"{_num(inmueble.capacidad_piso)} TON/m²"))
    if inmueble.entradas_nivel:
        items.append(("entradas_nivel", _plural(inmueble.entradas_nivel, "ENTRADA", "ENTRADAS"), "A NIVEL"))
    servicios = [n for n, v in (("AGUA", inmueble.servicio_agua), ("LUZ", inmueble.servicio_luz),
                                ("GAS", inmueble.servicio_gas)) if v]
    if servicios:
        items.append(("servicios", "SERVICIOS", " · ".join(servicios)))
    if inmueble.uso_suelo:
        items.append(("uso_suelo", "USO DE SUELO", inmueble.uso_suelo.upper()[:18]))
    # Si el inmueble tiene pocos datos, se completa con los servicios de la inmobiliaria
    for relleno in [("asesoria", "ASESORÍA", "PERSONALIZADA"), ("proceso", "ACOMPAÑAMIENTO", "EN TODO EL PROCESO"),
                    ("visitas", "VISITAS", "CON CITA PREVIA")]:
        if len(items) >= 3:
            break
        items.append(relleno)
    return items[:5]


# ---------------------------------------------------------------- dibujo ---

def _ajustar(c, texto, fuente, tamano, ancho_max, minimo=8):
    """Reduce el tamaño de letra hasta que el texto quepa en el ancho dado."""
    while tamano > minimo and pdfmetrics.stringWidth(texto, fuente, tamano) > ancho_max:
        tamano -= 0.5
    return tamano


def _foto(origen, ancho, alto):
    """Foto recortada sin deformar y comprimida en JPEG (el PDF no queda pesado)."""
    with Image.open(origen) as img:
        img = ImageOps.exif_transpose(img).convert("RGB")
        img = ImageOps.fit(img, (int(ancho * 2.2), int(alto * 2.2)), Image.LANCZOS)
        memoria = io.BytesIO()
        img.save(memoria, "JPEG", quality=80, optimize=True)
    memoria.seek(0)
    return ImageReader(memoria)


def _dibujar_foto(c, imagen, x, y, w, h):
    c.saveState()
    trazo = c.beginPath()
    trazo.roundRect(x, y, w, h, 8)
    c.clipPath(trazo, stroke=0, fill=0)
    c.drawImage(imagen, x, y, w, h)
    c.restoreState()
    c.setStrokeColor(DORADO)
    c.setLineWidth(3)
    c.roundRect(x, y, w, h, 8, stroke=1, fill=0)


def _icono_circulo(c, icono, cx, cy, r, fondo=DORADO, color=VERDE_NOCHE, fuente="FASolid"):
    c.setFillColor(fondo)
    c.circle(cx, cy, r, stroke=0, fill=1)
    c.setFillColor(color)
    tam = r * 1.05
    c.setFont(fuente, tam)
    c.drawCentredString(cx, cy - tam * 0.36, icono)


def _qr(c, url, x, y, lado):
    widget = QrCodeWidget(url, barLevel="M")
    widget.barFillColor = VERDE_NOCHE
    x0, y0, x1, y1 = widget.getBounds()
    dibujo = Drawing(lado, lado, transform=[lado / (x1 - x0), 0, 0, lado / (y1 - y0), 0, 0])
    dibujo.add(widget)
    c.setFillColor(white)
    c.setStrokeColor(DORADO)
    c.setLineWidth(1.5)
    c.roundRect(x - 3, y - 3, lado + 6, lado + 6, 4, stroke=1, fill=1)
    renderPDF.draw(dibujo, c, x, y)
    c.linkURL(url, (x, y, x + lado, y + lado), relative=0)


def dibujar_portada(inmueble, ctx, fotos, empresa, logo=None):
    """Devuelve los bytes de un PDF de una página con la portada comercial.

    fotos: lista de rutas de archivo (se usan hasta 3).
    logo: imagen del logo (PIL, opcional), ya con los bordes difuminados.
    """
    _registrar_fuentes()
    ancho, alto = letter
    memoria = io.BytesIO()
    c = canvas.Canvas(memoria, pagesize=letter)
    c.setTitle(ctx["titulo"])
    c.setAuthor(empresa["nombre"])
    margen = 24

    # Fondo crema
    c.setFillColor(CREMA)
    c.rect(0, 0, ancho, alto, stroke=0, fill=1)

    # Encabezado verde con borde inferior curvo y línea dorada
    curva_base, curva_fondo = 668, 628
    c.setFillColor(VERDE)
    p = c.beginPath()
    p.moveTo(0, alto)
    p.lineTo(ancho, alto)
    p.lineTo(ancho, curva_base)
    p.curveTo(ancho * 0.70, curva_fondo, ancho * 0.30, curva_fondo, 0, curva_base)
    p.close()
    c.drawPath(p, stroke=0, fill=1)
    c.setStrokeColor(DORADO)
    c.setLineWidth(3)
    p = c.beginPath()
    p.moveTo(0, curva_base - 7)
    p.curveTo(ancho * 0.30, curva_fondo - 7, ancho * 0.70, curva_fondo - 7, ancho, curva_base - 7)
    c.drawPath(p, stroke=1, fill=0)

    titulo = titulo_comercial(inmueble)
    tam = _ajustar(c, titulo, "Anton", 46, ancho - 2 * margen - 20, 24)
    c.setFillColor(DORADO)
    c.setFont("Anton", tam)
    c.drawCentredString(ancho / 2, 728, titulo)
    frase = FRASES.get(inmueble.tipo_inmueble, FRASE_GENERAL)
    c.setFillColor(white)
    c.setFont("Helvetica-BoldOblique", 15)
    c.drawCentredString(ancho / 2, 705, frase)
    lugar = " · ".join(p for p in [inmueble.barrio, ", ".join(x for x in [inmueble.ciudad, inmueble.departamento] if x)] if p)
    if lugar:
        c.setFillColor(DORADO_CLARO)
        c.setFont("FASolid", 10)
        tam_lugar = _ajustar(c, lugar, "Helvetica", 11, ancho - 120)
        w = pdfmetrics.stringWidth(lugar, "Helvetica", tam_lugar) + 16
        x0 = (ancho - w) / 2
        c.drawString(x0, 685, ICONOS["ubicacion"])
        c.setFont("Helvetica", tam_lugar)
        c.drawString(x0 + 16, 685, lugar)

    # Precio en una etiqueta dorada. Con varias ofertas solo va el precio (sin «Desde»
    # ni el número de opciones): el detalle de cada oferta está en la ficha técnica.
    etiqueta = (ctx["etiqueta_precio"] or "").upper()
    precio = ctx["valor"]
    extra = f"+ ADMINISTRACIÓN {ctx['administracion']}" if ctx["administracion"] else ""
    w_et = pdfmetrics.stringWidth(etiqueta, "Helvetica-Bold", 10) + 8 if etiqueta else 0
    w_pr = pdfmetrics.stringWidth(precio, "Anton", 22)
    w_pill = w_et + w_pr + 36
    x_pill = (ancho - w_pill) / 2
    y_pill = 596
    c.setFillColor(DORADO)
    c.roundRect(x_pill, y_pill, w_pill, 32, 16, stroke=0, fill=1)
    c.setFillColor(VERDE_NOCHE)
    if etiqueta:
        c.setFont("Helvetica-Bold", 10)
        c.drawString(x_pill + 18, y_pill + 11, etiqueta)
    c.setFont("Anton", 22)
    c.drawString(x_pill + 18 + w_et, y_pill + 7.5, precio)
    if extra:
        c.setFillColor(GRIS)
        c.setFont("Helvetica", 8.5)
        c.drawCentredString(ancho / 2, y_pill - 11, extra)

    # Fotos (derecha): una grande arriba y dos abajo
    zona_x, zona_w = 218, ancho - 218 - margen
    zona_abajo, zona_arriba = 300, 572
    imagenes = []
    for ruta in fotos[:3]:
        imagenes.append(ruta)
    if not imagenes:
        c.setFillColor(HexColor("#2F3F1A"))  # el mismo verde del fondo del logo
        c.setStrokeColor(DORADO)
        c.setLineWidth(3)
        c.roundRect(zona_x, zona_abajo, zona_w, zona_arriba - zona_abajo, 8, stroke=1, fill=1)
        if logo:
            try:
                c.drawImage(ImageReader(logo), zona_x + zona_w / 2 - 120, (zona_abajo + zona_arriba) / 2 - 85,
                            240, 170, preserveAspectRatio=True, mask="auto")
            except OSError:
                pass
    elif len(imagenes) == 1:
        h = zona_arriba - zona_abajo
        _dibujar_foto(c, _foto(imagenes[0], zona_w, h), zona_x, zona_abajo, zona_w, h)
    else:
        sep = 10
        h_peq = 104
        h_grande = zona_arriba - zona_abajo - h_peq - sep
        _dibujar_foto(c, _foto(imagenes[0], zona_w, h_grande), zona_x, zona_abajo + h_peq + sep, zona_w, h_grande)
        peques = imagenes[1:3]
        w_peq = (zona_w - sep * (len(peques) - 1)) / len(peques)
        for i, ruta in enumerate(peques):
            _dibujar_foto(c, _foto(ruta, w_peq, h_peq), zona_x + i * (w_peq + sep), zona_abajo, w_peq, h_peq)

    # Características (izquierda)
    items = caracteristicas(inmueble, list(inmueble.ofertas.all()))
    if items:
        # las filas se centran en la altura de las fotos
        alto_fila = min(50, (zona_arriba - zona_abajo) / len(items))
        y = (zona_arriba + zona_abajo) / 2 + alto_fila * (len(items) - 1) / 2
        for i, (clave, texto) in enumerate(items):
            _icono_circulo(c, ICONOS[clave], margen + 16, y, 15)
            tam_txt = _ajustar(c, texto, "Anton", 14, 148, 9)
            c.setFillColor(VERDE_NOCHE)
            c.setFont("Anton", tam_txt)
            c.drawString(margen + 40, y - tam_txt * 0.36, texto)
            if i < len(items) - 1:
                c.setStrokeColor(LINEA)
                c.setLineWidth(0.8)
                c.line(margen + 37, y - alto_fila / 2, zona_x - 12, y - alto_fila / 2)
            y -= alto_fila

    # Frase de marca
    c.setFillColor(VERDE)
    c.setFont("Anton", 26)
    c.drawCentredString(ancho / 2, 266, "SU MEJOR OPCIÓN EN FINCA RAÍZ")

    # Franja de datos destacados
    franja = destacados(inmueble)
    fy, fh = 180, 74
    c.setFillColor(VERDE)
    c.setStrokeColor(DORADO)
    c.setLineWidth(1.5)
    c.roundRect(margen, fy, ancho - 2 * margen, fh, 10, stroke=1, fill=1)
    celda = (ancho - 2 * margen) / len(franja)
    for i, (clave, l1, l2) in enumerate(franja):
        cx = margen + celda * i + celda / 2
        c.setFillColor(DORADO)
        c.setFont("FASolid", 20)
        c.drawCentredString(cx, fy + fh - 28, ICONOS[clave])
        c.setFillColor(white)
        c.setFont("Anton", _ajustar(c, l1, "Anton", 12, celda - 12, 8))
        c.drawCentredString(cx, fy + 21, l1)
        if l2:
            c.setFont("Anton", _ajustar(c, l2, "Anton", 12, celda - 12, 8))
            c.drawCentredString(cx, fy + 8, l2)
        if i:
            c.setStrokeColor(DORADO)
            c.setLineWidth(0.6)
            c.line(margen + celda * i, fy + 12, margen + celda * i, fy + fh - 12)

    # Redes: texto a la izquierda y códigos QR a la derecha
    redes = empresa.get("redes", [])
    lado = 50
    if redes:
        c.setFillColor(VERDE)
        c.setFont("Anton", 17)
        c.drawString(margen, 147, "CONOCE MÁS INMUEBLES")
        c.setFillColor(GRIS)
        c.setFont("Helvetica", 9.5)
        c.drawString(margen, 131, "Escanea los códigos con la cámara de tu celular")
        c.drawString(margen, 119, "o haz clic sobre ellos para visitar nuestros perfiles.")
        if empresa.get("facebook_nombre"):
            c.setFillColor(VERDE_MEDIO)
            c.setFont("FABrands", 11)
            c.drawString(margen, 101, FACEBOOK)
            c.setFont("Helvetica-Bold", 9.5)
            c.drawString(margen + 14, 101, empresa["facebook_nombre"])
        paso = 84
        x = ancho - margen - lado - (len(redes) - 1) * paso - 14
        for nombre, url in redes:
            _qr(c, url, x, 104, lado)
            c.setFillColor(VERDE_NOCHE)
            c.setFont("Helvetica-Bold", 8)
            c.drawCentredString(x + lado / 2, 92, nombre)
            x += paso

    # Pie verde con contactos
    c.setFillColor(VERDE_NOCHE)
    c.rect(0, 0, ancho, 82, stroke=0, fill=1)
    c.setFillColor(DORADO)
    c.rect(0, 82, ancho, 3, stroke=0, fill=1)
    x_texto = margen
    if logo:
        try:
            c.drawImage(ImageReader(logo), margen - 10, 2, 120, 78, preserveAspectRatio=True, anchor="w", mask="auto")
            x_texto = margen + 112
        except OSError:
            pass
    asesores = empresa.get("asesores") or []
    partes = []
    for nombre, cel in asesores:
        partes.append((nombre.upper(), f"CEL {cel}"))
    x = x_texto
    y_linea = 50
    ancho_disp = ancho - margen - x_texto
    total = sum(pdfmetrics.stringWidth(n + "  " + t, "Anton", 15) for n, t in partes) + 24 * max(len(partes) - 1, 0)
    tam = 15 if total <= ancho_disp else 15 * ancho_disp / total
    for i, (nombre, tel) in enumerate(partes):
        if i:
            c.setFillColor(DORADO)
            c.setFont("Anton", tam)
            c.drawString(x + 9 * tam / 15, y_linea, "|")
            x += 24 * tam / 15
        c.setFillColor(DORADO)
        c.setFont("Anton", tam)
        c.drawString(x, y_linea, nombre)
        x += pdfmetrics.stringWidth(nombre + "  ", "Anton", tam)
        c.setFillColor(white)
        c.drawString(x, y_linea, tel)
        x += pdfmetrics.stringWidth(tel, "Anton", tam)
    c.setFillColor(white)
    c.setFont("FASolid", 9)
    y2 = 31
    x = x_texto
    if empresa.get("correo"):
        c.drawString(x, y2, ICONOS["correo"])
        c.setFont("Helvetica", 9.5)
        c.drawString(x + 14, y2, empresa["correo"])
        c.linkURL(f"mailto:{empresa['correo']}", (x, y2 - 3, x + 200, y2 + 10), relative=0)
        x += 14 + pdfmetrics.stringWidth(empresa["correo"], "Helvetica", 9.5) + 18
    c.setFont("FABrands", 10)
    c.drawString(x, y2, WHATSAPP)
    c.setFont("Helvetica", 9.5)
    c.drawString(x + 14, y2, "Escríbenos por WhatsApp")
    if empresa.get("whatsapp"):
        c.linkURL(f"https://wa.me/{empresa['whatsapp']}", (x, y2 - 3, x + 140, y2 + 10), relative=0)
    c.setFillColor(HexColor("#C9D3BE"))
    c.setFont("Helvetica", 6.5)
    c.drawString(x_texto, 12, f"Ficha generada el {ctx['fecha']}. Los valores y condiciones están sujetos a cambios sin previo aviso.")

    c.showPage()
    c.save()
    return memoria.getvalue()
