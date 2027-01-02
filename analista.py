"""Estudio automático de cada partido: factores, estudio propio, precio y veredicto."""
import html
from datetime import datetime, timezone
import equipos
import poly

def costo(precio):
    return precio + .07 * precio * (1 - precio)

def datos(juegos, eq, rival, partido):
    """Datos conocidos de un equipo antes del partido."""
    jugados = [j for j in juegos if j["fin"] and eq in (j["local"], j["visita"])]
    puntos = {"G": 1, "E": .5, "P": 0}
    media = lambda js: sum(puntos[equipos.resultado(j, eq)] for j in js) / len(js) if js else None
    def margen(j):
        yo, otro = ("home", "away") if j["local"] == eq else ("away", "home")
        return j["marc"][yo][0] - j["marc"][otro][0]
    temporada, previo = [], None
    for j in jugados:
        if previo and (j["fecha"] - previo).days > 60:
            temporada = []
        previo = j["fecha"]
        temporada.append(j)
    if previo and (partido["fecha"] - previo).days > 60:
        temporada = []
    sede = [j for j in temporada if j["local" if partido["local"] == eq else "visita"] == eq]
    duelos = [j for j in jugados if rival in (j["local"], j["visita"])][-8:]
    return {
        "Temporada": media(temporada),
        "Últimos 10": media(jugados[-10:]),
        "En su condición (casa o fuera)": media(sede),
        "Fuerza (margen medio, últimos 20)": sum(map(margen, jugados[-20:])) / len(jugados[-20:]) if jugados else None,
        "Enfrentamientos directos": media(duelos),
        "Días de descanso": min((partido["fecha"] - previo).days, 10) if previo else None,
    }

def factores(juegos, eq, rival, partido):
    a, b = datos(juegos, eq, rival, partido), datos(juegos, rival, eq, partido)
    favor, contra = [], []
    for nombre in a:
        x, y = a[nombre], b[nombre]
        if x is None or y is None:
            continue
        if nombre == "Enfrentamientos directos":
            texto, dif = f"{nombre}: {x:.0%} de puntos ganados", x - .5
        elif nombre.startswith("Fuerza"):
            texto, dif = f"{nombre}: {x:+.1f} contra {y:+.1f}", x - y
        elif nombre == "Días de descanso":
            texto, dif = f"{nombre}: {x} contra {y}", x - y
        else:
            texto, dif = f"{nombre}: {x:.0%} contra {y:.0%}", x - y
        if abs(dif) > 1e-9:
            (favor if dif > 0 else contra).append(texto)
    return favor, contra

def veredicto(f):
    """Regla de un operador prudente: ventaja propia, sin señales de alarma y modelo probado."""
    ventaja = f["equipos"] - costo(f["precio"])
    estado = f.get("estado", "en prueba")
    if estado == "no pasa":
        return "NO OPERAR", "este tipo de mercado no pasa el control de calidad", ventaja
    if estado.startswith("solo Kalshi"):
        return "NO OPERAR", "los datos de equipos no han aportado nada en este mercado", ventaja
    if abs(f["equipos"] - f["mid"]) > .15:
        return "NO OPERAR", "el estudio difiere demasiado del mercado; puede haber algo que la app no ve", ventaja
    if ventaja < .03:
        return "NO OPERAR", "el precio no deja margen suficiente", ventaja
    if estado == "mejora a Kalshi" and f["comb"] - costo(f["precio"]) >= .03:
        return "CANDIDATA", "hay margen y el modelo ha mejorado al mercado en partidos recientes", ventaja
    return "SOLO EN SIMULACIÓN", "hay margen según el estudio, pero el modelo aún no lo ha demostrado", ventaja

