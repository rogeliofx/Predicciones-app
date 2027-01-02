"""Oficina virtual: cada agente revisa su área en cada actualización y mantiene su lista de mejoras."""
import html, json

def contar(ruta, campo):
    try:
        with open(ruta, encoding="utf-8") as fh:
            v = json.load(fh).values()
        return sum(x.get(campo) is None for x in v), sum(x.get(campo) is not None for x in v)
    except Exception:
        return 0, 0

AGENTES = [
    ("Valentina", "Modelos y Datos", [
        ("Abridores de MLB, QB y lesiones dentro del porcentaje", "alto"),
        ("Guardar el precio de cierre y medir si le ganamos (CLV)", "bajo"),
        ("Fútbol con modelo Dixon-Coles y fuerza de cada liga", "medio")]),
    ("Mateo", "Ingeniería y Calidad", [
        ("Descargar datos en paralelo para actualizar más rápido", "medio"),
        ("Guardar en caché meses cerrados y plantillas", "bajo"),
        ("Página más ligera: cargar detalles solo al abrirlos", "medio")]),
    ("Sofía", "Producto y Diseño", [
        ("Menos botones: Hoy, En vivo, Ligas y Más", "bajo"),
        ("Tarjetas simples: pick, probabilidad, precio y veredicto", "medio"),
        ("Antes de invitar usuarios: revisar permisos de datos y un abogado", "alto")]),
    ("Diego", "Riesgo y Trading", [
        ("Límites: máximo por operación, por día y parada por pérdidas", "medio"),
        ("Boleta antes de comprar: precio máximo y caducidad", "medio"),
        ("Diario simulado de cada veredicto antes de usar dinero real", "alto")]),
]

def seccion(filas, errores, segundos):
    modelo = sum(bool(f["modelo"]) for f in filas)
    partidos = len({(f["liga"], f["partido"]) for f in filas})
    abiertas, cerradas = contar("docs/papel.json", "ganancia")
    estados = {}
    for f in filas:
        if f.get("equipos") is not None:
            estados[f.get("estado", "en prueba")] = estados.get(f.get("estado", "en prueba"), 0) + 1
    hoy = {
        "Valentina": f"{modelo} de {len(filas)} mercados con modelo propio. " +
                     (", ".join(f"{v} {k}" for k, v in estados.items()) or "Sin control todavía") + ".",
        "Mateo": f"Actualización en {segundos / 60:.1f} min. " +
                 (f"{len(errores)} avisos: {' | '.join(errores)}" if errores else "Sin avisos."),
        "Sofía": f"{partidos} partidos con mercado en la app.",
        "Diego": f"Simulación: {abiertas} abiertas, {cerradas} cerradas. " +
                 ("Muestra insuficiente (menos de 200): no usar dinero real por estas señales." if cerradas < 200
                  else "Revisa el resultado en Calidad."),
    }
    tarjetas = "".join(
        f"<li><strong>{n} · {d}</strong><small>Revisión de hoy: {html.escape(hoy[n])}<br><br>Propuestas pendientes:"
        + "".join(f"<br>• {html.escape(t)} (esfuerzo {e})" for t, e in ideas) + "</small></li>"
        for n, d, ideas in AGENTES)
    return ("<h2>Oficina Pro Edge AI</h2><p>La revisión de hoy es automática, con reglas. Las propuestas salieron de una "
            f"auditoría del código hecha por agentes de IA el 01/01/2027.</p><ul>{tarjetas}</ul>")
