"""Fútbol europeo: resultados de ESPN, modelo de goles (Poisson) y mercados de Kalshi."""
import html, json, math, os, re, unicodedata
from datetime import date, datetime, timedelta, timezone
import aprende
import red

LIGAS = """eng.1 eng.2 eng.fa eng.league_cup esp.1 esp.2 esp.copa_del_rey ita.1 ita.2 ita.coppa_italia
ger.1 ger.2 ger.dfb_pokal fra.1 fra.2 fra.coupe_de_france ned.1 por.1 bel.1 tur.1 sco.1 aut.1 gre.1
den.1 sui.1 uefa.champions uefa.europa uefa.europa.conf uefa.super_cup uefa.nations uefa.euro uefa.euroq
eng.charity esp.super_cup ita.super_cup ger.super_cup fra.super_cup""".split()
ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer/{}/scoreboard"
RUTA = "docs/futbol2.json"
ALIAS = {"man city": "manchester city", "man united": "manchester united", "man utd": "manchester united",
         "psg": "paris saint-germain", "inter": "internazionale", "spurs": "tottenham", "wolves": "wolverhampton"}

def limpio(t):
    t = unicodedata.normalize("NFD", t.lower())
    return "".join(c for c in t if not unicodedata.combining(c)).strip()

def coincide(kalshi, espn):
    k, e = ALIAS.get(limpio(kalshi), limpio(kalshi)), limpio(espn).split()
    return bool(k) and all(any(w.startswith(p) for w in e) for p in k.split())

def cuotas(c):
    """Casa de apuestas que publica ESPN, sin su margen: [gana local, empate, gana visita, línea de goles, más de esa línea]."""
    from experto import americana
    for o in c.get("odds") or []:
        try:
            p = [americana(o["moneyline"][k]["close"]["odds"]) for k in ("home", "draw", "away")]
            mas, menos = (americana(o["total"][k]["close"]["odds"]) for k in ("over", "under"))
            linea, suma = float(o["overUnder"]), sum(p)
            if linea % 1 == .5 and 1 <= suma < 1.25:
                return [x / suma for x in p] + [linea, mas / (mas + menos)]
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            continue
    return None

def leer(liga, mes):
    salida = {}
    for ev in red.pedir(ESPN.format(liga), {"dates": mes, "limit": 500}).get("events", []):
        c = ev["competitions"][0]
        L = {x["homeAway"]: x for x in c["competitors"]}
        st = c["status"]["type"]
        # en eliminatorias se cuentan solo los 90 minutos
        def goles(x):
            q = x.get("linescores") or []
            return int(sum(p.get("value", 0) for p in q[:2])) if len(q) > 2 else int(x.get("score") or 0)
        def corners(x):
            return next((int(float(t["displayValue"])) for t in x.get("statistics", []) if t.get("name") == "wonCorners"), None)
        salida[ev["id"]] = [ev["date"], L["home"]["team"]["displayName"], L["away"]["team"]["displayName"],
                            goles(L["home"]), goles(L["away"]), st.get("completed", False), st.get("state") == "pre",
                            L["home"]["team"].get("logo", ""), L["away"]["team"].get("logo", ""), liga,
                            L["home"]["team"].get("id"), L["away"]["team"].get("id"), corners(L["home"]), corners(L["away"]),
                            c.get("venue", {}).get("address", {}).get("city"), cuotas(c) if st.get("state") == "pre" else None]
    return salida

