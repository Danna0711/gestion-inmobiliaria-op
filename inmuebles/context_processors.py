"""Datos que necesitan todas las pantallas."""
from django.urls import reverse
from django.utils import timezone

MAXIMO_EN_CAMPANA = 8  # vencimientos que se listan en la campana (los más urgentes primero)


def alertas_vencimiento(request):
    """Notificaciones de la campana: pólizas (aviso 30 días) y contratos (aviso 90 días).

    Se calculan con la fecha de hoy cada vez que se abre una pantalla, así que la lista cambia
    día a día sin tareas programadas. Primero lo vencido y luego lo que vence antes.
    """
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {}
    from . import formato
    from .views import contratos_en_alerta, polizas_en_alerta

    hoy = timezone.localdate()
    avisos = []
    for p in polizas_en_alerta().select_related("inmueble"):
        estado, dias, texto = formato.estado_poliza(p.fecha_vencimiento, hoy)
        avisos.append({
            "tipo": "Póliza", "nombre": p.nombre_poliza,
            "detalle": p.inmueble.direccion if p.inmueble else (p.tomador or "Póliza independiente"),
            "estado": estado, "dias": dias, "texto": texto,
            "url": reverse("poliza_update", args=[p.pk]),
        })
    for c in contratos_en_alerta().select_related("inmueble"):
        estado, dias, texto = formato.estado_contrato(c.fecha_vencimiento, hoy)
        avisos.append({
            "tipo": "Contrato", "nombre": c.nombre,
            "detalle": c.inmueble.direccion if c.inmueble else "Contrato independiente",
            "estado": estado, "dias": dias, "texto": texto,
            "url": reverse("contrato_update", args=[c.pk]),
        })
    avisos.sort(key=lambda a: a["dias"])
    return {
        "alertas_polizas": sum(1 for a in avisos if a["tipo"] == "Póliza"),
        "alertas_contratos": sum(1 for a in avisos if a["tipo"] == "Contrato"),
        "alertas_total": len(avisos),
        "alertas_vencidas": sum(1 for a in avisos if a["estado"] == "vencida"),
        "alertas_campana": avisos[:MAXIMO_EN_CAMPANA],
    }
