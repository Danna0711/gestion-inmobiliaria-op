"""Varios documentos por póliza y por contrato (pedido de la empresa, 03/12/2026)."""

import django.db.models.deletion
from django.db import migrations, models


def pasar_documentos(apps, schema_editor):
    """Cada póliza y contrato conserva su documento, ahora como el primero de su lista."""
    Poliza = apps.get_model("inmuebles", "Poliza")
    Contrato = apps.get_model("inmuebles", "Contrato")
    ArchivoPoliza = apps.get_model("inmuebles", "ArchivoPoliza")
    ArchivoContrato = apps.get_model("inmuebles", "ArchivoContrato")
    for poliza in Poliza.objects.exclude(archivo="").exclude(archivo__isnull=True):
        ArchivoPoliza.objects.create(poliza=poliza, archivo=poliza.archivo.name)
    for contrato in Contrato.objects.exclude(archivo="").exclude(archivo__isnull=True):
        ArchivoContrato.objects.create(contrato=contrato, archivo=contrato.archivo.name)


class Migration(migrations.Migration):

    dependencies = [
        ("inmuebles", "0008_ajustes_estado_tipo_ph_oficinas"),
    ]

    operations = [
        # 1. Tablas nuevas para varios documentos por póliza y por contrato
        migrations.CreateModel(
            name="ArchivoContrato",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "archivo",
                    models.FileField(upload_to="contratos/", verbose_name="Documento"),
                ),
                (
                    "fecha_subida",
                    models.DateTimeField(
                        auto_now_add=True, verbose_name="Fecha de carga"
                    ),
                ),
                (
                    "contrato",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="archivos",
                        to="inmuebles.contrato",
                        verbose_name="Contrato",
                    ),
                ),
            ],
            options={
                "verbose_name": "documento de contrato",
                "verbose_name_plural": "documentos de contratos",
                "ordering": ["id"],
            },
        ),
        migrations.CreateModel(
            name="ArchivoPoliza",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "archivo",
                    models.FileField(
                        upload_to="inmuebles/polizas/", verbose_name="Documento"
                    ),
                ),
                (
                    "fecha_subida",
                    models.DateTimeField(
                        auto_now_add=True, verbose_name="Fecha de carga"
                    ),
                ),
                (
                    "poliza",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="archivos",
                        to="inmuebles.poliza",
                        verbose_name="Póliza",
                    ),
                ),
            ],
            options={
                "verbose_name": "documento de póliza",
                "verbose_name_plural": "documentos de pólizas",
                "ordering": ["id"],
            },
        ),
            # 2. El documento que ya tenía cada póliza o contrato pasa a la tabla nueva (no se mueve el archivo)
        migrations.RunPython(pasar_documentos, migrations.RunPython.noop),
        # 3. Se quita el campo de un solo documento
        migrations.RemoveField(model_name="contrato", name="archivo"),
        migrations.RemoveField(model_name="poliza", name="archivo"),
    ]