def descargar(errores):
    try:
        with open(RUTA, encoding="utf-8") as fh:
            cache = json.load(fh)
    except FileNotFoundError:
        cache = {"meses": [], "juegos": {}}
    hoy, d, meses = date.today(), (date.today() - timedelta(days=730)).replace(day=1), []
    while d <= hoy + timedelta(days=4):
        meses.append(f"{d:%Y%m}")
        d = (d + timedelta(days=32)).replace(day=1)
    fallos, listos, limite = set(), set(cache["meses"]), f"{hoy - timedelta(days=40):%Y%m}"
    faltan = [(liga, mes) for liga in LIGAS for mes in meses if f"{liga}:{mes}" not in listos]
    for (liga, mes), (nuevos, error) in zip(faltan, red.en_paralelo(lambda x: leer(*x), faltan)):
        if error:
            fallos.add(liga)
            continue
        cache["juegos"].update(nuevos)
        if mes < limite:
            cache["meses"].append(f"{liga}:{mes}")
    if fallos:
        errores.append("Fútbol sin datos completos: " + ", ".join(sorted(fallos)))
    os.makedirs("docs", exist_ok=True)
    with open(RUTA, "w", encoding="utf-8") as fh:
        json.dump(cache, fh)
    js = [dict(fecha=datetime.fromisoformat(x[0].replace("Z", "+00:00")), local=x[1], visita=x[2], fin=x[5], pre=x[6],
               marc={"home": (x[3], []), "away": (x[4], [])}, logos=(x[7], x[8]), torneo=x[9], futbol=True, ciudad=x[14] if len(x) > 14 else None, corners=(x[12], x[13]), cuotas=x[15] if len(x) > 15 else None,
               equipos={x[1]: (x[10], x[7]), x[2]: (x[11], x[8])})
          for x in cache["juegos"].values()]
    return sorted(js, key=lambda j: j["fecha"])

def poisson(lh, la):
    """Probabilidad de cada marcador hasta 10 goles."""
    ph = [math.exp(-lh) * lh ** i / math.factorial(i) for i in range(11)]
    pa = [math.exp(-la) * la ** i / math.factorial(i) for i in range(11)]
    return {(i, j): ph[i] * pa[j] for i in range(11) for j in range(11)}

def prob(m, cond):
    return sum(p for (i, j), p in m.items() if cond(i, j)) / sum(m.values())

def modelo(juegos):
    atk, dfn, n, prueba, muestras = {}, {}, {}, [], []
    def goles(j):
        h, a = j["local"], j["visita"]
        return (1.5 * math.exp(atk.get(h, 0) + dfn.get(a, 0)), 1.15 * math.exp(atk.get(a, 0) + dfn.get(h, 0)))
    for j in juegos:
        if not j["fin"]:
            continue
        h, a = j["local"], j["visita"]
        x, y = j["marc"]["home"][0], j["marc"]["away"][0]
        lh, la = goles(j)
        if n.get(h, 0) >= 10 and n.get(a, 0) >= 10:
            m = poisson(lh, la)
            p = [prob(m, lambda i, k: i > k), prob(m, lambda i, k: i == k), prob(m, lambda i, k: i < k)]
            real = [x > y, x == y, x < y]
            muestras.append((j, p))
            prueba.append((sum((q - r) ** 2 for q, r in zip(p, real)), max(range(3), key=p.__getitem__) == real.index(True)))
        for eq, riv, g, esp in ((h, a, x, lh), (a, h, y, la)):
            error = max(-2, min(2, g - esp))
            atk[eq] = atk.get(eq, 0) + .04 * error
            dfn[riv] = dfn.get(riv, 0) + .04 * error
            n[eq] = n.get(eq, 0) + 1
    return goles, n, prueba, muestras

def goles_totales(juegos, goles):
    """Goles esperados para «Total de goles» y «Ambos anotan»: corrige los de modelo() hacia la media de cada torneo.
    Ajustado con partidos anteriores y medido en los 3.208 más recientes. El ganador no mejora con esto: no se usa ahí."""
    liga, gen = {}, [1.5, 1.2]
    for j in juegos:
        if j["fin"]:
            m = liga.setdefault(j["torneo"], list(gen))
            for i, lado in enumerate(("home", "away")):
                g = j["marc"][lado][0]
                m[i] += .01 * (g - m[i])
                gen[i] += .002 * (g - gen[i])
    def corregidos(j):
        (x, y), (mh, ma) = (tuple(map(math.log, v)) for v in (goles(j), liga.get(j["torneo"], gen)))
        return (math.exp(.0173 + .6432 * x - .2606 * y + .4169 * mh), math.exp(.1772 + .5885 * y - .3121 * x + .2506 * ma))
    return corregidos

def goles_casas(c):
    """Goles esperados de cada equipo que explican las cuotas de la casa (quién gana y total de goles)."""
    def buscar(f, meta, a, b):   # f crece
        for _ in range(25):
            m = (a + b) / 2
            a, b = (m, b) if f(m) < meta else (a, m)
        return (a + b) / 2
    total = buscar(lambda t: 1 - sum(math.exp(-t) * t ** i / math.factorial(i) for i in range(int(c[3]) + 1)), c[4], .3, 8)
    def ventaja(d):
        m = poisson((total + d) / 2, (total - d) / 2)
        return sum(p if i > k else -p if i < k else 0 for (i, k), p in m.items())
    d = buscar(ventaja, c[0] - c[2], .1 - total, total - .1)
    return (total + d) / 2, (total - d) / 2