def analizar(filas, grupos, INFO, logo):
    """Escribe la conclusión de cada partido y devuelve la pestaña completa."""
    e, ahora = html.escape, datetime.now(timezone.utc)
    indice = {(liga, j["fecha"], f"{j['visita']} @ {j['local']}"): j for liga, js in grupos.items() for j in js}
    salida = []
    for clave in sorted({(f["liga"], f["fecha"], f["partido"]) for f in filas}, key=lambda k: (k[1], k[0], k[2])):
        liga, fecha, partido = clave
        j = indice.get(clave)
        lst = [f for f in filas if (f["liga"], f["fecha"], f["partido"]) == clave and f.get("equipos") is not None]
        if not j or fecha <= ahora:
            continue
        gan = [f for f in lst if f["tipo"] in ("Partido · GAME", "GAME") and "→ SÍ:" in f["pick"]]
        if not gan:
            continue
        f = max(gan, key=lambda x: x["comb"])
        nombre = f["pick"].split("SÍ: ")[-1]
        pareja = (j["local"], j["visita"])
        eq = next((t for t in pareja if t == nombre or equipos_coinciden(nombre, t)), None)
        if not eq:
            continue
        rival = pareja[1] if eq == pareja[0] else pareja[0]
        favor, contra = factores(grupos[liga], eq, rival, j)
        decision, razon, ventaja = veredicto(f)
        lesiones = INFO.get(("lesiones", liga))
        bajas = ("La app no tiene datos de lesiones de este partido." if lesiones is None else " · ".join(
            f"{t}: {', '.join(lesiones.get(t, [])[:6]) or 'sin bajas listadas'}" for t in (eq, rival)))
        lista = lambda v: "".join(f"<br>• {e(x)}" for x in v) or "<br>• ninguno"
        texto = (f"<p><strong>Conclusión:</strong> el más probable es <strong>{e(eq)}</strong> con {f['comb']:.0%}.<br>"
                 f"Estudio propio (sin mirar Kalshi): {f['equipos']:.0%}"
                 f"{' · casas de apuestas: ' + format(f['casas'], '.0%') if f.get('casas') is not None else ''}"
                 f" · Kalshi: {f['mid']:.0%} · final: {f['comb']:.0%}<br>"
                 f"<strong>{decision}</strong>: {razon}. Costo en Kalshi con comisión {costo(f['precio']):.0%} · "
                 f"margen según el estudio {ventaja * 100:+.1f} puntos.</p>"
                 f"<p><strong>Dónde paga mejor {e(eq)}</strong> (cobro por cada $100 si acierta):<br>{poly.frase(poly.cobros(f))}</p>"
                 f"<p><strong>A favor ({len(favor)})</strong>{lista(favor)}<br><strong>En contra ({len(contra)})</strong>{lista(contra)}</p>"
                 f"<p><strong>Lesiones ({nota_bajas(f)}):</strong> {e(bajas)}</p>")
        otros = [x for x in lst if x["tipo"] not in ("Partido · GAME", "GAME") and .2 <= x["precio"] <= .85
                 and veredicto(x)[0] != "NO OPERAR"]
        if otros:
            x = max(otros, key=lambda x: veredicto(x)[2])
            texto += (f"<p><strong>Otro mercado que destaca:</strong> {e(x['pick'])} · estudio {x['equipos']:.0%} · "
                      f"final {x['comb']:.0%} · precio {x['precio']:.0%} · {veredicto(x)[0]}</p>")
        INFO[clave] = texto + INFO.get(clave, "")
        hora = fecha.strftime("%d/%m")
        salida.append((-f["comb"],
                       f"<details data-k=\"{e(partido)}\"><summary>{''.join(map(logo, partido.split(' @ ')))}<b>{f['comb']:.0%}</b> {e(eq)}"
                       f"<small>{liga} · {e(partido)} · {hora} · {decision}</small></summary>{texto}</details>"))
    cuerpo = "".join(x[1] for x in sorted(salida, key=lambda x: x[0])) or "<p>Sin partidos con datos suficientes ahora.</p>"
    return ("<h2>Conclusión de la app</h2><p>Estudio automático de cada partido: temporada, forma, fuerza, localía, "
            "enfrentamientos, descanso y aprendizaje con partidos pasados. En NBA y NFL cuentan además las bajas, "
            "el mariscal de campo, el cansancio y las casas de apuestas. No garantiza resultados.</p>"
            "<p>De mayor a menor probabilidad. Que sea muy probable no significa que el precio compense: mira la decisión de cada partido.</p>" + cuerpo)

def nota_bajas(f):
    if not f.get("experto"):
        return "revísalas, no están en el porcentaje"
    return ("las de los jugadores con minutos ya cuentan en el porcentaje" if f["liga"] == "NBA"
            else "en el porcentaje solo cuenta el mariscal de campo")

def equipos_coinciden(nombre, equipo):
    from predictor_deportivo import coincide
    return coincide(nombre, equipo)
