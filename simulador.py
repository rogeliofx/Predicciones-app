"""Cuenta simulada de $300: compra con los precios reales de Kalshi y Polymarket EE. UU., sin dinero real.

Nunca tiene más de la mitad del capital en juego. Sirve para ver qué mercados funcionan con los porcentajes de la app.
FanDuel Predicts no publica sus precios, así que no entra. No aparece en la app: la lee la oficina del proyecto."""
import math
from datetime import datetime, timedelta, timezone
import poly, red

RUTA = "simulacion/cuenta.json"
API = "https://api.elections.kalshi.com/trade-api/v2/markets"
CAPITAL, RIESGO = 300.0, .5           # capital inicial y parte máxima en juego a la vez
VENTAJA = .005                        # la app ve al menos medio punto más de lo que cuesta, comisión incluida
PARTE = {"ventaja": .03, "prueba": .015}   # parte del capital en cada compra
POR_PARTIDO, HORAS = 3, 36            # compras por partido y antelación máxima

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

def comprar(c, filas, final, ahora):
    """Primero lo que tiene ventaja; con el resto, una compra pequeña del tipo de mercado menos probado."""
    opciones = []
    for f in filas:
        if not f.get("ticker") or f.get("equipos") is None or not ahora + timedelta(minutes=10) < f["fecha"] < ahora + timedelta(hours=HORAS):
            continue
        costo, sitio, precio, tasa = mejor_sitio(f)
        if .05 <= precio <= .95:
            opciones.append((final(f) - costo, sitio, precio, tasa, f))
    opciones.sort(key=lambda o: -o[0])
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
        c["abiertas"].append(dict(ticker=f["ticker"], si="→ SÍ:" in f["pick"], pick=f["pick"], l=f["liga"], t=f["tipo"], g=f["partido"], f=f["fecha"].isoformat(),
                                  sitio=sitio, precio=round(precio, 4), n=n, pagado=pagado, p=round(final(f), 4), m=round(f["mid"], 4),
                                  motivo=motivo, v=ahora.isoformat()))
        c["libre"] = round(c["libre"] - pagado, 2)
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

def actualizar(filas, final, ahora=None):
    ahora = ahora or datetime.now(timezone.utc)
    c = red.leer_json(RUTA, None) or dict(inicio=ahora.isoformat(), capital=CAPITAL, libre=CAPITAL, abiertas=[], cerradas=[], curva=[])
    try:
        cerrar(c, ahora)
    except Exception as e:
        print("Simulación: sin resultados nuevos", type(e).__name__, e)
    comprar(c, filas, final, ahora)
    cierre(c, filas, ahora)
    c["actualizada"] = ahora.isoformat()
    punto = [ahora.isoformat()[:13], round(valor(c), 2)]   # uno por hora; solo si cambió
    if not c["curva"] or c["curva"][-1][1] != punto[1]:
        c["curva"].append(punto)
    red.guardar_json(RUTA, c)
    return c