def lado_de(sub, h, a):
    """L, E o V según a quién nombra el mercado: «Everton wins 1st Half», «Tie», «Arsenal wins by more than 1.5 goals»."""
    nombre = re.split(r" wins?\b| (?:1st|2nd) half", sub, flags=re.I)[0]
    return "E" if nombre.lower() in ("tie", "draw") else "L" if coincide(nombre, h) else "V" if coincide(nombre, a) else None

PRIMERA = .445   # parte de los goles que cae en la primera mitad (6.345 partidos de 2026)
# Kalshi, casas y estudio propio, medido con precios de Kalshi de 644 partidos: fuera del ganador, lo propio no añade nada a las casas
PESOS, PESOS_GOLES = (.45, .45, .10), (.50, .50, 0)

def tramos(lh, la):
    """Probabilidad de cada marcador en el partido y en cada mitad."""
    return {t: poisson(lh * w, la * w) for t, w in (("", 1), ("1H", PRIMERA), ("2H", 1 - PRIMERA))}

def esquinas(juegos, h, a):
    """Córners esperados según los últimos 20 partidos con dato de cada equipo."""
    def media(eq):
        v = []
        for j in juegos:
            if j["fin"] and eq in (j["local"], j["visita"]) and None not in j["corners"] and sum(j["corners"]):   # 0-0 = ESPN no tiene el dato
                i = 0 if eq == j["local"] else 1
                v.append((j["corners"][i], j["corners"][1 - i]))
        v = v[-20:]
        return (sum(x for x, _ in v) / len(v), sum(y for _, y in v) / len(v)) if len(v) >= 8 else None
    x, y = media(h), media(a)
    return (x[0] + y[1] + y[0] + x[1]) / 2 if x and y else None

def prob_corners(cor, linea, tipo_linea):
    """Probabilidad del SÍ. Kalshi usa «greater_or_equal» en «9+ corners»: el 9 también gana."""
    minimo = math.ceil(linea) if tipo_linea == "greater_or_equal" else math.floor(linea) + 1
    return 1 - sum(math.exp(-cor) * cor ** i / math.factorial(i) for i in range(minimo))

def resumen(j, juegos, goles, n, aprendido=None, totales=None):
    """Probabilidades del modelo para un partido: (la más alta, su tarjeta)."""
    h, a = j["local"], j["visita"]
    if n.get(h, 0) < 10 or n.get(a, 0) < 10:
        return None
    lh, la = goles(j)
    m = poisson(lh, la)
    res = {f"Gana {h}": prob(m, lambda i, x: i > x), "Empate": prob(m, lambda i, x: i == x), f"Gana {a}": prob(m, lambda i, x: x > i)}
    if aprendido:
        res = dict(zip(res, aprendido))
    lh, la = (totales or goles)(j)
    c, origen = j.get("cuotas"), "Solo datos de equipos (sin Kalshi)"
    if c:   # las casas aciertan más que el cálculo propio (6.346 partidos)
        res = {k: .8 * x + .2 * p for (k, p), x in zip(res.items(), c)}
        (lh, la), origen = goles_casas(c), "Datos de equipos y casas de apuestas (sin Kalshi)"
    m = poisson(lh, la)
    over, btts = prob(m, lambda i, x: i + x > 2.5), prob(m, lambda i, x: i > 0 and x > 0)
    opciones = dict(res)
    opciones["Más de 2.5 goles" if over >= .5 else "Menos de 2.5 goles"] = max(over, 1 - over)
    opciones["Ambos anotan: " + ("sí" if btts >= .5 else "no")] = max(btts, 1 - btts)
    texto = f"<em>{origen}:</em><br>" + "<br>".join(f"{html.escape(k)}: {v:.0%}" for k, v in res.items())
    texto += f"<br>Goles esperados {lh + la:.1f} · más de 2.5: {over:.0%} · ambos anotan: {btts:.0%}"
    cor = esquinas(juegos, h, a)
    if cor:
        acum, t = [], 0
        for k in range(31):
            t += math.exp(-cor) * cor ** k / math.factorial(k)
            acum.append(t)
        bajo = next(k for k, v in enumerate(acum) if v >= .15)
        alto = next(k for k, v in enumerate(acum) if v >= .85)
        texto += f"<br><strong>Córners:</strong> esperados {cor:.1f}, rango probable {bajo}–{alto}"
        for linea in (7.5, 8.5, 9.5, 10.5):
            texto += f"<br>Más de {linea}: {1 - acum[int(linea)]:.0%} · menos: {acum[int(linea)]:.0%}"
        mas = 1 - acum[int(cor)]
        opciones[f"{'Más' if mas >= .5 else 'Menos'} de {int(cor) + .5} córners"] = max(mas, 1 - mas)
    else:
        texto += "<br>Córners: sin datos suficientes"
    mejor = max(opciones, key=opciones.get)
    partido = html.escape(f"{a} @ {h}")
    return opciones[mejor], (f'<details data-k="{partido}">'
            f"<summary><b>{opciones[mejor]:.0%}</b>{html.escape(mejor)}<small>{partido} · "
            f"{j['fecha']:%d/%m}</small></summary><p>{texto}</p></details>")

