"""Dos cuentas simuladas de $1.000 con los precios reales de Kalshi y Polymarket EE. UU., sin dinero real.

Principal (principal.json): cada compra usa entre el 20% y el 50% del capital, como pidió el dueño de la app.
Medición (medicion.json): muchas compras pequeñas, con la mitad del capital en juego como máximo, para saber qué mercados funcionan.
No aparecen en la app: las lee la oficina del proyecto."""
import math
from datetime import datetime, timedelta, timezone
import poly, red

RUTA, FUERTE = "simulacion/medicion.json", "simulacion/principal.json"
API = "https://api.elections.kalshi.com/trade-api/v2/markets"
CAPITAL, RIESGO = 1000.0, .5           # capital inicial y parte máxima en juego a la vez
VENTAJA = .005                        # la app ve al menos medio punto más de lo que cuesta, comisión incluida
PARTE = {"ventaja": .03, "prueba": .015}   # parte del capital en cada compra
POR_PARTIDO, HORAS = 3, 36            # compras por partido y antelación máxima
MINIMA, MAXIMA = .2, .5               # parte del capital en cada compra de la cuenta principal
PEOR = -.005                          # la principal compra si cuesta, como mucho, medio punto más de lo que ve la app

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
    listos = [x for x in c["abiertas"] if datetime.fromisoformat(x["f"]) < ahora - timedelta(hours=1)]
    tickers = sorted({x["ticker"] for x in listos})
    pagos = {}
    for i in range(0, len(tickers), 100):
        for m in pedir(API, {"tickers": ",".join(tickers[i:i + 100]), "limit": 200}).get("markets", []):
            if m.get("result") in ("yes", "no"):
                pagos[m["ticker"]] = float(m["result"] == "yes")
            elif m.get("result") == "scalar" and m.get("settlement_value_dollars") not in (None, ""):
                pagos[m["ticker"]] = float(m["settlement_value_dollars"])   # empate o partido cancelado
    for x in listos:
        if x["ticker"] in pagos:
            pago = pagos[x["ticker"]] if x["si"] else 1 - pagos[x["ticker"]]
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
    c = red.leer_json(ruta, None) or dict(inicio=ahora.isoformat(), capital=CAPITAL, libre=CAPITAL, abiertas=[], cerradas=[], curva=[])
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
    return pasada(FUERTE, comprar_fuerte, filas, final, ahora), pasada(RUTA, comprar, filas, final, ahora)
