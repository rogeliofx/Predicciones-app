"""Siete cuentas simuladas, casi todas de $1.000, con los precios reales de Kalshi y Polymarket EE. UU., sin dinero real.

Principal (principal.json): cada compra usa entre el 20% y el 50% del capital, como pidió el dueño de la app.
Medición (medicion.json): muchas compras pequeñas, con la mitad del capital en juego como máximo, para saber qué mercados funcionan.
Combos (combos.json): combos de 2 o 3 partidos muy probables que, si aciertan, cobran cerca del doble de lo puesto. Su precio es una estimación.
Ideas (ideas.json): reglas fijas sobre favoritos, escritas antes de jugarse los partidos, para comprobarlas con partidos nuevos.
Límite (limite.json): no compra al momento; deja órdenes al mejor precio de compra, donde la app ve margen, y solo cuenta las que se habrían llenado.
Escaleras (escalera_a.json y escalera_b.json): empiezan con $200, reinvierten lo cobrado hasta 4 escalones y vuelven a empezar. Las reglas no se cambian a mitad.
No aparecen en la app: las lee la oficina del proyecto."""
import itertools, math, re
from datetime import datetime, timedelta, timezone
import combos_dia, poly, red

RUTA, FUERTE, COMBOS, IDEAS, LIMITE, ESCALERA_A, ESCALERA_B = (f"simulacion/{n}.json" for n in ("medicion", "principal", "combos", "ideas", "limite", "escalera_a", "escalera_b"))
API = "https://api.elections.kalshi.com/trade-api/v2/markets"
CAPITAL, RIESGO = 1000.0, .5           # capital inicial y parte máxima en juego a la vez
VENTAJA = .005                        # la app ve al menos medio punto más de lo que cuesta, comisión incluida
PARTE = {"ventaja": .03, "prueba": .015}   # parte del capital en cada compra
POR_PARTIDO, HORAS = 3, 36            # compras por partido y antelación máxima
MINIMA, MAXIMA = .2, .5               # parte del capital en cada compra de la cuenta principal
PEOR = -.005                          # la principal compra si cuesta, como mucho, medio punto más de lo que ve la app
COBRO, PROBABLE = (1.9, 2.25), .7     # lo que cobra un combo por cada dólar puesto (se busca el doble) y lo mínimo que la app da a cada partido
# reglas en prueba desde el 2027-01-02 con favoritos de 70¢ o más: (nombre, liga, diferencia de puntos, lado). No cambiarlas a mitad de la prueba.
REGLAS = [("NFL: el favorito gana por 7 o más", "NFL", (6.5, 8.5), True),
          ("NBA: el favorito gana por 10 o más", "NBA", (9.5, 10.5), True),
          ("NBA: el favorito no gana por 20 o más", "NBA", (19.5, 22), False),
          ("Fútbol: el favorito gana por 2 o más", "Fútbol", (1.5, 1.5), True),
          ("Fútbol: el favorito no gana por 2 o más", "Fútbol", (1.5, 1.5), False)]
FAVORITO, PARTE_IDEA, ANTES = .7, .02, 130   # precio mínimo del favorito, parte del capital inicial y minutos antes del partido
ESPERA, MARGEN, ORDENES, PARTE_LIMITE = .0175, .01, 20, .02   # comisión de una orden que espera (tabla de Kalshi, julio de 2026), margen mínimo, órdenes a la vez y parte del valor
BASE, ESCALONES, A_LA_VEZ = 200.0, 4, 5   # dinero con el que empieza cada escalera, escalones y escaleras a la vez
COBRO_A, PRECIO_B = (2.0, 2.3), (.44, .47)   # A: cobro de cada combo por dólar; B: precio de la orden límite

def comision(sitio, n, precio, tasa):
    c = (.07 if sitio == "Kalshi" else tasa) * n * precio * (1 - precio)
    return math.ceil(round(c * 100, 6)) / 100   # al centavo de arriba

