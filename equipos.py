"""Ficha de cada equipo con partido próximo: fuerza, historial, plantilla y resultados con sus predicciones."""
import html, json
from datetime import datetime, timedelta, timezone
import red

def fuerza(juegos):
    """Margen medio de los últimos 20 partidos, corregido por la calidad del rival."""
    hist = {}
    for j in juegos:
        if j["fin"]:
            m = j["marc"]["home"][0] - j["marc"]["away"][0]
            hist.setdefault(j["local"], []).append((j["visita"], m))
            hist.setdefault(j["visita"], []).append((j["local"], -m))
    hist = {e: v[-20:] for e, v in hist.items() if len(v) >= 5}
    r = dict.fromkeys(hist, 0.0)
    for _ in range(15):
        r = {e: sum(m + r.get(o, 0) for o, m in v) / len(v) for e, v in hist.items()}
        centro = sum(r.values()) / (len(r) or 1)
        r = {e: x - centro for e, x in r.items()}
    return r

def leer(ruta):
    try:
        with open(ruta, encoding="utf-8") as fh:
            return list(json.load(fh).values())
    except FileNotFoundError:
        return []

def fichas(grupos, ops, plantilla, rutas, logo, pieza):
    favoritos, simuladas = leer("docs/historial.json"), leer("docs/papel.json")
    ahora, e = datetime.now(timezone.utc), html.escape
    cuerpos, resumenes = {}, []
    for deporte, juegos in grupos.items():
        rating = fuerza(juegos)
        orden = sorted(rating, key=rating.get, reverse=True)
        proximos = {}
        for j in juegos:
            if j["pre"] and ahora < j["fecha"] < ahora + timedelta(days=3):
                for eq in (j["local"], j["visita"]):
                    proximos.setdefault(eq, j)
        ruta_de = lambda j: rutas.get(deporte) or f"soccer/{j.get('torneo')}"
        faltan = {(ruta_de(j), j.get("equipos", {}).get(eq, (None,))[0]) for eq, j in proximos.items()}
        red.en_paralelo(lambda x: plantilla(*x), [x for x in faltan if x[1]])
        for eq, prox in sorted(proximos.items()):
            lineas = []
            for j in juegos:
                if j["fin"] and eq in (j["local"], j["visita"]):
                    yo, otro = ("home", "away") if eq == j["local"] else ("away", "home")
                    a, b = j["marc"][yo][0], j["marc"][otro][0]
                    rival = j["visita"] if yo == "home" else j["local"]
                    extra = ""
                    if j.get("corners") and None not in j["corners"]:
                        i = 0 if yo == "home" else 1
                        extra = f" · córners {j['corners'][i]}-{j['corners'][1 - i]}"
                    lineas.append(f"<br>{j['fecha']:%d/%m/%y} {'G' if a > b else 'E' if a == b else 'P'} {a}-{b} "
                                  f"{'vs' if yo == 'home' else 'en'} {e(rival)}{extra}")
            nivel = "sin datos suficientes"
            if eq in rating:
                pos = orden.index(eq) + 1
                nivel = f"puesto {pos} de {len(orden)} · {rating[eq]:+.1f} de margen frente al equipo medio"
            fav = [x["ok"] for x in favoritos if x["equipo"] == eq and x["ok"] is not None]
            sim = [x["ganancia"] for x in simuladas if x["equipo"] == eq and x["ganancia"] is not None]
            hoy = [o for o in ops if o["equipo"] == eq]
            ventaja = (f"Señal actual: +{hoy[0]['edge'] * 100:.1f} puntos (estimada)" if hoy else "Sin ventaja detectada ahora")
            ventaja += f"<br>Como favorito registrado: {sum(fav)} de {len(fav)}" if fav else "<br>Aún sin resultados registrados"
            if sim:
                ventaja += f"<br>Simuladas: {len(sim)}, resultado ${sum(sim):+.0f}"
            ident = prox.get("equipos", {}).get(eq, (None,))[0]
            lista = plantilla(ruta_de(prox), ident) if ident else "<br>sin datos"
            clave = str(len(cuerpos))
            resumenes.append((clave, f"{logo(eq)} {e(eq)} · {deporte}"))
            cuerpos[clave] = (f"<p><strong>Fuerza</strong><br>{nivel}<br>Racha: {racha(juegos, eq)}</p>"
                          f"<p><strong>Ventaja</strong><br>{ventaja}</p><details><summary>Partidos ({len(lineas[-40:])})</summary>"
                          f"<p>{''.join(reversed(lineas[-40:]))}</p></details><details><summary>Plantilla</summary><p>{lista}</p></details>")
    nombre = pieza("equipos", cuerpos)   # un solo archivo con todas las fichas
    salida = [f'<details data-pieza="{nombre}" data-clave="{k}"><summary>{t}</summary><div><p>Cargando…</p></div></details>'
              for k, t in resumenes]
    return "<p>La fuerza compara dentro de cada deporte; en fútbol, entre ligas es aproximada.</p>" + "".join(salida)

def resultado(j, equipo):
    d = j["marc"]["home"][0] - j["marc"]["away"][0]
    d = d if j["local"] == equipo else -d
    return "G" if d > 0 else "E" if d == 0 else "P"

def racha(juegos, equipo):
    r = [resultado(j, equipo) for j in juegos if j["fin"] and equipo in (j["local"], j["visita"])]
    if not r:
        return "sin datos"
    n = 0
    while n < len(r) and r[-1 - n] == r[-1]:
        n += 1
    nombre = {"G": "victorias", "E": "empates", "P": "derrotas"}[r[-1]]
    return f"{n} {nombre} seguidas" if n > 1 else {"G": "ganó", "E": "empató", "P": "perdió"}[r[-1]] + " el último"

def previos(grupos, INFO):
    """Rachas y enfrentamientos directos de cada partido próximo."""
    ahora, e = datetime.now(timezone.utc), html.escape
    for deporte, juegos in grupos.items():
        for j in juegos:
            if not (j["pre"] and ahora < j["fecha"] < ahora + timedelta(days=3)):
                continue
            a, b = j["local"], j["visita"]
            duelos = [x for x in juegos if x["fin"] and {x["local"], x["visita"]} == {a, b}][-8:]
            marcas = [resultado(x, a) for x in duelos]
            texto = f"<p><strong>Rachas</strong><br>{e(a)}: {racha(juegos, a)}<br>{e(b)}: {racha(juegos, b)}</p>"
            texto += "<p><strong>Enfrentamientos directos</strong><br>"
            if duelos:
                texto += f"{e(a)} ganó {marcas.count('G')}, {e(b)} ganó {marcas.count('P')}, empates {marcas.count('E')}"
                texto += "".join(f"<br>{x['fecha']:%d/%m/%y}: {e(x['visita'])} {x['marc']['away'][0]} – {x['marc']['home'][0]} {e(x['local'])}"
                                 for x in reversed(duelos))
            else:
                texto += "Sin partidos entre ellos en los datos"
            clave = (deporte, j["fecha"], f"{b} @ {a}")
            INFO[clave] = INFO.get(clave, "") + texto + "</p>"