def analizar(eventos, juegos, INFO, LOGOS):
    goles, n, prueba, muestras = modelo(juegos)
    totales = goles_totales(juegos, goles)
    proximos = {}
    for j in juegos:
        if j["pre"] and n.get(j["local"], 0) >= 10 and n.get(j["visita"], 0) >= 10:
            m = poisson(*goles(j))
            proximos[id(j)] = [prob(m, lambda i, k: i > k), prob(m, lambda i, k: i == k), prob(m, lambda i, k: i < k)]
    aprendido, nota = aprende.futbol(juegos, muestras, proximos)
    ahora, filas, tarjetas = datetime.now(timezone.utc), [], []
    por_codigo, candidatos = {}, []   # eventos por código de partido, y los que son "quién gana" con empate
    for e in eventos:
        partes = e.get("event_ticker", "").split("-")
        if len(partes) > 1:
            por_codigo.setdefault(partes[1], []).append(e)
        subs = [m.get("yes_sub_title", "") for m in e.get("markets", [])]
        if e.get("series_ticker", "").endswith("GAME") and any(s.lower() in ("tie", "draw") for s in subs):
            candidatos.append((partes, subs))
    for j in juegos:
        if not (j["pre"] and ahora < j["fecha"] < ahora + timedelta(days=3)):
            continue
        h, a = j["local"], j["visita"]
        tarjeta = resumen(j, juegos, goles, n, aprendido.get(id(j)), totales)
        if tarjeta:
            LOGOS[h], LOGOS[a] = j["logos"]
            tarjetas.append(tarjeta)
        codigo, partido = None, f"{a} @ {h}"
        dias = {(j["fecha"] + timedelta(hours=x)).strftime("%y%b%d").upper() for x in (-12, 0, 2)}
        for partes, subs in candidatos:
            if partes[1][:7] in dias and any(coincide(s, h) for s in subs) and any(coincide(s, a) for s in subs):
                codigo = partes[1]
                break
        if not codigo:
            continue
        m = poisson(*goles(j))
        lh, la = totales(j)
        fiable = n.get(h, 0) >= 10 and n.get(a, 0) >= 10
        LOGOS[h], LOGOS[a] = j["logos"]
        cor = esquinas(juegos, h, a)
        c = j.get("cuotas")
        casas = goles_casas(c) if c else None
        propios, de_casas = tramos(lh, la), tramos(*casas) if casas else {}
        for e in por_codigo.get(codigo, []):
            serie = e.get("series_ticker", "")
            for k in e.get("markets", []):
                bid, ask = float(k.get("yes_bid_dollars") or 0), float(k.get("yes_ask_dollars") or 0)
                if not 0 < ask < 1 or ask - bid > .1:
                    continue
                sub, linea, p, pc, tipo, mide = k.get("yes_sub_title", ""), k.get("floor_strike"), None, None, serie, None
                pick = f"{k.get('title') or e.get('title', '')} → SÍ: {sub}"
                tiempo = "1H" if "1H" in serie else "2H" if "2H" in serie else ""
                nombre = {"": "", "1H": "1ª mitad · ", "2H": "2ª mitad · "}[tiempo]
                lado = lado_de(sub, h, a)
                cond, usa = None, False
                if serie.endswith("TCORNERS"):
                    tipo = "Córners de un equipo"   # sin modelo: cor suma los córners de los dos equipos
                elif serie.endswith("CORNERS"):
                    if linea is not None and cor and not tiempo:
                        p, tipo = prob_corners(cor, float(linea), k.get("strike_type")), "Córners"
                        mide = "", "CORNERS", None, float(linea) - .5 * (k.get("strike_type") == "greater_or_equal")
                elif serie.endswith(("GAME", "1H", "2H")) and lado:
                    cond = {"E": lambda i, x: i == x, "L": lambda i, x: i > x, "V": lambda i, x: x > i}[lado]
                    tipo = nombre + ("Empate" if lado == "E" else "GAME" if tiempo else "Partido · GAME")
                    mide = tiempo, "GAME", lado, 0
                    if not tiempo:
                        if lado != "E":
                            pick = f"Gana {h if lado == 'L' else a} → SÍ: {h if lado == 'L' else a}"
                        orden = "LEV".index(lado)
                        p = prob(m, cond)
                        if id(j) in aprendido:
                            p, usa = aprendido[id(j)][orden], True
                        pc, cond = c[orden] if c else None, None
                elif serie.endswith("TOTAL") and "TEAM" not in serie and linea is not None:
                    cond, tipo = lambda i, x: i + x > float(linea), nombre + "Total de goles"
                    mide = tiempo, "TOTAL", None, float(linea)
                elif serie.endswith("BTTS"):
                    cond, tipo = lambda i, x: i > 0 and x > 0, nombre + "Ambos anotan"
                    mide = tiempo, "BTTS", None, 0
                elif serie.endswith("SPREAD") and lado in ("L", "V") and linea is not None:
                    cond, tipo = (lambda i, x: i - x > float(linea)) if lado == "L" else (lambda i, x: x - i > float(linea)), nombre + "Margen"
                    mide = tiempo, "SPREAD", lado, float(linea)
                if cond:
                    p, pc = prob(propios[tiempo], cond), prob(de_casas[tiempo], cond) if de_casas else None
                if not fiable:
                    p = pc   # equipo con poco historial: solo sirven las casas
                mid = (bid + ask) / 2
                propio = p
                if pc is not None and not serie.endswith("GAME"):
                    p = pc   # en goles, mitades y margen las casas aciertan más que el cálculo propio
                fila = dict(liga="Fútbol", fecha=j["fecha"], partido=partido, tipo=tipo, pick=pick, p=mid if p is None else p,
                            mid=mid, precio=ask, v=None, modelo=p is not None, ticker=k.get("ticker"), aprendido=usa, mide=mide)
                if pc is not None:
                    fila.update(experto=True, datos=propio, casas=pc, ia=None, pesos=PESOS if serie.endswith("GAME") else PESOS_GOLES)
                filas.append(fila)
        INFO[("Fútbol", j["fecha"], partido)] = (f"<p>{html.escape(j['torneo'])} · goles esperados {html.escape(h)} {lh:.2f} – "
                                                f"{la:.2f} {html.escape(a)}"
                                                + (f" · córners esperados {cor:.1f}" if cor else "") + "</p>" + "".join(
            f"<p><strong>{html.escape(eq)}</strong><br>Últimos 5: {forma(juegos, eq)}</p>" for eq in (h, a)))
    INFO["fut"] = "".join(t for _, t in sorted(tarjetas, key=lambda x: -x[0]))
    calidad = "<p>Fútbol: datos insuficientes.</p>"
    if prueba:
        calidad = (f"<ul><li><strong>Fútbol (90 minutos)</strong><small>{len(prueba)} partidos · acierto del resultado "
                   f"{sum(ok for _, ok in prueba) / len(prueba):.0%} · Brier 3 opciones {sum(b for b, _ in prueba) / len(prueba):.3f} "
                   "(0.667 = azar)</small></li></ul>")
    return filas, juegos, calidad + nota

def forma(juegos, equipo):
    r = []
    for j in juegos:
        if j["fin"] and equipo in (j["local"], j["visita"]):
            yo, otro = ("home", "away") if equipo == j["local"] else ("away", "home")
            d = j["marc"][yo][0] - j["marc"][otro][0]
            r.append("G" if d > 0 else "E" if d == 0 else "P")
    return " ".join(r[-5:]) or "sin datos"