def mejor_sitio(f):
    """(sitio, precio, tasa) donde esta fila sale más barata con la comisión."""
    v = [(poly.costo_kalshi(f["precio"]), "Kalshi", f["precio"], .07)]
    if f.get("poly"):
        v.append((poly.costo_poly(f["poly"]["precio"], f["poly"]["tasa"]), "Polymarket", f["poly"]["precio"], f["poly"]["tasa"]))
    return min(v)

def en_juego(c):
    return sum(x["pagado"] for x in c["abiertas"])

def valor(c):
    """Dinero libre más lo pagado por lo que sigue abierto."""
    return c["libre"] + en_juego(c)

def cerrar(c, ahora, pedir=red.pedir):
    """Cobra lo que Kalshi ya liquidó. Lo comprado en Polymarket se resuelve con el mismo mercado en Kalshi."""
    lados = lambda x: x.get("piernas") or [dict(t=x["ticker"], f=x["f"])]   # un combo tiene un mercado por partido
    empezo = lambda p: datetime.fromisoformat(p["f"]) < ahora - timedelta(hours=1)
    tickers = sorted({p["t"] for x in c["abiertas"] for p in lados(x) if empezo(p)})
    pagos = {}
    for i in range(0, len(tickers), 100):
        for m in pedir(API, {"tickers": ",".join(tickers[i:i + 100]), "limit": 200}).get("markets", []):
            if m.get("result") in ("yes", "no"):
                pagos[m["ticker"]] = float(m["result"] == "yes")
            elif m.get("result") == "scalar" and m.get("settlement_value_dollars") not in (None, ""):
                pagos[m["ticker"]] = float(m["settlement_value_dollars"])   # empate o partido cancelado
    for x in c["abiertas"]:
        v = [pagos.get(p["t"]) for p in lados(x)]
        pago = 0.0 if x.get("piernas") and 0.0 in v else None if None in v else math.prod(v)   # un combo se pierde con un solo fallo
        if pago is not None:
            pago = pago if x["si"] else 1 - pago
            x.update(pago=pago, cobrado=round(pago * x["n"], 2), cerrada=ahora.isoformat())
            x["resultado"] = round(x["cobrado"] - x["pagado"], 2)
            c["libre"] = round(c["libre"] + x["cobrado"], 2)
            c["cerradas"].append(x)
    c["abiertas"] = [x for x in c["abiertas"] if "pago" not in x]

def candidatas(filas, final, ahora, desde, hasta):
    """[(ventaja, sitio, precio, tasa, fila)] de los próximos partidos con análisis propio, de la mejor a la peor."""
    v = []
    for f in filas:
        if not f.get("ticker") or f.get("equipos") is None or not ahora + timedelta(minutes=10) < f["fecha"] < ahora + timedelta(hours=HORAS):
            continue
        costo, sitio, precio, tasa = mejor_sitio(f)
        if desde <= precio <= hasta:
            v.append((final(f) - costo, sitio, precio, tasa, f))
    return sorted(v, key=lambda o: -o[0])

def anotar(c, f, sitio, n, precio, pagado, p, motivo, ahora):
    c["abiertas"].append(dict(ticker=f["ticker"], si="→ SÍ:" in f["pick"], pick=f["pick"], l=f["liga"], t=f["tipo"], g=f["partido"], f=f["fecha"].isoformat(),
                              sitio=sitio, precio=round(precio, 4), n=n, pagado=pagado, p=round(p, 4), m=round(f["mid"], 4),
                              motivo=motivo, v=ahora.isoformat()))
    c["libre"] = round(c["libre"] - pagado, 2)

def en_venta(f, pedir=red.pedir):
    """(precio, contratos a la venta) ahora mismo en Kalshi para el lado de esta fila."""
    m = (pedir(API, {"tickers": f["ticker"], "limit": 1}).get("markets") or [{}])[0]
    si = "→ SÍ:" in f["pick"]
    oferta, cuantos = (m.get("yes_ask_dollars"), m.get("yes_ask_size_fp")) if si else (m.get("no_ask_dollars"), m.get("yes_bid_size_fp"))
    return float(oferta or 0), int(float(cuantos or 0))

