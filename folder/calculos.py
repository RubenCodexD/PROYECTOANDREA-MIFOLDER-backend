"""Cuentas del panel de Kardex: avance, vencimiento de documentos y estado de cada estudiante."""
from datetime import date

from django.utils import timezone

from .models import Requisito, Seguimiento

DIAS_INACTIVO = 30  # días sin actividad para considerar que un estudiante está "estancado"


def porcentaje(avance, requisitos_del_nivel):
    """% de documentos marcados del folder actual (sin contar los que "no aplican")."""
    total = hechos = 0
    for r in requisitos_del_nivel:
        clave = f'real:{r.nivel_id}:{r.codigo}'
        if avance.no_aplica.get(clave):
            continue
        total += 1
        hechos += 1 if avance.marcados.get(clave) else 0
    return round(hechos * 100 / total) if total else 0


def tencia(avance, indice):
    """Estado de la tenencia de documentos (o de cualquier documento que vence): vigente, por_vencer o vencida."""
    for clave, fecha in avance.fechas.items():
        partes = clave.split(':')
        r = indice.get((partes[1], partes[2])) if len(partes) == 3 else None
        vence = Requisito.vence_el(fecha, r.vigencia if r else None)
        if not vence:
            continue
        dias = (vence - timezone.localdate()).days
        return {
            'sacada': date.fromisoformat(fecha), 'vence': vence, 'dias': dias,
            'estado': 'vencida' if dias < 0 else ('por_vencer' if dias <= 30 else 'vigente'),
        }
    return None


def fila_estudiante(u, por_nivel, indice):
    """Resume la situación de un estudiante para la tabla de seguimiento."""
    avance = u.mi_avance()
    ultimo = next((s for s in u.seguimientos.all() if s.autor == 'estudiante'), None)
    pausa = ultimo if ultimo and ultimo.motivo != Seguimiento.RETOMADO else None

    ultima = max(f for f in (avance and avance.actualizado, ultimo and ultimo.creado, u.creado) if f)
    dias = (timezone.now() - ultima).days

    nivel = avance.nivel if avance else None
    pct = porcentaje(avance, por_nivel.get(nivel, [])) if avance else 0
    tramite = avance.tramite if avance else {}
    entregado = any(tramite.get(n, {}).get('delivered') for n in ('azul', 'naranja'))
    terminado = bool(nivel) and nivel.startswith('crema') and pct == 100
    t = tencia(avance, indice) if avance else None
    inactivo = not terminado and dias >= DIAS_INACTIVO

    return {
        'user': u, 'nivel': nivel, 'porcentaje': pct, 'dias': dias,
        'dias_texto': 'Hoy' if dias == 0 else f'Hace {dias} {"día" if dias == 1 else "días"}',
        'entregado': entregado, 'pausa': pausa, 'inactivo': inactivo, 'tencia': t,
        'atencion': bool(pausa or inactivo or (t and t['estado'] == 'vencida')),
    }
