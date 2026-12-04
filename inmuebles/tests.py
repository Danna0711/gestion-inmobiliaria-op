from django.contrib.auth import get_user_model
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from .models import Inmueble, Propietario


def oferta(valor, modalidad="venta", indice=0, total=1, iniciales=0, **extra):
    """Datos de formulario para enviar ofertas comerciales junto con el inmueble."""
    datos = {
        "ofertas-TOTAL_FORMS": str(total), "ofertas-INITIAL_FORMS": str(iniciales),
        "ofertas-MIN_NUM_FORMS": "1", "ofertas-MAX_NUM_FORMS": "1000",
        f"ofertas-{indice}-modalidad": modalidad, f"ofertas-{indice}-valor": str(valor),
    }
    for clave, valor_extra in extra.items():
        datos[f"ofertas-{indice}-{clave}"] = valor_extra
    return datos


class ModuloInmueblesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_user("asesor", password="clave-segura-123")
        cls.propietario = Propietario.objects.create(
            nombre_completo="Ana Gómez", numero_identificacion="100200300", numero_contacto="3001112233"
        )

    def setUp(self):
        self.client.force_login(self.usuario)

    def crear_inmueble(self, **extra):
        datos = dict(
            propietario=self.propietario, ciudad="Bogotá", tipo_inmueble="apartamento",
            direccion="Calle 1 # 2-3", valor_transaccion=300000000,
        )
        datos.update(extra)
        return Inmueble.objects.create(**datos)

    # --- acceso ---
    def test_requiere_login(self):
        self.client.logout()
        resp = self.client.get(reverse("inmueble_list"))
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/accounts/login/", resp.url)

    # --- registro ---
    def test_formulario_se_muestra(self):
        resp = self.client.get(reverse("inmueble_create"))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Registrar inmueble")
        self.assertContains(resp, 'name="uso_suelo"')

    def test_registrar_inmueble(self):
        resp = self.client.post(reverse("inmueble_create"), {
            "propietario": self.propietario.pk, "ciudad": "Medellín", "tipo_inmueble": "bodega",
            "estado": "venta", "direccion": "Zona Industrial 5", **oferta("850000000"),
            "kva": "150", "altura": "8", "uso_suelo": "Industrial",
            "habitaciones": 0, "banos": 1, "garajes": 0, "depositos": 0,
        })
        self.assertEqual(Inmueble.objects.count(), 1)
        inm = Inmueble.objects.get()
        self.assertRedirects(resp, reverse("inmueble_detail", args=[inm.pk]))
        self.assertEqual(inm.uso_suelo, "Industrial")

    def test_registro_invalido_no_guarda(self):
        resp = self.client.post(reverse("inmueble_create"), {"ciudad": "Cali"})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Inmueble.objects.count(), 0)
        self.assertContains(resp, "Revisa los campos")

    # --- listado y búsqueda ---
    def test_listado_y_busqueda(self):
        self.crear_inmueble(direccion="Carrera 7 # 10-20")
        self.crear_inmueble(direccion="Avenida Sur 99", ciudad="Cali", tipo_inmueble="casa")
        resp = self.client.get(reverse("inmueble_list"))
        self.assertContains(resp, "Carrera 7")
        self.assertContains(resp, "Avenida Sur")
        resp = self.client.get(reverse("inmueble_list"), {"q": "Cali"})
        self.assertContains(resp, "Avenida Sur")
        self.assertNotContains(resp, "Carrera 7")
        resp = self.client.get(reverse("inmueble_list"), {"tipo": "apartamento"})
        self.assertContains(resp, "Carrera 7")
        self.assertNotContains(resp, "Avenida Sur")
        resp = self.client.get(reverse("inmueble_list"), {"q": "Ana"})
        self.assertContains(resp, "Carrera 7")

    # --- detalle, edición, borrado ---
    def test_detalle(self):
        inm = self.crear_inmueble()
        resp = self.client.get(reverse("inmueble_detail", args=[inm.pk]))
        self.assertContains(resp, "Ana Gómez")
        self.assertContains(resp, "Calle 1 # 2-3")

    def test_editar(self):
        inm = self.crear_inmueble()
        resp = self.client.get(reverse("inmueble_update", args=[inm.pk]))
        self.assertEqual(resp.status_code, 200)
        datos = resp.context["form"].initial.copy()
        datos.update({"direccion": "Nueva dirección 1", "propietario": self.propietario.pk})
        datos.update(oferta("300000000"))
        datos = {k: v for k, v in datos.items() if v is not None and v is not False}
        self.client.post(reverse("inmueble_update", args=[inm.pk]), datos)
        inm.refresh_from_db()
        self.assertEqual(inm.direccion, "Nueva dirección 1")

    def test_eliminar(self):
        inm = self.crear_inmueble()
        self.client.post(reverse("inmueble_delete", args=[inm.pk]))
        self.assertEqual(Inmueble.objects.count(), 0)

    # --- propietarios ---
    def test_registrar_propietario_y_volver(self):
        destino = reverse("inmueble_create")
        resp = self.client.post(
            reverse("propietario_create") + f"?next={destino}",
            {"nombre_completo": "Luis Pérez", "numero_identificacion": "555", "numero_contacto": "3100000000"},
        )
        self.assertRedirects(resp, destino)
        self.assertTrue(Propietario.objects.filter(numero_identificacion="555").exists())

    def test_next_externo_no_se_acepta(self):
        resp = self.client.post(
            reverse("propietario_create") + "?next=https://malicioso.example/",
            {"nombre_completo": "X", "numero_identificacion": "777", "numero_contacto": "1"},
        )
        self.assertRedirects(resp, reverse("propietario_list"))

    def test_identificacion_duplicada_rechazada(self):
        resp = self.client.post(reverse("propietario_create"), {
            "nombre_completo": "Otro", "numero_identificacion": "100200300", "numero_contacto": "1",
        })
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Propietario.objects.count(), 1)

    def test_listado_propietarios(self):
        resp = self.client.get(reverse("propietario_list"), {"q": "Gómez"})
        self.assertContains(resp, "Ana Gómez")


class FormatoTests(TestCase):
    def test_pesos_numero_fecha(self):
        from datetime import date
        from decimal import Decimal

        from . import formato

        self.assertEqual(formato.pesos(Decimal("2300000000.00")), "$ 2.300.000.000")
        self.assertEqual(formato.numero(Decimal("85.50")), "85,5")
        self.assertEqual(formato.numero(Decimal("1200.00")), "1.200")
        self.assertEqual(formato.numero(Decimal("0.00")), "0")
        self.assertEqual(formato.fecha(date(2026, 10, 16)), "16/10/2026")

    def test_detalle_muestra_formato_y_tildes(self):
        usuario = get_user_model().objects.create_user("u2", password="clave-segura-123")
        self.client.force_login(usuario)
        p = Propietario.objects.create(nombre_completo="A", numero_identificacion="1", numero_contacto="1")
        inm = Inmueble.objects.create(
            propietario=p, ciudad="Bogotá", tipo_inmueble="casa", direccion="Calle 1",
            valor_transaccion=2300000000, banos=1,
        )
        resp = self.client.get(reverse("inmueble_detail", args=[inm.pk]))
        self.assertContains(resp, "$ 2.300.000.000")
        self.assertContains(resp, "Dirección")
        self.assertContains(resp, "Baños")
        self.assertContains(resp, "Valor de la transacción")


import io
import os
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image

from .models import ArchivoContrato, ArchivoPoliza, Fotografia

MEDIA_TEMPORAL = tempfile.mkdtemp()


def imagen_de_prueba(nombre="foto.png"):
    buffer = io.BytesIO()
    Image.new("RGB", (20, 20), "red").save(buffer, format="PNG")
    return SimpleUploadedFile(nombre, buffer.getvalue(), content_type="image/png")


@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class FotografiasTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA_TEMPORAL, ignore_errors=True)

    def setUp(self):
        self.usuario = get_user_model().objects.create_user("foto", password="clave-segura-123")
        self.client.force_login(self.usuario)
        propietario = Propietario.objects.create(
            nombre_completo="P", numero_identificacion="42", numero_contacto="1"
        )
        self.inmueble = Inmueble.objects.create(
            propietario=propietario, ciudad="Cali", tipo_inmueble="casa",
            direccion="Calle 5", valor_transaccion=100,
        )

    def subir(self, archivos, etiqueta=""):
        return self.client.post(
            reverse("foto_subir", args=[self.inmueble.pk]),
            {"archivos": archivos, "etiqueta": etiqueta},
        )

    def test_subir_varias_fotos(self):
        resp = self.subir([imagen_de_prueba("a.png"), imagen_de_prueba("b.png")], "Fachada")
        self.assertRedirects(resp, reverse("inmueble_detail", args=[self.inmueble.pk]))
        self.assertEqual(self.inmueble.fotografias.count(), 2)
        self.assertEqual(self.inmueble.fotografias.first().etiqueta, "Fachada")

    def test_detalle_muestra_galeria(self):
        self.subir([imagen_de_prueba()], "Sala")
        resp = self.client.get(reverse("inmueble_detail", args=[self.inmueble.pk]))
        self.assertContains(resp, "Fotografías (1)")
        self.assertContains(resp, "Sala")

    def test_archivo_que_no_es_imagen_se_rechaza(self):
        falso = SimpleUploadedFile("nota.txt", b"hola", content_type="text/plain")
        self.subir([falso])
        self.assertEqual(self.inmueble.fotografias.count(), 0)
        resp = self.client.get(reverse("inmueble_detail", args=[self.inmueble.pk]))
        self.assertContains(resp, "no es una imagen válida")

    def test_subir_sin_archivos_se_rechaza(self):
        self.client.post(reverse("foto_subir", args=[self.inmueble.pk]), {"etiqueta": "x"})
        self.assertEqual(self.inmueble.fotografias.count(), 0)

    def test_eliminar_borra_registro_y_archivo(self):
        self.subir([imagen_de_prueba()])
        foto = self.inmueble.fotografias.get()
        ruta = foto.archivo.path
        self.assertTrue(os.path.exists(ruta))
        self.client.post(reverse("foto_eliminar", args=[foto.pk]))
        self.assertFalse(Fotografia.objects.filter(pk=foto.pk).exists())
        self.assertFalse(os.path.exists(ruta))

    def test_eliminar_inmueble_borra_sus_archivos(self):
        self.subir([imagen_de_prueba()])
        ruta = self.inmueble.fotografias.get().archivo.path
        self.client.post(reverse("inmueble_delete", args=[self.inmueble.pk]))
        self.assertFalse(os.path.exists(ruta))

    def test_requiere_login(self):
        self.client.logout()
        resp = self.subir([imagen_de_prueba()])
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/accounts/login/", resp.url)
        self.assertEqual(Fotografia.objects.count(), 0)

    def test_eliminar_por_get_no_esta_permitido(self):
        self.subir([imagen_de_prueba()])
        foto = self.inmueble.fotografias.get()
        resp = self.client.get(reverse("foto_eliminar", args=[foto.pk]))
        self.assertEqual(resp.status_code, 405)
        self.assertTrue(Fotografia.objects.filter(pk=foto.pk).exists())


class UsoSueloTests(TestCase):
    def test_uso_suelo_se_muestra_para_bodega_y_local_no_para_otros(self):
        from .forms import InmuebleForm

        secciones = {s["titulo"]: s for s in InmuebleForm().secciones()}
        seccion = secciones["Datos de bodega y local"]
        self.assertEqual(set(seccion["tipos"].split(",")), {"bodega", "local"})
        nombres = [c.name for c in seccion["campos"]]
        self.assertIn("uso_suelo", nombres)
        self.assertIn("kva", nombres)
        self.assertIn("altura", nombres)

    def test_registrar_local_con_uso_suelo(self):
        usuario = get_user_model().objects.create_user("l", password="clave-segura-123")
        self.client.force_login(usuario)
        p = Propietario.objects.create(nombre_completo="L", numero_identificacion="8", numero_contacto="1")
        self.client.post(reverse("inmueble_create"), {
            "propietario": p.pk, "ciudad": "Bogotá", "tipo_inmueble": "local", "estado": "venta",
            "direccion": "Centro 1", **oferta("100000000"), "uso_suelo": "Comercio de ropa",
            "habitaciones": 0, "banos": 1, "garajes": 0, "depositos": 0,
        })
        self.assertEqual(Inmueble.objects.get().uso_suelo, "Comercio de ropa")


class InformacionAdicionalTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user("ia", password="clave-segura-123")
        self.client.force_login(self.usuario)
        self.propietario = Propietario.objects.create(
            nombre_completo="I", numero_identificacion="77", numero_contacto="1"
        )

    def test_seccion_disponible_para_todos_los_tipos(self):
        from .forms import InmuebleForm

        seccion = {s["titulo"]: s for s in InmuebleForm().secciones()}["Información adicional"]
        self.assertEqual(seccion["tipos"], "")  # sin restricción de tipo
        self.assertEqual([c.name for c in seccion["campos"]], ["informacion_adicional"])

    def test_registrar_y_ver_en_detalle_para_cada_tipo(self):
        for tipo in ("casa", "apartamento", "bodega", "local", "lote_vacio", "lote_construccion", "otro"):
            resp = self.client.post(reverse("inmueble_create"), {
                "propietario": self.propietario.pk, "ciudad": "Bogotá", "tipo_inmueble": tipo,
                "estado": "venta", "direccion": f"Dir {tipo}", **oferta("1000"),
                "informacion_adicional": f"Nota de {tipo}\nsegunda línea",
                "habitaciones": 0, "banos": 0, "garajes": 0, "depositos": 0,
            })
            inm = Inmueble.objects.get(direccion=f"Dir {tipo}")
            self.assertRedirects(resp, reverse("inmueble_detail", args=[inm.pk]))
            self.assertEqual(inm.informacion_adicional, f"Nota de {tipo}\nsegunda línea")
            detalle = self.client.get(reverse("inmueble_detail", args=[inm.pk]))
            self.assertContains(detalle, f"Nota de {tipo}")
            self.assertContains(detalle, "<br>")  # respeta los saltos de línea

    def test_es_opcional(self):
        resp = self.client.post(reverse("inmueble_create"), {
            "propietario": self.propietario.pk, "ciudad": "Cali", "tipo_inmueble": "casa",
            "estado": "venta", "direccion": "Sin nota", **oferta("1000"),
            "habitaciones": 0, "banos": 0, "garajes": 0, "depositos": 0,
        })
        inm = Inmueble.objects.get(direccion="Sin nota")
        self.assertRedirects(resp, reverse("inmueble_detail", args=[inm.pk]))
        detalle = self.client.get(reverse("inmueble_detail", args=[inm.pk]))
        self.assertNotContains(detalle, "Información adicional</div>")


# ======================= DOCUMENTOS LEGALES Y PÓLIZAS =======================

from datetime import date, timedelta

from django.utils import timezone

from .models import Documento, Poliza


def pdf_de_prueba(nombre="escritura.pdf", contenido=b"%PDF-1.4 prueba"):
    return SimpleUploadedFile(nombre, contenido, content_type="application/pdf")


@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class DocumentosTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user("docs", password="clave-segura-123")
        self.client.force_login(self.usuario)
        propietario = Propietario.objects.create(
            nombre_completo="P", numero_identificacion="77", numero_contacto="1"
        )
        self.inmueble = Inmueble.objects.create(
            propietario=propietario, ciudad="Cali", tipo_inmueble="casa",
            direccion="Calle 9", valor_transaccion=100,
        )

    def subir(self, archivos, tipo="escritura"):
        return self.client.post(
            reverse("documento_subir", args=[self.inmueble.pk]),
            {"tipo_documento": tipo, "archivos": archivos},
        )

    def test_subir_varios_documentos(self):
        resp = self.subir([pdf_de_prueba("a.pdf"), pdf_de_prueba("b.pdf")], "planos")
        self.assertRedirects(resp, reverse("inmueble_detail", args=[self.inmueble.pk]))
        self.assertEqual(self.inmueble.documentos.count(), 2)
        self.assertEqual(self.inmueble.documentos.first().tipo_documento, "planos")

    def test_detalle_lista_documentos(self):
        self.subir([pdf_de_prueba("mi_escritura.pdf")])
        resp = self.client.get(reverse("inmueble_detail", args=[self.inmueble.pk]))
        self.assertContains(resp, "Documentos legales (1)")
        self.assertContains(resp, "Escritura")
        self.assertContains(resp, "mi_escritura")

    def test_formato_no_permitido_se_rechaza(self):
        malo = SimpleUploadedFile("virus.exe", b"MZ", content_type="application/octet-stream")
        self.subir([malo])
        self.assertEqual(self.inmueble.documentos.count(), 0)
        resp = self.client.get(reverse("inmueble_detail", args=[self.inmueble.pk]))
        self.assertContains(resp, "no es un formato permitido")

    def test_tipo_invalido_se_rechaza(self):
        self.subir([pdf_de_prueba()], tipo="inventado")
        self.assertEqual(self.inmueble.documentos.count(), 0)

    def test_subir_sin_archivos_se_rechaza(self):
        self.client.post(
            reverse("documento_subir", args=[self.inmueble.pk]), {"tipo_documento": "otro"}
        )
        self.assertEqual(self.inmueble.documentos.count(), 0)

    def test_documento_demasiado_grande(self):
        from . import forms
        original = forms.TAMANO_MAXIMO_DOCUMENTO
        forms.TAMANO_MAXIMO_DOCUMENTO = 5
        try:
            self.subir([pdf_de_prueba(contenido=b"123456789")])
        finally:
            forms.TAMANO_MAXIMO_DOCUMENTO = original
        self.assertEqual(self.inmueble.documentos.count(), 0)

    def test_eliminar_borra_registro_y_archivo(self):
        self.subir([pdf_de_prueba()])
        doc = self.inmueble.documentos.get()
        ruta = doc.archivo.path
        self.assertTrue(os.path.exists(ruta))
        resp = self.client.post(reverse("documento_eliminar", args=[doc.pk]))
        self.assertRedirects(resp, reverse("inmueble_detail", args=[self.inmueble.pk]))
        self.assertFalse(Documento.objects.filter(pk=doc.pk).exists())
        self.assertFalse(os.path.exists(ruta))

    def test_eliminar_por_get_no_esta_permitido(self):
        self.subir([pdf_de_prueba()])
        doc = self.inmueble.documentos.get()
        resp = self.client.get(reverse("documento_eliminar", args=[doc.pk]))
        self.assertEqual(resp.status_code, 405)
        self.assertTrue(Documento.objects.filter(pk=doc.pk).exists())

    def test_requiere_login(self):
        self.client.logout()
        resp = self.subir([pdf_de_prueba()])
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(Documento.objects.count(), 0)

    def test_eliminar_inmueble_borra_archivos_de_documentos(self):
        self.subir([pdf_de_prueba()])
        ruta = self.inmueble.documentos.get().archivo.path
        self.client.post(reverse("inmueble_delete", args=[self.inmueble.pk]))
        self.assertEqual(Documento.objects.count(), 0)
        self.assertFalse(os.path.exists(ruta))


class PolizasTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user("pol", password="clave-segura-123")
        self.client.force_login(self.usuario)
        propietario = Propietario.objects.create(
            nombre_completo="Prop Uno", numero_identificacion="88", numero_contacto="1"
        )
        self.inmueble = Inmueble.objects.create(
            propietario=propietario, ciudad="Cali", tipo_inmueble="casa",
            direccion="Carrera 7", valor_transaccion=100,
        )
        self.hoy = timezone.localdate()

    def nueva(self, dias, nombre="Todo riesgo"):
        return Poliza.objects.create(
            inmueble=self.inmueble, nombre_poliza=nombre, valor=1000000,
            fecha_vencimiento=self.hoy + timedelta(days=dias),
        )

    def datos(self, **extra):
        d = {
            "nombre_poliza": "Incendio", "valor": "2500000",
            "fecha_vencimiento": (self.hoy + timedelta(days=200)).isoformat(),
            "numero_contrato": "AB-123",
        }
        d.update(extra)
        return d

    # --- regla de estado ---
    def test_estados_segun_dias(self):
        from . import formato
        hoy = date(2026, 10, 22)
        casos = {
            date(2026, 10, 21): ("vencida", "Vencida hace 1 día"),
            date(2026, 10, 12): ("vencida", "Vencida hace 10 días"),
            date(2026, 10, 22): ("por_vencer", "Vence hoy"),
            date(2026, 10, 23): ("por_vencer", "Vence en 1 día"),
            date(2026, 11, 21): ("por_vencer", "Vence en 30 días"),   # límite: aún avisa
            date(2026, 11, 22): ("vigente", "Vigente"),               # 31 días: no avisa
        }
        for fecha_v, (estado, texto) in casos.items():
            e, _, t = formato.estado_poliza(fecha_v, hoy)
            self.assertEqual((e, t), (estado, texto), fecha_v)

    # --- registro ---
    def test_formulario_se_muestra(self):
        resp = self.client.get(reverse("poliza_create", args=[self.inmueble.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Registrar póliza")
        self.assertContains(resp, 'type="date"')

    def test_registrar_poliza(self):
        resp = self.client.post(reverse("poliza_create", args=[self.inmueble.pk]), self.datos())
        self.assertRedirects(resp, reverse("inmueble_detail", args=[self.inmueble.pk]))
        poliza = self.inmueble.polizas.get()
        self.assertEqual(poliza.nombre_poliza, "Incendio")
        self.assertEqual(poliza.numero_contrato, "AB-123")

    def test_registrar_sin_numero_de_contrato(self):
        self.client.post(
            reverse("poliza_create", args=[self.inmueble.pk]), self.datos(numero_contrato="")
        )
        self.assertEqual(self.inmueble.polizas.count(), 1)

    def test_registro_invalido_no_guarda(self):
        resp = self.client.post(
            reverse("poliza_create", args=[self.inmueble.pk]), {"nombre_poliza": "X"}
        )
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(Poliza.objects.count(), 0)

    def test_valor_negativo_se_rechaza(self):
        resp = self.client.post(
            reverse("poliza_create", args=[self.inmueble.pk]), self.datos(valor="-5")
        )
        self.assertEqual(Poliza.objects.count(), 0)
        self.assertContains(resp, "no puede ser negativo")

    def test_editar_poliza(self):
        p = self.nueva(100)
        resp = self.client.post(reverse("poliza_update", args=[p.pk]), self.datos(nombre_poliza="Nueva"))
        self.assertRedirects(resp, reverse("inmueble_detail", args=[self.inmueble.pk]))
        p.refresh_from_db()
        self.assertEqual(p.nombre_poliza, "Nueva")

    def test_eliminar_poliza(self):
        p = self.nueva(100)
        resp = self.client.post(reverse("poliza_delete", args=[p.pk]))
        self.assertRedirects(resp, reverse("inmueble_detail", args=[self.inmueble.pk]))
        self.assertEqual(Poliza.objects.count(), 0)
        self.assertEqual(self.client.get(reverse("poliza_delete", args=[999])).status_code, 405)

    # --- alertas ---
    def test_detalle_muestra_estado_y_alerta(self):
        self.nueva(10, "Por vencer")
        self.nueva(-3, "Ya vencida")
        self.nueva(90, "Vigente larga")
        resp = self.client.get(reverse("inmueble_detail", args=[self.inmueble.pk]))
        self.assertContains(resp, "Pólizas (3)")
        self.assertContains(resp, "Vence en 10 días")
        self.assertContains(resp, "Vencida hace 3 días")
        self.assertContains(resp, "Hay 2 pólizas vencidas o próximas a vencer.")

    def test_pagina_de_alertas_solo_muestra_las_que_corresponden(self):
        self.nueva(5, "Poliza proxima")
        self.nueva(-1, "Poliza vencida")
        self.nueva(60, "Poliza lejana")
        resp = self.client.get(reverse("poliza_alertas"))
        self.assertContains(resp, "Poliza proxima")
        self.assertContains(resp, "Poliza vencida")
        self.assertNotContains(resp, "Poliza lejana")
        resp = self.client.get(reverse("poliza_alertas") + "?todas=1")
        self.assertContains(resp, "Poliza lejana")

    def test_alertas_ordenadas_por_vencimiento(self):
        self.nueva(20, "BBB")
        self.nueva(-5, "AAA")
        resp = self.client.get(reverse("poliza_alertas"))
        contenido = resp.content.decode()
        self.assertLess(contenido.index("AAA"), contenido.index("BBB"))

    def test_listado_muestra_aviso_si_hay_alertas(self):
        resp = self.client.get(reverse("inmueble_list"))
        self.assertNotContains(resp, "vencida o próxima a vencer")
        self.nueva(7)
        resp = self.client.get(reverse("inmueble_list"))
        self.assertContains(resp, "Hay 1 póliza vencida o próxima a vencer.")

    def test_sin_alertas_muestra_mensaje(self):
        resp = self.client.get(reverse("poliza_alertas"))
        self.assertContains(resp, "No hay pólizas vencidas ni por vencer.")

    def test_requiere_login(self):
        self.client.logout()
        for nombre, args in (("poliza_alertas", []), ("poliza_create", [self.inmueble.pk])):
            resp = self.client.get(reverse(nombre, args=args))
            self.assertEqual(resp.status_code, 302)
            self.assertIn("/accounts/login/", resp.url)


@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class PolizaDocumentoTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user("polarch", password="clave-segura-123")
        self.client.force_login(self.usuario)
        propietario = Propietario.objects.create(
            nombre_completo="P", numero_identificacion="55", numero_contacto="1"
        )
        self.inmueble = Inmueble.objects.create(
            propietario=propietario, ciudad="Cali", tipo_inmueble="casa",
            direccion="Calle 3", valor_transaccion=100,
        )

    def datos(self, **extra):
        d = {
            "nombre_poliza": "Incendio", "valor": "1000",
            "fecha_vencimiento": (timezone.localdate() + timedelta(days=90)).isoformat(),
            "numero_contrato": "X1",
        }
        d.update(extra)
        return d

    def crear(self, *archivos):
        datos = self.datos()
        if archivos:
            datos["archivos"] = list(archivos)
        return self.client.post(reverse("poliza_create", args=[self.inmueble.pk]), datos)

    def test_registrar_poliza_con_documento(self):
        resp = self.crear(pdf_de_prueba("poliza.pdf"))
        self.assertRedirects(resp, reverse("inmueble_detail", args=[self.inmueble.pk]))
        poliza = self.inmueble.polizas.get()
        self.assertTrue(poliza.archivos.get().archivo.name.endswith(".pdf"))
        detalle = self.client.get(reverse("inmueble_detail", args=[self.inmueble.pk]))
        self.assertContains(detalle, "poliza")

    def test_registrar_poliza_con_varios_documentos(self):
        self.crear(pdf_de_prueba("poliza.pdf"), pdf_de_prueba("anexo.pdf"), pdf_de_prueba("recibo.pdf"))
        poliza = self.inmueble.polizas.get()
        self.assertEqual(poliza.archivos.count(), 3)
        detalle = self.client.get(reverse("inmueble_detail", args=[self.inmueble.pk]))
        for nombre in ("poliza", "anexo", "recibo"):
            self.assertContains(detalle, nombre)

    def test_documento_es_opcional(self):
        self.crear()
        self.assertEqual(self.inmueble.polizas.count(), 1)
        self.assertFalse(self.inmueble.polizas.get().archivos.exists())

    def test_formato_no_permitido_se_rechaza(self):
        malo = SimpleUploadedFile("virus.exe", b"MZ", content_type="application/octet-stream")
        resp = self.crear(pdf_de_prueba("bueno.pdf"), malo)
        self.assertEqual(self.inmueble.polizas.count(), 0)
        self.assertContains(resp, "no es un formato permitido")

    def test_editar_agrega_documentos_sin_borrar_los_anteriores(self):
        self.crear(pdf_de_prueba("uno.pdf"))
        poliza = self.inmueble.polizas.get()
        ruta = poliza.archivos.get().archivo.path
        datos = self.datos(archivos=[pdf_de_prueba("dos.pdf")])
        self.client.post(reverse("poliza_update", args=[poliza.pk]), datos)
        self.assertEqual(poliza.archivos.count(), 2)
        self.assertTrue(os.path.exists(ruta))

    def test_editar_sin_subir_archivo_conserva_el_actual(self):
        self.crear(pdf_de_prueba("uno.pdf"))
        poliza = self.inmueble.polizas.get()
        ruta = poliza.archivos.get().archivo.path
        self.client.post(reverse("poliza_update", args=[poliza.pk]), self.datos(nombre_poliza="Otro nombre"))
        poliza.refresh_from_db()
        self.assertEqual(poliza.nombre_poliza, "Otro nombre")
        self.assertEqual(poliza.archivos.get().archivo.path, ruta)
        self.assertTrue(os.path.exists(ruta))

    def test_quitar_un_documento_borra_solo_ese_archivo(self):
        self.crear(pdf_de_prueba("uno.pdf"), pdf_de_prueba("dos.pdf"))
        poliza = self.inmueble.polizas.get()
        uno, dos = poliza.archivos.all()
        ruta_uno, ruta_dos = uno.archivo.path, dos.archivo.path
        self.client.post(reverse("poliza_update", args=[poliza.pk]), self.datos(quitar_archivo=[str(uno.pk)]))
        self.assertEqual(list(poliza.archivos.all()), [dos])
        self.assertFalse(os.path.exists(ruta_uno))
        self.assertTrue(os.path.exists(ruta_dos))

    def test_no_se_pueden_quitar_documentos_de_otra_poliza(self):
        self.crear(pdf_de_prueba("ajeno.pdf"))
        ajena = self.inmueble.polizas.get()
        adjunto = ajena.archivos.get()
        self.crear()
        otra = self.inmueble.polizas.exclude(pk=ajena.pk).get()
        self.client.post(reverse("poliza_update", args=[otra.pk]), self.datos(quitar_archivo=[str(adjunto.pk)]))
        self.assertTrue(ArchivoPoliza.objects.filter(pk=adjunto.pk).exists())
        self.assertTrue(os.path.exists(adjunto.archivo.path))

    def test_formulario_de_edicion_muestra_los_documentos_para_quitar(self):
        self.crear(pdf_de_prueba("uno.pdf"))
        poliza = self.inmueble.polizas.get()
        resp = self.client.get(reverse("poliza_update", args=[poliza.pk]))
        self.assertContains(resp, 'name="quitar_archivo"')
        self.assertContains(resp, 'multiple')

    def test_eliminar_poliza_borra_todos_sus_archivos(self):
        self.crear(pdf_de_prueba("a.pdf"), pdf_de_prueba("b.pdf"))
        poliza = self.inmueble.polizas.get()
        rutas = [a.archivo.path for a in poliza.archivos.all()]
        self.client.post(reverse("poliza_delete", args=[poliza.pk]))
        self.assertEqual(Poliza.objects.count(), 0)
        self.assertFalse(ArchivoPoliza.objects.exists())
        for ruta in rutas:
            self.assertFalse(os.path.exists(ruta))

    def test_eliminar_inmueble_borra_archivos_de_polizas(self):
        self.crear(pdf_de_prueba())
        ruta = self.inmueble.polizas.get().archivos.get().archivo.path
        self.client.post(reverse("inmueble_delete", args=[self.inmueble.pk]))
        self.assertFalse(os.path.exists(ruta))


# ============================ BÚSQUEDA Y FILTROS ============================

from .models import OfertaComercial

class BusquedaFiltrosTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_user("busca", password="clave-segura-123")
        p1 = Propietario.objects.create(nombre_completo="Laura Ríos", numero_identificacion="901", numero_contacto="1")
        p2 = Propietario.objects.create(nombre_completo="Mario Paz", numero_identificacion="902", numero_contacto="2")

        def crear(direccion, **extra):
            datos = dict(propietario=p1, ciudad="Bogotá", tipo_inmueble="apartamento",
                         direccion=direccion, valor_transaccion=300000000, habitaciones=2)
            datos.update(extra)
            inmueble = Inmueble.objects.create(**datos)
            OfertaComercial.objects.create(
                inmueble=inmueble, valor=inmueble.valor_transaccion,
                modalidad="arriendo" if inmueble.estado == "arriendo" else "venta",
            )
            return inmueble

        crear("INM-A Cedritos", barrio="Cedritos", valor_transaccion=250000000, habitaciones=2)
        crear("INM-B Chapinero", barrio="Chapinero Alto", valor_transaccion=480000000, habitaciones=3)
        crear("INM-C Poblado", ciudad="Medellín", barrio="El Poblado", valor_transaccion=620000000,
              habitaciones=4, propietario=p2)
        crear("INM-D Bodega", ciudad="Medellín", barrio="Guayabal", tipo_inmueble="bodega",
              valor_transaccion=900000000, habitaciones=0, estado="arriendo")

    def setUp(self):
        self.client.force_login(self.usuario)

    def buscar(self, **filtros):
        return self.client.get(reverse("inmueble_list"), filtros)

    def direcciones(self, resp):
        return [i.direccion.split()[0] for i in resp.context["inmuebles"]]

    def test_sin_filtros_muestra_todos(self):
        resp = self.buscar()
        self.assertEqual(len(resp.context["inmuebles"]), 4)
        self.assertNotContains(resp, "inmuebles encontrados")

    def test_filtro_ciudad(self):
        resp = self.buscar(ciudad="Medellín")
        self.assertEqual(sorted(self.direcciones(resp)), ["INM-C", "INM-D"])
        self.assertContains(resp, "2 inmuebles encontrados")

    def test_lista_de_ciudades_sale_de_los_inmuebles(self):
        resp = self.buscar()
        opciones = [v for v, _ in resp.context["form_busqueda"].fields["ciudad"].choices]
        self.assertEqual(opciones, ["", "Bogotá", "Medellín"])

    def test_filtro_barrio_parcial(self):
        resp = self.buscar(barrio="chapi")
        self.assertEqual(self.direcciones(resp), ["INM-B"])

    def test_rango_de_precio_con_puntos(self):
        resp = self.buscar(precio_min="300.000.000", precio_max="$ 700.000.000")
        self.assertEqual(sorted(self.direcciones(resp)), ["INM-B", "INM-C"])

    def test_solo_precio_minimo(self):
        resp = self.buscar(precio_min="600000000")
        self.assertEqual(sorted(self.direcciones(resp)), ["INM-C", "INM-D"])

    def test_precio_invalido_muestra_error_y_aplica_los_demas(self):
        resp = self.buscar(precio_min="mucho", ciudad="Bogotá")
        self.assertContains(resp, "Escribe solo números")
        self.assertEqual(sorted(self.direcciones(resp)), ["INM-A", "INM-B"])

    def test_precio_minimo_mayor_que_maximo(self):
        resp = self.buscar(precio_min="800000000", precio_max="100000000")
        self.assertContains(resp, "debe ser mayor o igual")

    def test_habitaciones_minimas(self):
        resp = self.buscar(habitaciones_min="3")
        self.assertEqual(sorted(self.direcciones(resp)), ["INM-B", "INM-C"])

    def test_filtros_combinados(self):
        resp = self.buscar(ciudad="Medellín", tipo="apartamento", precio_max="700000000", habitaciones_min="4")
        self.assertEqual(self.direcciones(resp), ["INM-C"])
        resp = self.buscar(ciudad="Bogotá", estado="arriendo")
        self.assertEqual(self.direcciones(resp), [])
        self.assertContains(resp, "No hay inmuebles que coincidan")

    def test_busqueda_por_texto_sigue_funcionando(self):
        resp = self.buscar(q="Mario")
        self.assertEqual(self.direcciones(resp), ["INM-C"])

    def test_ordenar_por_precio(self):
        resp = self.buscar(orden="precio_asc")
        self.assertEqual(self.direcciones(resp), ["INM-A", "INM-B", "INM-C", "INM-D"])
        resp = self.buscar(orden="precio_desc")
        self.assertEqual(self.direcciones(resp), ["INM-D", "INM-C", "INM-B", "INM-A"])

    def test_ordenar_por_habitaciones(self):
        resp = self.buscar(orden="habitaciones_desc")
        self.assertEqual(self.direcciones(resp)[0], "INM-C")

    def test_panel_avanzado_abierto_si_hay_filtros_avanzados(self):
        self.assertFalse(self.buscar(tipo="casa").context["mostrar_avanzados"])
        self.assertTrue(self.buscar(barrio="Cedritos").context["mostrar_avanzados"])

    def test_paginacion_conserva_filtros(self):
        resp = self.buscar(ciudad="Medellín", page="1")
        self.assertIn("ciudad=Medell", resp.context["filtros_url"])
        self.assertNotIn("page", resp.context["filtros_url"])


# ============================== FICHA EN PDF ==============================

@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class FichaPDFTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(
            "ficha", password="clave-segura-123", first_name="Sara", last_name="Díaz"
        )
        self.client.force_login(self.usuario)
        self.propietario = Propietario.objects.create(
            nombre_completo="Propietario Secreto", numero_identificacion="5551234", numero_contacto="3009998877"
        )
        self.inmueble = Inmueble.objects.create(
            propietario=self.propietario, ciudad="Bogotá", barrio="Cedritos", tipo_inmueble="apartamento",
            direccion="Calle 140 # 12-30", valor_transaccion=350000000, valor_administracion=420000,
            habitaciones=3, banos=2, estrato=4, servicio_agua=True, ascensores=True,
            matricula_1="50N-123456", margen_negociacion=15000000, impuesto_predial=1800000,
            id_captacion="CAP-777", informacion_adicional="Vista exterior y cerca a TransMilenio.",
        )

    def html(self):
        from django.template.loader import render_to_string
        from . import ficha
        ctx = ficha.contexto_ficha(self.inmueble, self.usuario)
        ctx.update({"foto_principal": None, "filas_miniaturas": []})
        return render_to_string("inmuebles/ficha_pdf.html", ctx)

    def test_genera_pdf(self):
        resp = self.client.get(reverse("inmueble_ficha_pdf", args=[self.inmueble.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertTrue(resp.content.startswith(b"%PDF"))
        self.assertIn("inline", resp["Content-Disposition"])
        self.assertIn("ficha_apartamento_cedritos", resp["Content-Disposition"])

    def test_descargar(self):
        resp = self.client.get(reverse("inmueble_ficha_pdf", args=[self.inmueble.pk]), {"descargar": "1"})
        self.assertIn("attachment", resp["Content-Disposition"])

    def test_contenido_comercial(self):
        html = self.html()
        self.assertIn("Apartamento en Cedritos, Bogotá", html)
        self.assertIn("$ 350.000.000", html)
        self.assertIn("$ 420.000", html)
        self.assertIn("Calle 140 # 12-30", html)
        self.assertIn("Habitaciones", html)
        self.assertIn("Vista exterior", html)
        self.assertIn("311 553 7531", html)  # contacto de la inmobiliaria

    def test_areas_en_formato_colombiano(self):
        from decimal import Decimal
        self.inmueble.area_construida = Decimal("82.50")
        self.inmueble.save()
        html = self.html()
        self.assertIn("Área construida (m2)", html)
        self.assertIn("82,5", html)

    def test_no_incluye_datos_internos(self):
        html = self.html()
        for dato in ["Propietario Secreto", "5551234", "3009998877", "50N-123456",
                     "15.000.000", "1.800.000", "CAP-777", "Disponible"]:
            self.assertNotIn(dato, html, dato)

    def test_secciones_internas_no_estan_configuradas(self):
        from . import ficha
        configurados = {c for _, campos in ficha.SECCIONES_FICHA for c in campos}
        self.assertFalse(configurados & ficha.CAMPOS_INTERNOS)

    def test_si_no_falsos_se_omiten_y_servicios_se_muestran(self):
        from . import ficha
        self.inmueble.propiedad_horizontal = True  # las zonas comunes solo se muestran en una PH
        self.inmueble.nombre_conjunto = "Conjunto Los Pinos"
        self.inmueble.save()
        ctx = ficha.contexto_ficha(self.inmueble)
        filas = {e: v for s in ctx["secciones"] for e, v in s["filas"]}
        self.assertEqual(filas["Ascensores"], "Sí")
        self.assertEqual(filas["Servicio de agua"], "Sí")
        self.assertEqual(filas["Servicio de gas"], "No")
        self.assertNotIn("Club house", filas)

    def test_no_muestra_asesor(self):
        self.inmueble.nombre_agente = "Paola Gómez"
        self.inmueble.save()
        html = self.html()
        self.assertNotIn("Paola Gómez", html)
        self.assertNotIn("Sara Díaz", html)  # tampoco el usuario que genera la ficha
        self.assertNotIn("Asesor", html)

    def test_pdf_con_fotografias(self):
        from unittest import mock
        from . import ficha
        self.enterContext(mock.patch.object(ficha, "OPACIDAD_MARCA", 0))
        pdf_sin_fotos = self.client.get(reverse("inmueble_ficha_pdf", args=[self.inmueble.pk])).content
        sin_fotos = len(pdf_sin_fotos)
        for i in range(11):
            memoria = io.BytesIO()
            Image.new("RGB", (40, 30), (20 * i, 100, 255 - 20 * i)).save(memoria, "PNG")
            archivo = SimpleUploadedFile(f"f{i}.png", memoria.getvalue(), content_type="image/png")
            Fotografia.objects.create(inmueble=self.inmueble, archivo=archivo, etiqueta=f"Foto {i}")
        from . import ficha
        self.assertEqual(len(ficha.contexto_ficha(self.inmueble)["fotos"]), ficha.MAX_FOTOS)
        resp = self.client.get(reverse("inmueble_ficha_pdf", args=[self.inmueble.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertGreater(len(resp.content), sin_fotos)
        # las 9 fotos (3 en la portada y 6 en la galería) quedan incrustadas como imágenes,
        # además de las imágenes del logo que ya tenía la ficha sin fotos
        self.assertEqual(
            resp.content.count(b"/Subtype /Image") - pdf_sin_fotos.count(b"/Subtype /Image"), ficha.MAX_FOTOS
        )

    def test_logo_en_la_ficha(self):
        from unittest import mock as _mock
        from . import ficha as _ficha
        self.enterContext(_mock.patch.object(_ficha, "OPACIDAD_MARCA", 0))
        from . import ficha
        self.assertTrue(ficha.LOGO.exists())
        con_logo = self.client.get(reverse("inmueble_ficha_pdf", args=[self.inmueble.pk])).content
        # el logo va en el pie de la portada y en el encabezado de la ficha técnica
        self.assertGreaterEqual(con_logo.count(b"/Subtype /Image"), 2)

    def test_sin_logo_la_ficha_se_genera_igual(self):
        from unittest import mock as _mock
        from . import ficha as _ficha
        self.enterContext(_mock.patch.object(_ficha, "OPACIDAD_MARCA", 0))
        from pathlib import Path
        from unittest import mock
        from . import ficha
        with mock.patch.object(ficha, "LOGO", Path("no_existe.png")):
            resp = self.client.get(reverse("inmueble_ficha_pdf", args=[self.inmueble.pk]))
        self.assertTrue(resp.content.startswith(b"%PDF"))
        self.assertEqual(resp.content.count(b"/Subtype /Image"), 0)

    # --- portada comercial (página 1) ---
    def paginas(self, inmueble=None):
        from pypdf import PdfReader
        resp = self.client.get(reverse("inmueble_ficha_pdf", args=[(inmueble or self.inmueble).pk]))
        return PdfReader(io.BytesIO(resp.content)).pages

    def test_portada_es_la_primera_pagina(self):
        paginas = self.paginas()
        self.assertGreaterEqual(len(paginas), 2)  # portada + ficha técnica
        texto = paginas[0].extract_text()
        self.assertIn("APARTAMENTO EN VENTA", texto)
        self.assertIn("$ 350.000.000", texto)
        self.assertIn("3 HABITACIONES", texto)
        self.assertIn("SU MEJOR OPCIÓN EN FINCA RAÍZ", texto)
        self.assertIn("FICHA TÉCNICA", paginas[1].extract_text())

    def test_portada_tiene_contactos_y_enlaces_a_redes(self):
        from . import ficha
        pagina = self.paginas()[0]
        texto = pagina.extract_text()
        for nombre, celular in ficha.EMPRESA["asesores"]:
            self.assertIn(nombre.upper(), texto)
            self.assertIn(celular, texto)
        enlaces = {a.get_object()["/A"]["/URI"] for a in pagina.get("/Annots", [])}
        for _, url in ficha.EMPRESA["redes"]:
            self.assertIn(url, enlaces)
        self.assertIn(f"https://wa.me/{ficha.EMPRESA['whatsapp']}", enlaces)

    def test_portada_no_incluye_datos_internos(self):
        self.inmueble.nombre_agente = "Agente Interno"
        self.inmueble.save()
        texto = self.paginas()[0].extract_text()
        for dato in ["Propietario Secreto", "5551234", "3009998877", "50N-123456",
                     "15.000.000", "1.800.000", "CAP-777", "Agente Interno", "Sara Díaz"]:
            self.assertNotIn(dato, texto, dato)

    def test_titulo_comercial_segun_las_ofertas(self):
        from . import portada
        self.assertEqual(portada.titulo_comercial(self.inmueble), "APARTAMENTO EN VENTA")
        OfertaComercial.objects.create(inmueble=self.inmueble, modalidad="arriendo", valor=2000000)
        self.assertEqual(portada.titulo_comercial(self.inmueble), "APARTAMENTO EN ARRIENDO")
        OfertaComercial.objects.create(inmueble=self.inmueble, modalidad="venta", valor=300000000)
        self.assertEqual(portada.titulo_comercial(self.inmueble), "APARTAMENTO EN VENTA Y ARRIENDO")

    def test_destacados_de_bodega_y_relleno(self):
        from . import portada
        self.inmueble.tipo_inmueble = "bodega"
        self.inmueble.kva, self.inmueble.altura, self.inmueble.muelles = 50, 11, 4
        claves = [d[0] for d in portada.destacados(self.inmueble)]
        self.assertIn("kva", claves)
        self.assertIn("muelles", claves)
        self.assertLessEqual(len(claves), 5)
        vacio = Inmueble(propietario=self.propietario, ciudad="Cali", tipo_inmueble="lote_vacio",
                         direccion="Km 1", valor_transaccion=1)
        self.assertGreaterEqual(len(portada.destacados(vacio)), 3)  # se completa con servicios de OP

    def test_foto_dañada_no_impide_generar(self):
        Fotografia.objects.create(
            inmueble=self.inmueble, archivo=SimpleUploadedFile("rota.png", b"no es imagen")
        )
        resp = self.client.get(reverse("inmueble_ficha_pdf", args=[self.inmueble.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.content.startswith(b"%PDF"))

    def test_bodega_muestra_datos_tecnicos(self):
        self.inmueble.tipo_inmueble = "bodega"
        self.inmueble.kva = 150
        self.inmueble.uso_suelo = "Industrial"
        self.inmueble.save()
        html = self.html()
        self.assertIn("Datos técnicos", html)
        self.assertIn("Industrial", html)

    def test_detalle_tiene_botones(self):
        resp = self.client.get(reverse("inmueble_detail", args=[self.inmueble.pk]))
        self.assertContains(resp, "Ver ficha PDF")
        self.assertContains(resp, reverse("inmueble_ficha_pdf", args=[self.inmueble.pk]))

    def test_requiere_login(self):
        self.client.logout()
        resp = self.client.get(reverse("inmueble_ficha_pdf", args=[self.inmueble.pk]))
        self.assertEqual(resp.status_code, 302)


class MarcaDeAguaTests(TestCase):
    def setUp(self):
        propietario = Propietario.objects.create(
            nombre_completo="P", numero_identificacion="61", numero_contacto="1"
        )
        self.inmueble = Inmueble.objects.create(
            propietario=propietario, ciudad="Cali", tipo_inmueble="casa", direccion="Calle 1",
            valor_transaccion=100, informacion_adicional="Línea\n" * 120,  # fuerza más de una página
        )

    def imagenes_por_pagina(self, pdf):
        from pypdf import PdfReader
        resultado = []
        for pagina in PdfReader(io.BytesIO(pdf)).pages:
            xobjects = pagina["/Resources"].get("/XObject", {})
            resultado.append(len(xobjects))
        return resultado

    def generar(self, **cambios):
        from unittest import mock
        from . import ficha
        with mock.patch.multiple(ficha, **cambios) if cambios else mock.patch.object(ficha, "MAX_FOTOS", 7):
            return ficha.generar_pdf(self.inmueble)

    def test_archivo_de_marca_existe(self):
        from . import ficha
        self.assertTrue(ficha.MARCA_DE_AGUA.exists())

    def test_marca_en_todas_las_paginas(self):
        con_marca = self.imagenes_por_pagina(self.generar())
        sin_marca = self.imagenes_por_pagina(self.generar(OPACIDAD_MARCA=0))
        self.assertGreater(len(con_marca), 1)
        for con, sin in zip(con_marca, sin_marca):
            self.assertEqual(con, sin + 1)  # una imagen más por página: la marca de agua

    def test_sin_archivo_la_ficha_se_genera_sin_marca(self):
        from pathlib import Path
        pdf = self.generar(MARCA_DE_AGUA=Path("no_existe.png"))
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertEqual(self.imagenes_por_pagina(pdf), self.imagenes_por_pagina(self.generar(OPACIDAD_MARCA=0)))


# ======================== OFERTAS COMERCIALES Y BODEGA ========================

class OfertasComercialesTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user("ofe", password="clave-segura-123")
        self.client.force_login(self.usuario)
        self.propietario = Propietario.objects.create(
            nombre_completo="Dueño", numero_identificacion="4040", numero_contacto="1"
        )

    def base(self, **extra):
        datos = {
            "propietario": self.propietario.pk, "ciudad": "Bogotá", "tipo_inmueble": "bodega",
            "estado": "venta", "direccion": "Parque Industrial Santodomingo",
            "habitaciones": 0, "banos": 2, "garajes": 0, "depositos": 0,
        }
        datos.update(extra)
        return datos

    def dos_ofertas(self):
        """Como la presentación de la bodega: opción 1 en arriendo con IVA y opción 2."""
        datos = self.base()
        datos.update(oferta("157500000", "arriendo", indice=0, total=2, titulo="Opción 1",
                            aplica_iva="on", valor_administracion="2500000", area="4000",
                            descripcion="4.000 m2 con estantería", ventajas="2 muelles"))
        datos.update(oferta("74000000", "arriendo", indice=1, total=2, titulo="Opción 2",
                            aplica_iva="on", valor_administracion="2500000"))
        return datos

    def crear(self, datos):
        return self.client.post(reverse("inmueble_create"), datos)

    # --- formulario ---
    def test_formulario_tiene_ofertas_y_boton(self):
        resp = self.client.get(reverse("inmueble_create"))
        self.assertContains(resp, "Ofertas comerciales")
        self.assertContains(resp, "+ Agregar oferta")
        self.assertContains(resp, 'name="ofertas-TOTAL_FORMS"')
        self.assertContains(resp, 'name="ofertas-0-valor"')
        self.assertContains(resp, "ofertas-__prefix__-valor")  # plantilla para el botón
        self.assertNotContains(resp, 'name="valor_transaccion"')

    def test_registrar_con_una_oferta(self):
        resp = self.crear({**self.base(), **oferta("450000000")})
        inm = Inmueble.objects.get()
        self.assertRedirects(resp, reverse("inmueble_detail", args=[inm.pk]))
        self.assertEqual(inm.ofertas.count(), 1)
        self.assertEqual(inm.valor_transaccion, 450000000)

    def test_registrar_con_dos_ofertas(self):
        self.crear(self.dos_ofertas())
        inm = Inmueble.objects.get()
        self.assertEqual([o.titulo for o in inm.ofertas.all()], ["Opción 1", "Opción 2"])
        self.assertEqual(inm.valor_transaccion, 157500000)  # valor principal = primera oferta
        self.assertEqual(inm.valor_administracion, 2500000)

    def test_oferta_obligatoria_vacia(self):
        resp = self.crear({**self.base(), **oferta("")})
        self.assertEqual(Inmueble.objects.count(), 0)
        self.assertContains(resp, "Este campo es obligatorio", status_code=200)

    def test_sin_ninguna_oferta(self):
        datos = self.base()
        datos.update({"ofertas-TOTAL_FORMS": "0", "ofertas-INITIAL_FORMS": "0",
                      "ofertas-MIN_NUM_FORMS": "1", "ofertas-MAX_NUM_FORMS": "1000"})
        resp = self.crear(datos)
        self.assertEqual(Inmueble.objects.count(), 0)
        self.assertContains(resp, "Registra al menos una oferta comercial.")

    def test_valor_cero_se_rechaza(self):
        resp = self.crear({**self.base(), **oferta("0")})
        self.assertEqual(Inmueble.objects.count(), 0)
        self.assertContains(resp, "El valor debe ser mayor que cero.")

    def test_oferta_quitada_con_el_boton_no_se_guarda(self):
        datos = self.dos_ofertas()
        datos["ofertas-1-DELETE"] = "on"
        self.crear(datos)
        self.assertEqual(Inmueble.objects.get().ofertas.count(), 1)

    # --- edición ---
    def datos_edicion(self, inm, **cambios):
        datos = self.base()
        ofertas = list(inm.ofertas.all())
        datos.update({"ofertas-TOTAL_FORMS": str(len(ofertas)), "ofertas-INITIAL_FORMS": str(len(ofertas)),
                      "ofertas-MIN_NUM_FORMS": "1", "ofertas-MAX_NUM_FORMS": "1000"})
        for i, o in enumerate(ofertas):
            datos.update({f"ofertas-{i}-id": str(o.pk), f"ofertas-{i}-modalidad": o.modalidad,
                          f"ofertas-{i}-valor": str(o.valor)})
        datos.update(cambios)
        return datos

    def test_editar_valor_de_la_primera_oferta_actualiza_el_inmueble(self):
        self.crear(self.dos_ofertas())
        inm = Inmueble.objects.get()
        self.client.post(reverse("inmueble_update", args=[inm.pk]),
                         self.datos_edicion(inm, **{"ofertas-0-valor": "160000000"}))
        inm.refresh_from_db()
        self.assertEqual(inm.valor_transaccion, 160000000)

    def test_eliminar_una_oferta_al_editar(self):
        self.crear(self.dos_ofertas())
        inm = Inmueble.objects.get()
        self.client.post(reverse("inmueble_update", args=[inm.pk]),
                         self.datos_edicion(inm, **{"ofertas-1-DELETE": "on"}))
        self.assertEqual(inm.ofertas.count(), 1)

    def test_no_se_pueden_eliminar_todas(self):
        self.crear(self.dos_ofertas())
        inm = Inmueble.objects.get()
        resp = self.client.post(reverse("inmueble_update", args=[inm.pk]),
                                self.datos_edicion(inm, **{"ofertas-0-DELETE": "on", "ofertas-1-DELETE": "on"}))
        self.assertContains(resp, "Registra al menos una oferta comercial.")
        self.assertEqual(inm.ofertas.count(), 2)

    def test_editar_inmueble_antiguo_sin_ofertas_obliga_a_crear_una(self):
        inm = Inmueble.objects.create(propietario=self.propietario, ciudad="Cali", tipo_inmueble="casa",
                                      direccion="Antiguo", valor_transaccion=100)
        resp = self.client.get(reverse("inmueble_update", args=[inm.pk]))
        self.assertContains(resp, 'name="ofertas-0-valor"')  # aparece un formulario de oferta vacío

    # --- detalle y listado ---
    def test_detalle_muestra_ofertas_con_iva(self):
        self.crear(self.dos_ofertas())
        inm = Inmueble.objects.get()
        resp = self.client.get(reverse("inmueble_detail", args=[inm.pk]))
        self.assertContains(resp, "Ofertas comerciales (2)")
        self.assertContains(resp, "Canon mensual")
        self.assertContains(resp, "$ 157.500.000")
        self.assertContains(resp, "$ 29.925.000")   # IVA 19 % de 157.500.000
        self.assertContains(resp, "$ 14.060.000")   # IVA 19 % de 74.000.000 (igual a la presentación)
        self.assertContains(resp, "4.000 m²")

    def test_listado_indica_varias_ofertas(self):
        self.crear(self.dos_ofertas())
        self.assertContains(self.client.get(reverse("inmueble_list")), "2 ofertas")

    # --- búsqueda ---
    def test_buscar_por_modalidad_y_precio_de_cualquier_oferta(self):
        self.crear(self.dos_ofertas())
        lista = reverse("inmueble_list")
        self.assertEqual(len(self.client.get(lista, {"modalidad": "arriendo"}).context["inmuebles"]), 1)
        self.assertEqual(len(self.client.get(lista, {"modalidad": "venta"}).context["inmuebles"]), 0)
        # solo la opción 2 (74 millones) cae en este rango
        resp = self.client.get(lista, {"precio_min": "70.000.000", "precio_max": "80.000.000"})
        self.assertEqual(len(resp.context["inmuebles"]), 1)

    def test_la_misma_oferta_debe_cumplir_modalidad_y_precio(self):
        self.crear({**self.base(), **oferta("74000000", "venta", total=2),
                    "ofertas-1-modalidad": "arriendo", "ofertas-1-valor": "5000000"})
        resp = self.client.get(reverse("inmueble_list"), {"modalidad": "arriendo", "precio_min": "70000000"})
        self.assertEqual(len(resp.context["inmuebles"]), 0)

    # --- ficha PDF ---
    def html_ficha(self, inm):
        from django.template.loader import render_to_string
        from . import ficha
        ctx = ficha.contexto_ficha(inm)
        ctx.update({"foto_principal": None, "filas_miniaturas": []})
        return render_to_string("inmuebles/ficha_pdf.html", ctx)

    def test_ficha_con_varias_ofertas(self):
        self.crear(self.dos_ofertas())
        html = self.html_ficha(Inmueble.objects.get())
        self.assertNotIn("Desde:", html)  # solo el precio más bajo, sin «Desde»
        self.assertIn("$ 74.000.000", html)
        self.assertNotIn("opciones disponibles", html)
        self.assertIn("Ofertas comerciales", html)
        self.assertIn("Opción 1 (Arriendo)", html)
        self.assertIn("Ventajas destacadas", html)
        self.assertIn("4.000 m2", html)
        self.assertIn("$ 29.925.000", html)

    def test_ficha_con_una_oferta(self):
        self.crear({**self.base(), **oferta("450000000", "venta")})
        html = self.html_ficha(Inmueble.objects.get())
        self.assertIn("Precio de venta:", html)
        self.assertIn("Oferta comercial", html)
        self.assertNotIn("IVA 19 %", html)

    def test_ficha_pdf_se_genera_con_ofertas(self):
        self.crear(self.dos_ofertas())
        inm = Inmueble.objects.get()
        resp = self.client.get(reverse("inmueble_ficha_pdf", args=[inm.pk]))
        self.assertTrue(resp.content.startswith(b"%PDF"))

    # --- campos de bodega ---
    def test_campos_de_bodega_en_formulario_detalle_y_ficha(self):
        from .forms import InmuebleForm
        seccion = {s["titulo"]: s for s in InmuebleForm().secciones()}["Datos de bodega y local"]
        nombres = [c.name for c in seccion["campos"]]
        for campo in ["area_libre", "area_administrativa", "capacidad_piso", "muelles", "entradas_nivel"]:
            self.assertIn(campo, nombres)
        self.crear({**self.base(area_libre="8000", area_administrativa="800", capacidad_piso="8",
                                muelles="16", entradas_nivel="2", kva="50", altura="11"),
                    **oferta("205000000", "arriendo")})
        inm = Inmueble.objects.get()
        self.assertEqual(inm.muelles, 16)
        detalle = self.client.get(reverse("inmueble_detail", args=[inm.pk]))
        self.assertContains(detalle, "Capacidad de piso (ton/m²)")
        self.assertContains(detalle, "8.000")
        html = self.html_ficha(inm)
        self.assertIn("Muelles", html)
        self.assertIn("Entradas a nivel", html)
        self.assertIn("Capacidad de piso (ton/m2)", html)

    def test_valores_internos_no_estan_en_la_ficha(self):
        from .forms import InmuebleForm
        seccion = {s["titulo"]: s for s in InmuebleForm().secciones()}["Valores internos"]
        self.assertEqual([c.name for c in seccion["campos"]], ["margen_negociacion", "impuesto_predial"])


class MigracionOfertasTests(TestCase):
    def test_crea_oferta_inicial_con_el_valor_existente(self):
        import importlib
        from django.apps import apps
        modulo = [m for m in __import__("inmuebles.migrations", fromlist=["*"]).__path__]
        import pkgutil
        nombre = next(n for _, n, _ in pkgutil.iter_modules(modulo) if n.endswith("ofertas_y_datos_bodega"))
        migracion = importlib.import_module(f"inmuebles.migrations.{nombre}")
        p = Propietario.objects.create(nombre_completo="M", numero_identificacion="1", numero_contacto="1")
        arrendado = Inmueble.objects.create(propietario=p, ciudad="C", tipo_inmueble="bodega", direccion="A",
                                            valor_transaccion=205000000, valor_administracion=5000000,
                                            estado="arrendado")  # valor anterior a la migración 0008
        vendible = Inmueble.objects.create(propietario=p, ciudad="C", tipo_inmueble="casa", direccion="B",
                                           valor_transaccion=450000000)
        migracion.crear_oferta_inicial(apps, None)
        migracion.crear_oferta_inicial(apps, None)  # ejecutarla dos veces no duplica
        o1 = arrendado.ofertas.get()
        self.assertEqual((o1.modalidad, o1.valor, o1.valor_administracion, o1.titulo),
                         ("arriendo", 205000000, 5000000, "Oferta 1"))
        self.assertEqual(vendible.ofertas.get().modalidad, "venta")


# ============================ COMPARTIR FICHA ============================

class CompartirFichaTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user("comp", password="clave-segura-123")
        self.client.force_login(self.usuario)
        p = Propietario.objects.create(nombre_completo="P", numero_identificacion="71", numero_contacto="1")
        self.inmueble = Inmueble.objects.create(
            propietario=p, ciudad="Bogotá", barrio="Cedritos", tipo_inmueble="apartamento",
            direccion="Calle 140", valor_transaccion=100,
        )

    def test_boton_compartir_en_el_detalle(self):
        resp = self.client.get(reverse("inmueble_detail", args=[self.inmueble.pk]))
        self.assertContains(resp, 'id="compartir-ficha"')
        self.assertContains(resp, f'data-url="{reverse("inmueble_ficha_pdf", args=[self.inmueble.pk])}"')
        self.assertContains(resp, f'data-nombre="ficha_apartamento_cedritos_{self.inmueble.pk}.pdf"')
        self.assertContains(resp, 'id="mensaje-ficha"')
        self.assertContains(resp, "navigator.share")
        self.assertContains(resp, "Descargar ficha")  # alternativa manual siempre disponible

    def test_mensaje_para_compartir(self):
        from . import ficha
        mensaje = ficha.mensaje_compartir(self.inmueble)
        self.assertIn("la ficha del apartamento en Cedritos, Bogotá", mensaje)
        self.inmueble.tipo_inmueble = "bodega"
        self.assertIn("la ficha de la bodega en", ficha.mensaje_compartir(self.inmueble))
        self.inmueble.tipo_inmueble = "otro"
        self.assertIn("la ficha del inmueble en", ficha.mensaje_compartir(self.inmueble))
        self.inmueble.tipo_inmueble = "apartamento"
        self.assertIn("OP Agente Inmobiliario", mensaje)
        self.assertIn(ficha.EMPRESA["telefono"], mensaje)

    def test_nombre_del_archivo_coincide_con_la_descarga(self):
        from . import ficha
        resp = self.client.get(reverse("inmueble_ficha_pdf", args=[self.inmueble.pk]))
        self.assertIn(ficha.nombre_archivo(self.inmueble), resp["Content-Disposition"])


# ======================= PREPARACIÓN PARA PRODUCCIÓN =======================

@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class ArchivosProtegidosTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user("arch", password="clave-segura-123")
        p = Propietario.objects.create(nombre_completo="P", numero_identificacion="81", numero_contacto="1")
        self.inmueble = Inmueble.objects.create(
            propietario=p, ciudad="Cali", tipo_inmueble="casa", direccion="Calle 8", valor_transaccion=100,
        )
        self.doc = Documento.objects.create(
            inmueble=self.inmueble, tipo_documento="escritura", archivo=pdf_de_prueba("escritura.pdf"),
        )

    def test_sin_sesion_no_se_puede_abrir(self):
        resp = self.client.get(self.doc.archivo.url)
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/accounts/login/", resp.url)

    def test_con_sesion_se_abre(self):
        self.client.force_login(self.usuario)
        resp = self.client.get(self.doc.archivo.url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertEqual(b"".join(resp.streaming_content), b"%PDF-1.4 prueba")

    def test_no_permite_salir_de_la_carpeta_media(self):
        self.client.force_login(self.usuario)
        for ruta in ["/media/../manage.py", "/media/%2e%2e/manage.py", "/media/inmuebles/../../manage.py"]:
            self.assertEqual(self.client.get(ruta).status_code, 404, ruta)

    def test_archivo_inexistente(self):
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get("/media/inmuebles/no_existe.pdf").status_code, 404)


@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class ReduccionFotosTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user("red", password="clave-segura-123")
        self.client.force_login(self.usuario)
        p = Propietario.objects.create(nombre_completo="P", numero_identificacion="82", numero_contacto="1")
        self.inmueble = Inmueble.objects.create(
            propietario=p, ciudad="Cali", tipo_inmueble="casa", direccion="Calle 9", valor_transaccion=100,
        )

    def subir(self, img, nombre, formato_img):
        memoria = io.BytesIO()
        img.save(memoria, formato_img)
        archivo = SimpleUploadedFile(nombre, memoria.getvalue(), content_type="image/" + formato_img.lower())
        self.client.post(reverse("foto_subir", args=[self.inmueble.pk]), {"archivos": [archivo]})
        return self.inmueble.fotografias.latest("id")

    def test_foto_grande_se_reduce_a_1920(self):
        # tamaño típico de una foto de celular (12 megapíxeles)
        img = Image.linear_gradient("L").resize((4000, 3000)).convert("RGB")
        foto = self.subir(img, "celular.jpg", "JPEG")
        with Image.open(foto.archivo.path) as guardada:
            self.assertEqual(guardada.size, (1920, 1440))
            self.assertEqual(guardada.format, "JPEG")
        self.assertTrue(foto.archivo.name.endswith(".jpg"))

    def test_foto_pequena_no_se_agranda(self):
        foto = self.subir(Image.new("RGB", (800, 600), "blue"), "chica.jpg", "JPEG")
        with Image.open(foto.archivo.path) as guardada:
            self.assertEqual(guardada.size, (800, 600))

    def test_respeta_la_orientacion_del_celular(self):
        img = Image.new("RGB", (400, 300), "green")
        exif = Image.Exif()
        exif[0x0112] = 6  # la cámara indica "rotar 90°"
        memoria = io.BytesIO()
        img.save(memoria, "JPEG", exif=exif)
        archivo = SimpleUploadedFile("vertical.jpg", memoria.getvalue(), content_type="image/jpeg")
        self.client.post(reverse("foto_subir", args=[self.inmueble.pk]), {"archivos": [archivo]})
        with Image.open(self.inmueble.fotografias.latest("id").archivo.path) as guardada:
            self.assertEqual(guardada.size, (300, 400))

    def test_png_con_transparencia(self):
        foto = self.subir(Image.new("RGBA", (100, 100), (255, 0, 0, 0)), "logo.png", "PNG")
        with Image.open(foto.archivo.path) as guardada:
            self.assertEqual(guardada.getpixel((50, 50)), (255, 255, 255))  # fondo blanco


# ============================== ELIMINAR ==============================

@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class EliminarTests(TestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user("borra", password="clave-segura-123")
        self.client.force_login(self.usuario)
        self.p = Propietario.objects.create(nombre_completo="Rosa Díaz", numero_identificacion="900", numero_contacto="1")

    def inmueble(self, direccion="Calle 1"):
        return Inmueble.objects.create(propietario=self.p, ciudad="Cali", tipo_inmueble="casa",
                                       direccion=direccion, valor_transaccion=100)

    def test_propietario_sin_inmuebles(self):
        resp = self.client.get(reverse("propietario_delete", args=[self.p.pk]))
        self.assertContains(resp, "Rosa Díaz")
        self.assertNotContains(resp, "confirmar_inmuebles")
        resp = self.client.post(reverse("propietario_delete", args=[self.p.pk]))
        self.assertRedirects(resp, reverse("propietario_list"))
        self.assertFalse(Propietario.objects.exists())

    def test_propietario_con_inmuebles_pide_confirmacion(self):
        self.inmueble("Calle 1"); self.inmueble("Calle 2")
        resp = self.client.get(reverse("propietario_delete", args=[self.p.pk]))
        self.assertContains(resp, "tiene 2 inmuebles")
        self.assertContains(resp, "Calle 1")
        resp = self.client.post(reverse("propietario_delete", args=[self.p.pk]))  # sin marcar la casilla
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Marca la casilla")
        self.assertEqual(Propietario.objects.count(), 1)
        self.assertEqual(Inmueble.objects.count(), 2)

    def test_propietario_con_inmuebles_confirmado_borra_todo_y_archivos(self):
        inm = self.inmueble()
        foto = Fotografia.objects.create(inmueble=inm, archivo=imagen_de_prueba())
        doc = Documento.objects.create(inmueble=inm, tipo_documento="escritura", archivo=pdf_de_prueba())
        rutas = [foto.archivo.path, doc.archivo.path]
        resp = self.client.post(reverse("propietario_delete", args=[self.p.pk]), {"confirmar_inmuebles": "1"})
        self.assertRedirects(resp, reverse("propietario_list"))
        self.assertFalse(Propietario.objects.exists())
        self.assertFalse(Inmueble.objects.exists())
        for ruta in rutas:
            self.assertFalse(os.path.exists(ruta))

    def test_no_afecta_a_otros_propietarios(self):
        otro = Propietario.objects.create(nombre_completo="Otro", numero_identificacion="901", numero_contacto="1")
        Inmueble.objects.create(propietario=otro, ciudad="Cali", tipo_inmueble="casa", direccion="X", valor_transaccion=1)
        self.client.post(reverse("propietario_delete", args=[self.p.pk]))
        self.assertTrue(Propietario.objects.filter(pk=otro.pk).exists())
        self.assertEqual(Inmueble.objects.count(), 1)

    def test_botones_eliminar_visibles(self):
        inm = self.inmueble()
        self.assertContains(self.client.get(reverse("propietario_list")), reverse("propietario_delete", args=[self.p.pk]))
        self.assertContains(self.client.get(reverse("propietario_update", args=[self.p.pk])), "Eliminar propietario")
        self.assertNotContains(self.client.get(reverse("propietario_create")), "Eliminar propietario")
        self.assertContains(self.client.get(reverse("inmueble_list")), reverse("inmueble_delete", args=[inm.pk]))
        self.assertContains(self.client.get(reverse("inmueble_update", args=[inm.pk])), "Eliminar inmueble")
        self.assertNotContains(self.client.get(reverse("inmueble_create")), "Eliminar inmueble")

    def test_requiere_login(self):
        self.client.logout()
        resp = self.client.post(reverse("propietario_delete", args=[self.p.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(Propietario.objects.exists())


# ========================= PANEL DE ADMINISTRACIÓN =========================

class PanelAdministracionTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_superuser("jefe", "j@x.co", "clave-segura-123")
        self.client.force_login(self.admin)
        self.p = Propietario.objects.create(nombre_completo="Ana", numero_identificacion="1", numero_contacto="1")

    def test_identidad_y_nombres_en_espanol(self):
        resp = self.client.get(reverse("admin:index"))
        self.assertContains(resp, "Panel de administración")
        self.assertContains(resp, "Gestión inmobiliaria")
        for texto in ["Pólizas", "Fotografías", "Documentos legales", "Ofertas comerciales", "Propietarios"]:
            self.assertContains(resp, texto)
        self.assertContains(resp, "inmuebles/logo_op.png")
        self.assertNotContains(resp, "Grupos")

    def test_todas_las_listas_abren(self):
        for modelo in ["propietario", "inmueble", "poliza", "ofertacomercial", "documento", "fotografia"]:
            resp = self.client.get(reverse(f"admin:inmuebles_{modelo}_changelist"))
            self.assertEqual(resp.status_code, 200, modelo)
            self.assertNotContains(resp, "Select an option")

    def test_crear_inmueble_desde_el_panel_toma_el_valor_de_la_oferta(self):
        datos = {
            "propietario": self.p.pk, "ciudad": "Cali", "tipo_inmueble": "casa", "estado": "venta",
            "direccion": "Desde el panel", "habitaciones": 0, "banos": 0, "garajes": 0, "depositos": 0,
            "ofertas-TOTAL_FORMS": "1", "ofertas-INITIAL_FORMS": "0", "ofertas-MIN_NUM_FORMS": "1", "ofertas-MAX_NUM_FORMS": "1000",
            "ofertas-0-modalidad": "venta", "ofertas-0-valor": "450000000",
        }
        for pref in ["fotografias", "documentos", "polizas"]:
            datos.update({f"{pref}-TOTAL_FORMS": "0", f"{pref}-INITIAL_FORMS": "0",
                          f"{pref}-MIN_NUM_FORMS": "0", f"{pref}-MAX_NUM_FORMS": "1000"})
        resp = self.client.post(reverse("admin:inmuebles_inmueble_add"), datos)
        self.assertEqual(resp.status_code, 302, resp.content[:3000])
        inm = Inmueble.objects.get(direccion="Desde el panel")
        self.assertEqual(inm.valor_transaccion, 450000000)
        self.assertEqual(inm.ofertas.count(), 1)


class BotonVolverAlSistemaTests(TestCase):
    def test_boton_en_el_panel(self):
        admin = get_user_model().objects.create_superuser("jefe2", "j2@x.co", "clave-segura-123")
        self.client.force_login(admin)
        for url in [reverse("admin:index"), reverse("admin:inmuebles_inmueble_changelist")]:
            resp = self.client.get(url)
            self.assertContains(resp, "Ir al sistema OP")
            self.assertContains(resp, f'href="{reverse("inmueble_list")}"')

    def test_no_aparece_en_el_ingreso_del_panel(self):
        self.assertNotContains(self.client.get(reverse("admin:login")), "Ir al sistema OP")


class RendimientoListadosTests(TestCase):
    """Las consultas SQL de los listados no deben crecer con el número de filas (evita el problema N+1)."""

    @classmethod
    def setUpTestData(cls):
        cls.usuario = get_user_model().objects.create_user("rendimiento", password="clave-segura-123")

    def setUp(self):
        self.client.force_login(self.usuario)

    def _crear_propietarios(self, cantidad, inicio):
        for i in range(inicio, inicio + cantidad):
            p = Propietario.objects.create(nombre_completo=f"Propietario {i}", numero_identificacion=str(9000 + i))
            Inmueble.objects.create(propietario=p, ciudad="Bogotá", tipo_inmueble="casa", direccion=f"Calle {i}",
                                    valor_transaccion=300000000)

    def _consultas(self, url):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as ctx:
            resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        return len(ctx.captured_queries), resp

    def test_listado_propietarios_consultas_constantes(self):
        self._crear_propietarios(2, 0)
        pocas, _ = self._consultas(reverse("propietario_list"))
        self._crear_propietarios(15, 2)
        muchas, resp = self._consultas(reverse("propietario_list"))
        self.assertEqual(pocas, muchas)
        self.assertEqual(resp.context["propietarios"][0].num_inmuebles, 1)

    def test_listado_inmuebles_consultas_constantes(self):
        self._crear_propietarios(2, 0)
        pocas, _ = self._consultas(reverse("inmueble_list"))
        self._crear_propietarios(12, 2)
        muchas, _ = self._consultas(reverse("inmueble_list"))
        self.assertEqual(pocas, muchas)


# ---------------------- ACT17: pólizas independientes, contratos y avisos ----------------------

from . import formato as formato_act17
from .models import Contrato, Poliza


@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class PolizaIndependienteTests(TestCase):
    """La empresa puede registrar pólizas sin inmueble, identificadas por el tomador."""

    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user("polind", password="clave-segura-123"))
        self.vence = (timezone.localdate() + timedelta(days=200)).isoformat()

    def test_registrar_poliza_sin_inmueble(self):
        resp = self.client.post(reverse("poliza_create_independiente"), {
            "tomador": "Carlos Pérez", "nombre_poliza": "Arrendamiento", "valor": "500000",
            "fecha_vencimiento": self.vence, "archivos": pdf_de_prueba("poliza.pdf"),
        })
        self.assertRedirects(resp, reverse("poliza_alertas") + "?todas=1")
        poliza = Poliza.objects.get()
        self.assertIsNone(poliza.inmueble)
        self.assertEqual(poliza.tomador, "Carlos Pérez")
        self.assertEqual(poliza.archivos.count(), 1)

    def test_sin_inmueble_exige_tomador(self):
        resp = self.client.post(reverse("poliza_create_independiente"), {
            "nombre_poliza": "Arrendamiento", "valor": "500000", "fecha_vencimiento": self.vence,
        })
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Escribe el tomador o asegurado")
        self.assertFalse(Poliza.objects.exists())

    def test_poliza_independiente_se_puede_asociar_a_un_inmueble(self):
        poliza = Poliza.objects.create(tomador="Ana", nombre_poliza="Hogar", valor=1, fecha_vencimiento=timezone.localdate())
        propietario = Propietario.objects.create(nombre_completo="P", numero_identificacion="71", numero_contacto="1")
        inmueble = Inmueble.objects.create(propietario=propietario, ciudad="Chía", tipo_inmueble="casa",
                                           direccion="Calle 9", valor_transaccion=1)
        resp = self.client.post(reverse("poliza_update", args=[poliza.pk]), {
            "inmueble": inmueble.pk, "tomador": "Ana", "nombre_poliza": "Hogar", "valor": "1",
            "fecha_vencimiento": self.vence,
        })
        self.assertRedirects(resp, reverse("inmueble_detail", args=[inmueble.pk]))
        poliza.refresh_from_db()
        self.assertEqual(poliza.inmueble, inmueble)

    def test_listado_muestra_la_poliza_independiente_con_acciones(self):
        poliza = Poliza.objects.create(tomador="Luisa Gómez", nombre_poliza="SURA", valor=1,
                                       fecha_vencimiento=timezone.localdate() + timedelta(days=5))
        resp = self.client.get(reverse("poliza_alertas"))
        self.assertContains(resp, "Luisa Gómez")
        self.assertContains(resp, "Póliza independiente")
        self.assertContains(resp, reverse("poliza_update", args=[poliza.pk]))

    def test_eliminar_poliza_independiente_vuelve_al_listado(self):
        poliza = Poliza.objects.create(tomador="X", nombre_poliza="Y", valor=1, fecha_vencimiento=timezone.localdate())
        resp = self.client.post(reverse("poliza_delete", args=[poliza.pk]))
        self.assertRedirects(resp, reverse("poliza_alertas") + "?todas=1")
        self.assertFalse(Poliza.objects.exists())


@override_settings(MEDIA_ROOT=MEDIA_TEMPORAL)
class ContratoTests(TestCase):
    """Sección de contratos: con o sin inmueble y aviso 90 días antes del vencimiento."""

    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user("contr", password="clave-segura-123"))
        propietario = Propietario.objects.create(nombre_completo="P", numero_identificacion="72", numero_contacto="1")
        self.inmueble = Inmueble.objects.create(propietario=propietario, ciudad="Funza", tipo_inmueble="bodega",
                                                direccion="Calle 1", valor_transaccion=1)
        self.hoy = timezone.localdate()

    def test_registrar_contrato_independiente_con_documento(self):
        resp = self.client.post(reverse("contrato_create"), {
            "nombre": "Arrendamiento local", "fecha_vencimiento": (self.hoy + timedelta(days=400)).isoformat(),
            "archivos": [pdf_de_prueba("contrato.pdf"), pdf_de_prueba("otrosi.pdf")],
        })
        self.assertRedirects(resp, reverse("contrato_list"))
        contrato = Contrato.objects.get()
        self.assertIsNone(contrato.inmueble)
        self.assertEqual(contrato.archivos.count(), 2)
        self.assertTrue(all(a.archivo.name.startswith("contratos/") for a in contrato.archivos.all()))

    def test_registrar_contrato_de_un_inmueble_y_verlo_en_su_detalle(self):
        resp = self.client.get(reverse("contrato_create") + f"?inmueble={self.inmueble.pk}")
        self.assertEqual(resp.context["form"].initial["inmueble"], str(self.inmueble.pk))
        self.client.post(reverse("contrato_create"), {
            "nombre": "Consignación bodega", "fecha_vencimiento": (self.hoy + timedelta(days=60)).isoformat(),
            "inmueble": self.inmueble.pk,
        })
        detalle = self.client.get(reverse("inmueble_detail", args=[self.inmueble.pk]))
        self.assertContains(detalle, "Consignación bodega")
        self.assertContains(detalle, "Vence en 60 días")

    def test_rechaza_documento_no_permitido(self):
        resp = self.client.post(reverse("contrato_create"), {
            "nombre": "X", "fecha_vencimiento": self.hoy.isoformat(),
            "archivos": pdf_de_prueba("virus.exe", b"MZ"),
        })
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Contrato.objects.exists())
        self.assertContains(resp, "no es un formato permitido")

    def test_editar_y_eliminar_contrato_borra_el_archivo(self):
        self.client.post(reverse("contrato_create"), {
            "nombre": "A", "fecha_vencimiento": self.hoy.isoformat(), "archivos": pdf_de_prueba("a.pdf"),
        })
        contrato = Contrato.objects.get()
        primero = contrato.archivos.get()
        self.client.post(reverse("contrato_update", args=[contrato.pk]), {
            "nombre": "A renovado", "fecha_vencimiento": (self.hoy + timedelta(days=365)).isoformat(),
            "archivos": pdf_de_prueba("b.pdf"), "quitar_archivo": [str(primero.pk)],
        })
        contrato.refresh_from_db()
        self.assertEqual(contrato.nombre, "A renovado")
        import os
        self.assertFalse(os.path.exists(primero.archivo.path))
        segundo = contrato.archivos.get()
        self.assertTrue(segundo.archivo.name.endswith(".pdf"))
        self.client.post(reverse("contrato_delete", args=[contrato.pk]))
        self.assertFalse(Contrato.objects.exists())
        self.assertFalse(os.path.exists(segundo.archivo.path))

    def test_aviso_de_contratos_90_dias_y_de_polizas_30_dias(self):
        self.assertEqual(formato_act17.estado_contrato(self.hoy + timedelta(days=90), self.hoy)[0], "por_vencer")
        self.assertEqual(formato_act17.estado_contrato(self.hoy + timedelta(days=91), self.hoy)[0], "vigente")
        self.assertEqual(formato_act17.estado_poliza(self.hoy + timedelta(days=30), self.hoy)[0], "por_vencer")
        self.assertEqual(formato_act17.estado_poliza(self.hoy + timedelta(days=31), self.hoy)[0], "vigente")
        self.assertEqual(formato_act17.estado_contrato(self.hoy - timedelta(days=1), self.hoy)[2], "Vencido hace 1 día")
        self.assertEqual(formato_act17.estado_poliza(self.hoy - timedelta(days=1), self.hoy)[2], "Vencida hace 1 día")

    def test_filtro_solo_alertas_y_busqueda(self):
        Contrato.objects.create(nombre="Próximo", fecha_vencimiento=self.hoy + timedelta(days=80))
        Contrato.objects.create(nombre="Lejano", fecha_vencimiento=self.hoy + timedelta(days=300))
        nombres = lambda resp: [c.nombre for c in resp.context["contratos"]]  # la campana también lista «Próximo»
        self.assertEqual(nombres(self.client.get(reverse("contrato_list") + "?alertas=1")), ["Próximo"])
        self.assertEqual(nombres(self.client.get(reverse("contrato_list") + "?q=lejano")), ["Lejano"])

    def test_campana_lista_los_vencimientos_mas_urgentes_primero(self):
        Contrato.objects.create(nombre="Contrato urgente", fecha_vencimiento=self.hoy + timedelta(days=80))
        Poliza.objects.create(tomador="T", nombre_poliza="Póliza vencida", valor=1, fecha_vencimiento=self.hoy - timedelta(days=2))
        Poliza.objects.create(tomador="T", nombre_poliza="Póliza lejana", valor=1, fecha_vencimiento=self.hoy + timedelta(days=100))
        resp = self.client.get(reverse("propietario_list"))  # la campana está en todas las pantallas
        avisos = resp.context["alertas_campana"]
        self.assertEqual([a["nombre"] for a in avisos], ["Póliza vencida", "Contrato urgente"])
        self.assertEqual(resp.context["alertas_total"], 2)
        self.assertEqual(resp.context["alertas_vencidas"], 1)
        self.assertContains(resp, 'id="campana-notificaciones"')
        self.assertContains(resp, "Vencida hace 2 días")
        self.assertContains(resp, "Vence en 80 días")
        self.assertNotContains(resp, "Póliza lejana")

    def test_campana_sin_vencimientos(self):
        resp = self.client.get(reverse("inmueble_list"))
        self.assertEqual(resp.context["alertas_total"], 0)
        self.assertContains(resp, "No hay pólizas ni contratos vencidos o por vencer.")

    def test_campana_muestra_maximo_ocho_y_avisa_cuantos_faltan(self):
        for i in range(10):
            Contrato.objects.create(nombre=f"C{i}", fecha_vencimiento=self.hoy + timedelta(days=i))
        resp = self.client.get(reverse("inmueble_list"))
        self.assertEqual(len(resp.context["alertas_campana"]), 8)
        self.assertEqual(resp.context["alertas_campana"][0]["nombre"], "C0")
        self.assertContains(resp, "Y 2 más.")

    def test_listado_de_inmuebles_muestra_aviso_de_contratos(self):
        Contrato.objects.create(nombre="C", fecha_vencimiento=self.hoy + timedelta(days=10))
        resp = self.client.get(reverse("inmueble_list"))
        self.assertContains(resp, "Hay 1 contrato vencido o próximo a vencer.")

    def test_contratos_exigen_sesion(self):
        self.client.logout()
        for nombre in ("contrato_list", "contrato_create"):
            resp = self.client.get(reverse(nombre))
            self.assertEqual(resp.status_code, 302)
            self.assertIn("/accounts/login/", resp.url)


# ------------- Ajustes de la empresa (29/11/2026): estado, tipos, PH, oficinas, parqueaderos -------------

class AjustesFichaInmuebleTests(TestCase):
    """Cambios pedidos por la empresa sobre la ficha del inmueble."""

    def setUp(self):
        self.client.force_login(get_user_model().objects.create_user("ajustes", password="clave-segura-123"))
        self.propietario = Propietario.objects.create(nombre_completo="Ana", numero_identificacion="81", numero_contacto="1")

    def datos(self, **extra):
        base = {"propietario": self.propietario.pk, "ciudad": "Funza", "tipo_inmueble": "casa", "estado": "venta",
                "direccion": "Calle 1", "habitaciones": 3, "banos": 1, "garajes": 1, "depositos": 0, **oferta("300000000")}
        base.update(extra)
        return base

    def registrar(self, **extra):
        return self.client.post(reverse("inmueble_create"), self.datos(**extra))

    def test_solo_tres_estados(self):
        self.assertEqual([c for c, _ in Inmueble.ESTADO_CHOICES], ["venta", "arriendo", "no_disponible"])

    def test_tipos_de_lote(self):
        tipos = [c for c, _ in Inmueble.TIPO_INMUEBLE_CHOICES]
        self.assertIn("lote_vacio", tipos)
        self.assertIn("lote_construccion", tipos)
        self.assertNotIn("lote", tipos)

    def test_bodega_registra_oficinas_en_lugar_de_habitaciones(self):
        self.registrar(tipo_inmueble="bodega", habitaciones=4, oficinas=3)
        inm = Inmueble.objects.get()
        self.assertEqual((inm.habitaciones, inm.oficinas), (0, 3))
        detalle = self.client.get(reverse("inmueble_detail", args=[inm.pk]))
        etiquetas = [e for e, _ in detalle.context["campos"]]
        self.assertIn("Oficinas", etiquetas)
        self.assertNotIn("Habitaciones", etiquetas)
        self.assertContains(self.client.get(reverse("inmueble_list")), "3 ofic.")

    def test_lote_no_lleva_habitaciones_ni_oficinas(self):
        self.registrar(tipo_inmueble="lote_vacio", habitaciones=2, oficinas=1)
        inm = Inmueble.objects.get()
        self.assertEqual((inm.habitaciones, inm.oficinas), (0, None))
        self.assertEqual(inm.espacios, "—")
        etiquetas = [e for e, _ in self.client.get(reverse("inmueble_detail", args=[inm.pk])).context["campos"]]
        self.assertNotIn("Habitaciones", etiquetas)
        self.assertNotIn("Oficinas", etiquetas)

    def test_casa_no_guarda_oficinas(self):
        self.registrar(tipo_inmueble="casa", habitaciones=3, oficinas=2)
        inm = Inmueble.objects.get()
        self.assertEqual((inm.habitaciones, inm.oficinas), (3, None))

    def test_ph_exige_nombre(self):
        resp = self.registrar(propiedad_horizontal="on")
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, "Escribe el nombre de la propiedad horizontal.")
        self.assertFalse(Inmueble.objects.exists())

    def test_ph_con_nombre_se_guarda_y_se_muestra(self):
        self.registrar(propiedad_horizontal="on", nombre_conjunto="Conjunto Los Pinos", ascensores="on")
        inm = Inmueble.objects.get()
        self.assertTrue(inm.propiedad_horizontal)
        campos = dict(self.client.get(reverse("inmueble_detail", args=[inm.pk])).context["campos"])
        self.assertEqual(campos["Propiedad horizontal (PH)"], "Conjunto Los Pinos")
        self.assertEqual(campos["Ascensores"], "Sí")

    def test_sin_ph_no_va_nombre_ni_zonas_comunes(self):
        self.registrar(nombre_conjunto="No debería guardarse", club_house="on", total_unidades="40")
        inm = Inmueble.objects.get()
        self.assertFalse(inm.propiedad_horizontal)
        self.assertIsNone(inm.nombre_conjunto)
        self.assertFalse(inm.club_house)
        self.assertIsNone(inm.total_unidades)
        etiquetas = [e for e, _ in self.client.get(reverse("inmueble_detail", args=[inm.pk])).context["campos"]]
        self.assertNotIn("Propiedad horizontal (PH)", etiquetas)
        self.assertNotIn("Total de unidades", etiquetas)

    def test_bodega_sin_ph_conserva_ascensores(self):
        from . import ficha
        self.registrar(tipo_inmueble="bodega", oficinas=2, ascensores="on")
        inm = Inmueble.objects.get()
        self.assertFalse(inm.propiedad_horizontal)
        self.assertTrue(inm.ascensores)
        campos = dict(self.client.get(reverse("inmueble_detail", args=[inm.pk])).context["campos"])
        self.assertEqual(campos["Ascensores"], "Sí")
        filas = {e: v for s in ficha.contexto_ficha(inm)["secciones"] for e, v in s["filas"]}
        self.assertEqual(filas["Ascensores"], "Sí")

    def test_lote_no_lleva_ascensores(self):
        self.registrar(tipo_inmueble="lote_construccion", ascensores="on")
        self.assertFalse(Inmueble.objects.get().ascensores)

    def test_garaje_ahora_se_llama_parqueadero(self):
        resp = self.client.get(reverse("inmueble_create"))
        self.assertContains(resp, "Parqueaderos")
        self.assertNotContains(resp, "Garajes")

    def test_registrar_propietario_nuevo_desde_el_inmueble(self):
        datos = self.datos(propietario="", crear_propietario="1", **{
            "nuevo-nombre_completo": "Carlos Díaz", "nuevo-numero_identificacion": "1012345678",
            "nuevo-numero_contacto": "3001234567", "nuevo-correo": "carlos@ejemplo.com"})
        resp = self.client.post(reverse("inmueble_create"), datos, follow=True)
        nuevo = Propietario.objects.get(numero_identificacion="1012345678")
        self.assertEqual(Inmueble.objects.get().propietario, nuevo)
        self.assertContains(resp, "También se registró el propietario Carlos Díaz.")
        self.assertContains(self.client.get(reverse("propietario_list")), "Carlos Díaz")

    def test_propietario_nuevo_repetido_no_guarda_nada(self):
        datos = self.datos(propietario="", crear_propietario="1", **{
            "nuevo-nombre_completo": "Repetido", "nuevo-numero_identificacion": "81", "nuevo-numero_contacto": "1"})
        resp = self.client.post(reverse("inmueble_create"), datos)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(Inmueble.objects.exists())
        self.assertEqual(Propietario.objects.count(), 1)

    def test_sin_propietario_ni_propietario_nuevo_pide_elegirlo(self):
        resp = self.client.post(reverse("inmueble_create"), self.datos(propietario=""))
        self.assertContains(resp, "Elige el propietario o marca «Registrar un propietario nuevo».")
        self.assertFalse(Inmueble.objects.exists())

    def test_migracion_convierte_los_datos_existentes(self):
        import importlib
        from django.apps import apps as registro
        mig = importlib.import_module("inmuebles.migrations.0008_ajustes_estado_tipo_ph_oficinas")
        crear = lambda **kw: Inmueble.objects.create(propietario=self.propietario, ciudad="C", direccion="D",
                                                      valor_transaccion=1, **kw)
        arriendo = crear(tipo_inmueble="casa", estado="disponible", nombre_conjunto="Los Pinos")
        OfertaComercial.objects.create(inmueble=arriendo, modalidad="arriendo", valor=1)
        reservado = crear(tipo_inmueble="apartamento", estado="reservado")
        lote = crear(tipo_inmueble="lote", estado="vendido")
        bodega = crear(tipo_inmueble="bodega", estado="disponible", habitaciones=3)
        mig.convertir_datos(registro, None)
        for o in (arriendo, reservado, lote, bodega):
            o.refresh_from_db()
        self.assertEqual((arriendo.estado, arriendo.propiedad_horizontal), ("arriendo", True))
        self.assertEqual(reservado.estado, "no_disponible")
        self.assertEqual((lote.tipo_inmueble, lote.estado), ("lote_vacio", "no_disponible"))
        self.assertEqual((bodega.estado, bodega.oficinas, bodega.habitaciones), ("venta", 3, 0))


# ================ VARIOS DOCUMENTOS POR PÓLIZA Y CONTRATO (03/12) ================

class MigracionVariosDocumentosTests(TransactionTestCase):
    """La migración 0009 conserva el documento que ya tenía cada póliza y contrato."""

    def test_el_documento_anterior_pasa_a_la_lista(self):
        from django.db import connection
        from django.db.migrations.executor import MigrationExecutor
        antes = [("inmuebles", "0008_ajustes_estado_tipo_ph_oficinas")]
        despues = [("inmuebles", "0009_varios_documentos_polizas_contratos")]
        ejecutor = MigrationExecutor(connection)
        ejecutor.migrate(antes)
        viejo = ejecutor.loader.project_state(antes).apps
        Poliza0 = viejo.get_model("inmuebles", "Poliza")
        Contrato0 = viejo.get_model("inmuebles", "Contrato")
        con_doc = Poliza0.objects.create(tomador="T", nombre_poliza="P", valor=1,
                                         fecha_vencimiento="2027-01-01", archivo="inmuebles/polizas/vieja.pdf")
        Poliza0.objects.create(tomador="T", nombre_poliza="Sin", valor=1, fecha_vencimiento="2027-01-01")
        contrato = Contrato0.objects.create(nombre="C", fecha_vencimiento="2027-01-01", archivo="contratos/viejo.pdf")
        ejecutor = MigrationExecutor(connection)
        ejecutor.loader.build_graph()
        ejecutor.migrate(despues)
        nuevo = ejecutor.loader.project_state(despues).apps
        AP = nuevo.get_model("inmuebles", "ArchivoPoliza")
        AC = nuevo.get_model("inmuebles", "ArchivoContrato")
        self.assertEqual(list(AP.objects.values_list("poliza_id", "archivo")),
                         [(con_doc.pk, "inmuebles/polizas/vieja.pdf")])
        self.assertEqual(list(AC.objects.values_list("contrato_id", "archivo")),
                         [(contrato.pk, "contratos/viejo.pdf")])
        ejecutor = MigrationExecutor(connection)
        ejecutor.loader.build_graph()
        ejecutor.migrate(ejecutor.loader.graph.leaf_nodes())