def parte_fuerte(p):
    """Del 20% al 50% del capital: más cuanto más probable lo ve la app (55% o menos, el mínimo; 90% o más, el máximo)."""
    return MINIMA + (MAXIMA - MINIMA) * max(0, min(1, (p - .55) / .35))

def comprar_fuerte(c, filas, final, ahora, pedir=red.pedir):
    """Pocas compras grandes: una por partido, del lado que la app ve más probable, y variando el tipo de mercado."""
    veces = {}
    for x in c["abiertas"] + c["cerradas"]:
        veces[x["l"], x["t"]] = veces.get((x["l"], x["t"]), 0) + 1
    partidos = {(x["g"], x["f"]) for x in c["abiertas"] + c["cerradas"]}
    opciones = [o for o in candidatas(filas, final, ahora, .5, .92) if o[0] >= PEOR]
    while opciones and c["libre"] >= MINIMA * valor(c) and valor(c) >= 1:
        opciones.sort(key=lambda o: .002 * veces.get((o[4]["liga"], o[4]["tipo"]), 0) - o[0])
        _, sitio, precio, tasa, f = opciones.pop(0)
        if (f["partido"], f["fecha"].isoformat()) in partidos:
            continue
        p, hay = final(f), None
        if sitio == "Kalshi":   # compras grandes: se mira el precio de este momento y cuántos contratos hay a la venta
            precio, hay = en_venta(f, pedir)
            if not .5 <= precio <= .92 or p - poly.costo_kalshi(precio) < PEOR:
                continue
        tope = min(parte_fuerte(p) * valor(c), c["libre"])
        n = int(tope / precio)
        while n and n * precio + comision(sitio, n, precio, tasa) > tope + 1e-9:
            n -= 1
        n = n if hay is None else min(n, hay)
        pagado = round(n * precio + comision(sitio, n, precio, tasa), 2)
        if not n or pagado < MINIMA * valor(c) - 2:   # menos de un 20%, salvo el redondeo a contratos enteros
            continue
        anotar(c, f, sitio, n, precio, pagado, p, "ventaja" if p - pagado / n >= VENTAJA else "sin ventaja", ahora)
        partidos.add((f["partido"], f["fecha"].isoformat()))
        veces[f["liga"], f["tipo"]] = veces.get((f["liga"], f["tipo"]), 0) + 1

def comprar_combos(c, filas, final, ahora, permitidos=None):
    """Combos de 2 o 3 partidos distintos, todos muy probables, que cobren cerca del doble de lo puesto; primero el mejor según la app. Cada uno usa el 20% del capital."""
    for o in combos_posibles(filas, final, ahora, permitidos):
        if c["libre"] < MINIMA * valor(c) or valor(c) < 1:
            break
        anotar_combo(c, o, MINIMA * valor(c), ahora)

def combos_posibles(filas, final, ahora, permitidos, cobra=COBRO, partidos=(2, 3)):
    """[(media por cada $100, sitio, costo, medidas, partes)], del mejor al peor según la app."""
    pronto = [f for f in filas if ahora + timedelta(minutes=10) < f["fecha"] < ahora + timedelta(hours=HORAS)]
    por_partido = {}
    for p in combos_dia.candidatas(pronto, final, permitidos):
        por_partido.setdefault((p["g"], p["f"]), []).append(p)
    valor_de = lambda p: p["app"] / p["precio"]
    # la mejor de cada partido en tres niveles de precio, para poder llegar al doble con 2 o con 3 partidos
    lista = [p for v in por_partido.values() for a, b in ((.65, .75), (.75, .83), (.83, .93))
             for p in sorted((p for p in v if p["app"] >= PROBABLE and a <= p["precio"] < b), key=valor_de, reverse=True)[:1]]
    lista = sorted(lista, key=valor_de, reverse=True)[:60]
    posibles = []
    for n in partidos:
        for k in itertools.combinations(lista, n):
            if len({(p["g"], p["f"]) for p in k}) < n or not .4 <= math.prod(p["precio"] for p in k) <= .6:
                continue
            m = combos_dia.medir(k)
            sitio, cobro = combos_dia.cobros(k, m)[0]
            if cobra[0] <= cobro / 100 <= cobra[1]:
                posibles.append((m["app"] * cobro - 100, sitio, 100 / cobro, m, k))
    return sorted(posibles, key=lambda o: -o[0])

