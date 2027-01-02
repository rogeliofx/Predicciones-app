"""Dónde paga mejor cada mercado: Kalshi o Polymarket EE. UU., ya con la comisión de cada sitio.

Los precios de Polymarket salen de su web pública oficial (gateway.polymarket.us), sin clave. FanDuel Predicts no publica
los suyos en ningún sitio gratuito, así que la app no los inventa: dice a partir de qué pago sería mejor."""
import html, re, unicodedata
from datetime import datetime, timezone
import red

API = "https://gateway.polymarket.us"
RUTA = "docs/plataformas_us.json"   # el archivo anterior, plataformas.json, era de Polymarket internacional
TASA = .11                          # comisión normal en la app de Polymarket EE. UU.; cada mercado trae la suya
LIGAS = {"NFL": ["nfl"], "NBA": ["nba"], "MLB": ["mlb"], "Fútbol": ["epl", "lal", "bun", "sea", "ucl", "uefa"]}
DEPORTE = {"NFL": "football", "NBA": "basketball", "MLB": "baseball", "Fútbol": "soccer"}
TIPOS = {"team_full_game_winner": "GAME", "team_full_time_winner": "GAME", "team_full_game_spread": "SPREAD", "team_full_game_total": "TOTAL",
         "team_points_full_game_total": "TEAMTOTAL", "team_total_goals": "TEAMTOTAL", "game_btts": "BTTS", "game_total_corners": "CORNERS"}
COMUNES = set("fc cf afc ac as ss sc sv us rc rcd cd ca ud ssc acf cfc bc tsg vfb vfl club de calcio futbol the and real city united".split())
ALIAS = {"cologne": "koln", "munich": "munchen"}