def anotar_combo(c, o, dinero, ahora, **mas):
    """Compra un combo con ese dinero, si ninguno de sus partidos está ya en otro combo abierto. Devuelve si lo compró."""
    media, sitio, costo, m, k = o
    usados = {(p["g"], p["f"]) for x in c["abiertas"] for p in x["piernas"]}
    nombre, n = "+".join(sorted(p["t"] for p in k)), int(dinero / costo)
    if not n or nombre in {x["ticker"] for x in c["abiertas"] + c["cerradas"]} or any((p["g"], p["f"]) in usados for p in k):
        return False
    k = sorted(k, key=lambda p: p["f"])
    pagado = round(n * costo, 2)
    c["abiertas"].append(dict(ticker=nombre, si=True, pick="", l="Combo", t=f"{len(k)} partidos", g=" + ".join(p["g"] for p in k), f=k[-1]["f"],
                              piernas=[{q: p[q] for q in ("t", "n", "g", "l", "f", "app", "precio")} for p in k], sitio=sitio, precio=round(costo, 4), n=n,
                              pagado=pagado, p=round(m["app"], 4), m=round(m["kalshi"], 4), media=round(media, 1), motivo="combo", v=ahora.isoformat(), **mas))
    c["libre"] = round(c["libre"] - pagado, 2)
    return True

def comprar_ideas(c, filas, final, ahora):
    """Una compra pequeña, siempre igual, por partido y regla, poco antes de empezar y solo en Kalshi."""
    hechas = {(x["motivo"], x["g"], x["f"]) for x in c["abiertas"] + c["cerradas"]}
    precios = {}
    for f in filas:   # {(liga, partido y equipo): {línea: {lado: fila}}}; la línea 0 es ganar el partido
        m = re.fullmatch(r"KX\w+?(GAME|SPREAD)-(\w+-[A-Z]+)(\d*)", f.get("ticker") or "")
        if m and f["tipo"] in ("Partido · GAME", "Partido · SPREAD", "Margen") and bool(m[3]) == (m[1] == "SPREAD") and ahora + timedelta(minutes=10) < f["fecha"] < ahora + timedelta(minutes=ANTES):
            precios.setdefault((f["liga"], m[2]), {}).setdefault(int(m[3]) - .5 if m[3] else 0, {})["→ SÍ:" in f["pick"]] = f
    for (liga, _), lineas in sorted(precios.items()):
        gana = lineas.get(0, {}).get(True)
        if not gana or not FAVORITO <= gana["precio"] < 1:
            continue
        for lados in lineas.values():   # en fútbol la app solo trae el SÍ: comprar el NO cuesta 1 menos lo que pagan por el SÍ
            if True in lados and False not in lados:
                f = lados[True]
                lados[False] = dict(f, pick=f["pick"].replace("→ SÍ:", "→ NO:"), precio=round(1 - 2 * f["mid"] + f["precio"], 4), mid=1 - f["mid"], contrario=f)
        for nombre, de, (desde, hasta), si in REGLAS:
            f = next((lineas[k][si] for k in sorted(lineas) if k and desde <= k <= hasta and si in lineas[k] and .01 < lineas[k][si]["precio"] < .99), None)
            if de != liga or not f or (nombre, f["partido"], f["fecha"].isoformat()) in hechas:
                continue
            tope = min(PARTE_IDEA * c["capital"], c["libre"])
            n = int(tope / f["precio"])
            while n and n * f["precio"] + comision("Kalshi", n, f["precio"], .07) > tope + 1e-9:
                n -= 1
            if n:
                anotar(c, f, "Kalshi", n, f["precio"], round(n * f["precio"] + comision("Kalshi", n, f["precio"], .07), 2), 1 - final(f["contrario"]) if "contrario" in f else final(f), nombre, ahora)

def llenar(c, ahora, pedir=red.pedir):
    """Revisa las órdenes de la pasada anterior. Una orden se llena si después se vendió a su precio o menos todo lo que tenía delante y lo suyo. Las demás se cancelan."""
    for o in c.pop("ordenes", []):
        hasta = min(ahora, datetime.fromisoformat(o["f"]))
        d = pedir(API + "/trades", {"ticker": o["ticker"], "limit": 1000, "min_ts": int(datetime.fromisoformat(o["v"]).timestamp()) + 1, "max_ts": int(hasta.timestamp())})
        lado, otro = ("yes", "no") if o["si"] else ("no", "yes")
        vendido = sum(float(t["count_fp"]) for t in d.get("trades", []) if t["taker_side"] == otro and float(t[lado + "_price_dollars"]) <= o["precio"] + 1e-9)
        c["puestas"] = c.get("puestas", 0) + 1
        if vendido >= o["delante"] + o["n"] and o["pagado"] <= c["libre"]:
            c["abiertas"].append({k: v for k, v in o.items() if k != "delante"})
            c["libre"] = round(c["libre"] - o["pagado"], 2)

def ordenes(c, filas, final, ahora, pedir, rango, margen, cuantas):
    """[(fila, sí, precio, contratos delante)] para órdenes al mejor precio de compra de Kalshi, una por partido, de más a menos margen según la app."""
    gana = lambda f, p: final(f) - p - ESPERA * p * (1 - p)
    v, partidos, elegidas = [], {(x["g"], x["f"]) for x in c["abiertas"]}, []
    for f in filas:
        if not f.get("ticker") or f.get("equipos") is None or not ahora + timedelta(minutes=15) < f["fecha"] < ahora + timedelta(hours=HORAS):
            continue
        p = 2 * f["mid"] - f["precio"]
        # con más de 4 centavos entre compra y venta casi nadie opera y la orden no se llenaría
        if rango[0] - 1e-9 <= p <= rango[1] + 1e-9 and f["precio"] - f["mid"] <= .02 + 1e-9 and gana(f, p) >= margen and abs(f["equipos"] - f["mid"]) <= .15:
            v.append((final(f) - p, f))
    for _, f in sorted(v, key=lambda o: -o[0]):
        if (f["partido"], f["fecha"].isoformat()) not in partidos and len(elegidas) < cuantas:
            partidos.add((f["partido"], f["fecha"].isoformat())); elegidas.append(f)
    vivos = {m["ticker"]: m for m in pedir(API, {"tickers": ",".join(f["ticker"] for f in elegidas), "limit": 200}).get("markets", [])} if elegidas else {}
    salida = []
    for f in elegidas:
        m, si = vivos.get(f["ticker"], {}), "→ SÍ:" in f["pick"]
        p = float(m.get("yes_bid_dollars") or 0) if si else 1 - float(m.get("yes_ask_dollars") or 1)
        if rango[0] - 1e-9 <= p <= rango[1] + 1e-9 and gana(f, p) >= margen:
            salida.append((f, si, p, float(m.get("yes_bid_size_fp" if si else "yes_ask_size_fp") or 0)))
    return salida

def ordenar(c, o, dinero, final, ahora, motivo, **mas):
    """Deja anotada una orden de práctica con ese dinero como máximo."""
    f, si, p, delante = o
    costo = lambda n: round(n * p + math.ceil(round(ESPERA * n * p * (1 - p) * 100, 6)) / 100, 2)
    n = int(dinero / p)
    while n and costo(n) > dinero + 1e-9:
        n -= 1
    if n:
        c["ordenes"].append(dict(ticker=f["ticker"], si=si, pick=f["pick"], l=f["liga"], t=f["tipo"], g=f["partido"], f=f["fecha"].isoformat(), sitio="Kalshi", precio=round(p, 4),
                                 n=n, pagado=costo(n), p=round(final(f), 4), m=round(f["mid"], 4), motivo=motivo, v=ahora.isoformat(), delante=delante, **mas))