def palabras(nombre):
    t = unicodedata.normalize("NFD", nombre.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return [ALIAS.get(w, w) for w in re.findall(r"[a-z]+", t)]

def parecido(a, b, liga):
    """Cuánto coinciden dos nombres de equipo; 0 si no son el mismo."""
    a, b = palabras(a), palabras(b)
    if not a or not b:
        return 0
    if liga != "Fútbol":   # «LA Clippers» y «Los Angeles Clippers»: manda el apodo
        return (1 + len(set(a) & set(b))) * (a[-1] == b[-1])
    comun = set(a) & set(b)
    return len(comun) + len(comun - COMUNES) if comun - COMUNES else 0

def numero(x):
    return float((x or {}).get("value") or 0)

def leer_mercados(evento, liga, local, visita):
    """{(tipo, lado, línea, SÍ o NO): precio} con las mismas claves que usa la app para Kalshi."""
    def lado(equipo):
        if not equipo:
            return None
        a, b = parecido(local, equipo, liga), parecido(visita, equipo, liga)
        return "L" if a > b else "V" if b > a else None
    otro, salida = {"L": "V", "V": "L"}, {}
    for m in evento.get("markets") or []:
        tipo = TIPOS.get((m.get("sportsMarketType") or "").split("_", 1)[-1])
        bid, ask = numero(m.get("bestBidQuote")), numero(m.get("bestAskQuote"))
        if not tipo or not m.get("active") or m.get("closed") or not 0 < bid < ask < 1 or ask - bid > .1:
            continue
        tasa = m.get("feeCoefficient")
        base = dict(tasa=TASA if tasa is None else float(tasa), combo=bool(m.get("comboEnabled")))
        for s in m.get("marketSides") or []:
            largo = bool(s.get("long"))
            dato = dict(base, precio=ask if largo else round(1 - bid, 4), medio=(ask + bid) / 2 if largo else 1 - (ask + bid) / 2)
            quien, linea = lado((s.get("team") or {}).get("name")), float(m.get("line") or 0)
            if tipo == "GAME" and liga != "Fútbol":
                if quien:   # gana un equipo = no gana el otro
                    salida[("GAME", quien, 0, True)] = salida[("GAME", otro[quien], 0, False)] = dato
            elif tipo == "GAME":
                quien = quien or ("E" if "draw" in (m.get("question") or "").lower() else None)
                if quien:
                    salida[("GAME", quien, 0, largo)] = dato
            elif tipo == "SPREAD":
                margen = re.fullmatch(r"([+-])(\d+(?:\.\d+)?)", s.get("description") or "")
                if quien and margen:   # «-3.5» es ganar por más de 3.5; «+3.5», que el rival no lo haga
                    resta = margen[1] == "-"
                    salida[("SPREAD", quien if resta else otro[quien], float(margen[2]), resta)] = dato
            elif tipo == "TEAMTOTAL":
                if quien:
                    salida[("TEAMTOTAL", quien, linea, largo)] = dato
            else:
                salida[(tipo, None, 0 if tipo == "BTTS" else linea, largo)] = dato
    return salida

def clave(f):
    """El mercado de Kalshi de esta fila con el nombre común, o None si no se compara. Solo partido completo."""
    mide = f.get("mide")
    if not mide or mide[0] != "":
        return None
    tramo, tipo, lado, linea = mide
    if isinstance(lado, bool):
        lado = "L" if lado else "V"
    return tipo, lado, linea, "→ SÍ:" in f["pick"]

def emparejar(eventos, partido, fecha, liga):
    """El partido de Polymarket que corresponde al de la app, o None si hay dudas."""
    visita, local = partido.split(" @ ")
    mejores = []
    for ev in eventos:
        nombres = [t.get("name") or "" for t in ev.get("teams") or []]
        if len(nombres) != 2 or not ev.get("startTime"):
            continue
        lejos = abs((datetime.fromisoformat(ev["startTime"].replace("Z", "+00:00")) - fecha).total_seconds())
        if lejos > 3 * 3600:
            continue
        puntos = max((parecido(local, a, liga) * parecido(visita, b, liga) and parecido(local, a, liga) + parecido(visita, b, liga))
                     for a, b in (nombres, nombres[::-1]))
        if puntos:
            mejores.append((puntos, -lejos, ev["slug"]))
    mejores.sort(reverse=True)
    return mejores[0][2] if mejores and (len(mejores) == 1 or mejores[0][:2] != mejores[1][:2]) else None

def cargar(filas, errores):
    """Añade f["poly"] a cada mercado que también está en Polymarket EE. UU."""
    ahora = datetime.now(timezone.utc)
    partidos = {(f["liga"], f["partido"], f["fecha"]) for f in filas if f["fecha"] > ahora}
    pedidos = [(liga, s) for liga in LIGAS if any(p[0] == liga for p in partidos) for s in LIGAS[liga]]
    eventos, fallos = {}, set()
    for (liga, _), (d, error) in zip(pedidos, red.en_paralelo(lambda x: red.pedir(f"{API}/v2/leagues/{x[1]}/events", {"limit": 100}), pedidos)):
        if error:
            fallos.add(liga)
        eventos.setdefault(liga, []).extend((d or {}).get("events") or [])
    slugs = {}
    for liga, partido, fecha in partidos:
        s = emparejar(eventos.get(liga, []), partido, fecha, liga)
        if s:
            slugs[s] = (liga, partido, fecha)
    grupos = []
    for liga in LIGAS:
        suyos = sorted(s for s, p in slugs.items() if p[0] == liga)
        grupos += [(liga, suyos[i:i + 10]) for i in range(0, len(suyos), 10)]
    def leer(x):
        return red.pedir(f"{API}/v1/events", {"slug": x[1], "limit": 100, "sportsMarketTypes": [f"{DEPORTE[x[0]]}_{t}" for t in TIPOS]})
    precios = {}
    for (liga, _), (d, error) in zip(grupos, red.en_paralelo(leer, grupos)):
        if error:
            fallos.add(liga)
        for ev in (d or {}).get("events") or []:
            if ev.get("slug") in slugs:
                visita, local = slugs[ev["slug"]][1].split(" @ ")
                precios[slugs[ev["slug"]]] = leer_mercados(ev, liga, local, visita)
    for f in filas:
        f["poly"] = precios.get((f["liga"], f["partido"], f["fecha"]), {}).get(clave(f))
    if fallos:
        errores.append("Sin precios de Polymarket en: " + ", ".join(sorted(fallos)))

def costo_kalshi(p):
    return p + .07 * p * (1 - p)

def costo_poly(p, tasa=TASA):
    return p + tasa * p * (1 - p)

def combo_poly(p, tasa=TASA):
    """Costo de un combo en Polymarket EE. UU., con la comisión especial que publica para combos."""
    return p + p * (tasa * (1 - p) + .06 * (1 - p) ** 4) + .6 * p ** 9 * (1 - p)

def cobros(f):
    """[(sitio, lo que se cobra por cada $100 si se acierta)], del mejor al peor."""
    v = [("Kalshi", 100 / costo_kalshi(f["precio"]))]
    if f.get("poly"):
        v.append(("Polymarket", 100 / costo_poly(f["poly"]["precio"], f["poly"]["tasa"])))
    return sorted(v, key=lambda x: -x[1])

def frase(v, fanduel=True):
    """Lo que paga cada sitio en una línea, con el mejor delante y en negrita."""
    texto = " · ".join(f"<strong>{s} ${x:.0f}</strong>" if i == 0 else f"{s} ${x:.0f}" for i, (s, x) in enumerate(v))
    if len(v) == 2 and round(v[0][1]) == round(v[1][1]):
        texto += " (casi igual)"
    if len(v) == 1:
        texto += " · Polymarket: sin precio"
    return texto + (f"<br>FanDuel: solo es mejor si te da más de ${v[0][1]:.0f}" if fanduel else "")

AVISO = ("<p>Lo que cobrarías en total por cada $100, con la comisión ya descontada, si aciertas. El mejor sitio va primero.</p>"
         "<p><strong>Mejor cuota no significa que compense:</strong> solo dice dónde es menos caro.</p>")
NOTAS = ("<p><small>Polymarket es el de Estados Unidos, con su comisión normal. FanDuel no publica sus precios gratis: mira en FanDuel Predicts "
         "cuánto te da y compáralo, o escríbelo en la calculadora de Combos. Son precios de la última actualización, para cantidades pequeñas. "
         "Margen, puntos y goles se comparan dentro de cada partido. Si un partido se aplaza, cada sitio tiene sus reglas.</small></p>")

def comparar(filas, jugados):
    """Pestaña «Mejor cuota» y registro de qué sitio acierta más."""
    h, grupos, ahora = red.leer_json(RUTA, {}), {}, datetime.now(timezone.utc)
    for f in filas:
        if f["tipo"] in ("Partido · GAME", "GAME", "Empate") and "→ SÍ:" in f["pick"] and f["fecha"] > ahora:
            grupos.setdefault((f["liga"], f["fecha"], f["partido"]), []).append(f)
    tarjetas, gana, sin = "", {"Kalshi": 0, "Polymarket": 0, "igual": 0}, 0
    for (liga, fecha, partido), lst in grupos.items():
        visita, local = partido.split(" @ ")
        if not any(f.get("poly") for f in lst):
            sin += 1
            continue
        lineas = ""
        for f in lst:
            k, v = clave(f), cobros(f)
            nombre = {"L": local, "V": visita}.get(k and k[1], "Empate" if f["tipo"] == "Empate" else f["pick"].split("SÍ: ")[-1])
            lineas += f"<br><br>{html.escape(nombre)}<br>{frase(v)}"
            if len(v) == 2:
                gana["igual" if round(v[0][1]) == round(v[1][1]) else v[0][0]] += 1
                if liga != "Fútbol" and k[1]:
                    h[f"{partido}|{fecha.isoformat()}|{nombre}"] = dict(k=f["mid"], p=round(f["poly"]["medio"], 4), gano=None)
        tarjetas += f"<li><strong>{html.escape(partido)}</strong><small>{liga}{lineas}</small></li>"
    for j in jugados:
        a, b = j["marc"]["home"][0], j["marc"]["away"][0]
        if not j["fin"] or (a == b and not a):   # 0-0 terminado: partido cancelado
            continue
        for equipo, gano in ((j["local"], a > b), (j["visita"], b > a)):
            x = h.get(f"{j['visita']} @ {j['local']}|{j['fecha'].isoformat()}|{equipo}")
            if x:
                x["gano"] = .5 if a == b else int(gano)   # empate: ambos lados pagan 50¢
    red.guardar_json(RUTA, h)
    r = [x for x in h.values() if x["gano"] is not None]
    acierto = f"<p>¿Qué precios aciertan más? Aún sin resultados ({len(h)} registros).</p>"
    if r:
        bk, bp = (sum((x[c] - x["gano"]) ** 2 for x in r) / len(r) for c in ("k", "p"))
        acierto = (f"<p>¿Qué precios aciertan más? Error en {len(r)} registros (menor es mejor): Kalshi {bk:.4f} · Polymarket {bp:.4f}. "
                   f"{'Con menos de 400 no hay un ganador claro.' if len(r) < 400 else 'Diferencias menores de 0.002 son empate práctico.'}</p>")
    cuenta = (f"<p>En quién gana, ahora paga mejor Kalshi en {gana['Kalshi']} opciones, Polymarket en {gana['Polymarket']} y casi igual en {gana['igual']}."
              + (f" {sin} partidos no están en Polymarket." if sin else "") + "</p>") if tarjetas else ""
    return "<h2>Mejor cuota</h2>" + AVISO + cuenta + f"<ul>{tarjetas or '<li>Sin partidos comparables ahora</li>'}</ul>" + NOTAS + acierto