def comprar_limite(c, filas, final, ahora, pedir=red.pedir):
    """Órdenes donde la app ve al menos un punto de margen con la comisión reducida."""
    llenar(c, ahora, pedir)
    c["ordenes"] = []
    for o in ordenes(c, filas, final, ahora, pedir, (.15, .9), MARGEN, ORDENES):
        ordenar(c, o, PARTE_LIMITE * valor(c), final, ahora, "orden límite")

def avanzar(c, retira):
    """Pone al día cada escalera con su última apuesta y abre nuevas de $200 hasta tener 5 en marcha. "retira" es la parte que se guarda tras cada acierto."""
    escaleras = c.setdefault("escaleras", [])
    for e in escaleras:
        x = next((x for x in c["cerradas"] if (x["esc"], x["paso"]) == (e["id"], e["paso"])), None) if e["estado"] == "viva" else None
        if not x:
            continue
        cobrado = e["dinero"] - x["pagado"] + x["cobrado"]   # lo que no se usó, por comprar contratos enteros, más lo cobrado
        if x["cobrado"] < x["pagado"]:
            e.update(estado="fallida", dinero=0.0, guardado=round(e["guardado"] + cobrado, 2))
        else:
            fin = e["paso"] == ESCALONES
            guarda = cobrado if fin else cobrado * retira
            e.update(estado="completa" if fin else "viva", paso=e["paso"] + (not fin), dinero=round(cobrado - guarda, 2), guardado=round(e["guardado"] + guarda, 2), aciertos=e["aciertos"] + 1)
    while sum(e["estado"] == "viva" for e in escaleras) < A_LA_VEZ:
        escaleras.append(dict(id=len(escaleras) + 1, paso=1, dinero=BASE, guardado=0.0, aciertos=0, estado="viva"))
        c["capital"], c["libre"] = round(c["capital"] + BASE, 2), round(c["libre"] + BASE, 2)   # dinero nuevo

def libres(c):
    """Escaleras que esperan su próxima apuesta."""
    ocupadas = {x["esc"] for x in c["abiertas"]}
    return [e for e in c["escaleras"] if e["estado"] == "viva" and e["id"] not in ocupadas]

def comprar_escalera_a(c, filas, final, ahora, permitidos=None):
    """La escalera de Rogelio: un combo de 3 partidos muy probables que cobre 2 veces o más, y reinvertir todo."""
    avanzar(c, 0)
    espera = libres(c)
    for o in combos_posibles(filas, final, ahora, permitidos, COBRO_A, (3,)) if espera else []:
        if not espera:
            break
        if anotar_combo(c, o, espera[0]["dinero"], ahora, esc=espera[0]["id"], paso=espera[0]["paso"]):
            espera.pop(0)

def comprar_escalera_b(c, filas, final, ahora, pedir=red.pedir):
    """Una sola apuesta por escalón con orden límite cerca de 46 centavos; tras cada acierto guarda la mitad."""
    llenar(c, ahora, pedir)
    avanzar(c, .5)
    c["ordenes"], espera = [], libres(c)
    for e, o in zip(espera, ordenes(c, filas, final, ahora, pedir, PRECIO_B, -1, len(espera)) if espera else []):
        ordenar(c, o, e["dinero"], final, ahora, "escalera", esc=e["id"], paso=e["paso"])

def comprar(c, filas, final, ahora):
    """Primero lo que tiene ventaja; con el resto, una compra pequeña del tipo de mercado menos probado."""
    opciones = candidatas(filas, final, ahora, .05, .95)
    grupo = lambda l, t: f"{l}|{t}"
    veces, partidos, usados = {}, {}, {x["ticker"] for x in c["abiertas"] + c["cerradas"]}
    for x in c["abiertas"] + c["cerradas"]:
        veces[grupo(x["l"], x["t"])] = veces.get(grupo(x["l"], x["t"]), 0) + 1
        partidos.setdefault((x["g"], x["f"]), set()).add(x["t"])
    def una(o, motivo):
        margen, sitio, precio, tasa, f = o
        ya = partidos.setdefault((f["partido"], f["fecha"].isoformat()), set())
        if f["ticker"] in usados or f["tipo"] in ya or len(ya) >= POR_PARTIDO:
            return False   # no se repite la misma apuesta con otra línea
        tope = min(PARTE[motivo] * valor(c), RIESGO * valor(c) - en_juego(c), c["libre"])
        n = int(tope / precio)
        while n and n * precio + comision(sitio, n, precio, tasa) > tope + 1e-9:
            n -= 1
        if not n:
            return False
        pagado = round(n * precio + comision(sitio, n, precio, tasa), 2)
        anotar(c, f, sitio, n, precio, pagado, final(f), motivo, ahora)
        usados.add(f["ticker"]); ya.add(f["tipo"])
        veces[grupo(f["liga"], f["tipo"])] = veces.get(grupo(f["liga"], f["tipo"]), 0) + 1
        return True
    for o in opciones:
        if o[0] >= VENTAJA:
            una(o, "ventaja")
    por_tipo = {}
    for o in opciones:   # en las pruebas, sin precios extremos: enseñan poco
        if .3 <= o[2] <= .9:
            por_tipo.setdefault(grupo(o[4]["liga"], o[4]["tipo"]), []).append(o)
    sigue = True
    while sigue and en_juego(c) < RIESGO * valor(c) - 1:
        sigue = False
        for g in sorted(filter(por_tipo.get, por_tipo), key=lambda g: (veces.get(g, 0), -por_tipo[g][0][0])):
            while por_tipo[g] and not sigue:
                sigue = una(por_tipo[g].pop(0), "prueba")
            if sigue:
                break

def cierre(c, filas, ahora):
    """Último precio medio antes del partido: comprar más barato que él es la primera señal de acertar."""
    medios = {(f["ticker"], "→ SÍ:" in f["pick"]): f["mid"] for f in filas if f.get("ticker") and f["fecha"] > ahora}
    for x in c["abiertas"]:
        if (x["ticker"], x["si"]) in medios:
            x["cierre"] = round(medios[x["ticker"], x["si"]], 4)

def pasada(ruta, compra, filas, final, ahora):
    capital = 0.0 if ruta in (ESCALERA_A, ESCALERA_B) else CAPITAL   # las escaleras ponen $200 al empezar cada una
    c = red.leer_json(ruta, None) or dict(inicio=ahora.isoformat(), capital=capital, libre=capital, abiertas=[], cerradas=[], curva=[])
    try:
        cerrar(c, ahora)
    except Exception as e:
        print("Simulación: sin resultados nuevos", type(e).__name__, e)
    try:
        compra(c, filas, final, ahora)
    except Exception as e:   # lo ya comprado se guarda igual
        print("Simulación: compra interrumpida", type(e).__name__, e)
    cierre(c, filas, ahora)
    c["actualizada"] = ahora.isoformat()
    punto = [ahora.isoformat()[:13], round(valor(c), 2)]   # uno por hora; solo si cambió
    if not c["curva"] or c["curva"][-1][1] != punto[1]:
        c["curva"].append(punto)
    red.guardar_json(ruta, c)
    return c

def actualizar(filas, final, ahora=None):
    ahora = ahora or datetime.now(timezone.utc)
    def combos(c, filas, final, ahora):
        comprar_combos(c, filas, final, ahora, combos_dia.permitidos([]))
    def escalera_a(c, filas, final, ahora):
        comprar_escalera_a(c, filas, final, ahora, combos_dia.permitidos([]))
    return tuple(pasada(ruta, compra, filas, final, ahora) for ruta, compra in ((FUERTE, comprar_fuerte), (RUTA, comprar), (COMBOS, combos), (IDEAS, comprar_ideas), (LIMITE, comprar_limite), (ESCALERA_A, escalera_a), (ESCALERA_B, comprar_escalera_b)))
