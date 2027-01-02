"""Estudia mercados de ganador ya liquidados en Kalshi: precio antes del partido contra resultado."""
import json, math, os, time
from datetime import timedelta
import requests
import predictor_deportivo as base

API = "https://api.elections.kalshi.com/trade-api/v2"
RUTA = "docs/estudio.json"

def pedir(path, **params):
    for intento in range(5):
        r = requests.get(API + path, params=params, timeout=30)
        if r.status_code != 429:
            break
        time.sleep(2 ** intento)
    r.raise_for_status()
    time.sleep(.1)
    return r.json()

def liquidados(serie):
    for path, extra in (("/markets", {"status": "settled"}), ("/historical/markets", {})):
        cursor = ""
        while True:
            d = pedir(path, series_ticker=serie, limit=1000, cursor=cursor, **extra)
            yield from d.get("markets", [])
            cursor = d.get("cursor")
            if not cursor:
                break

def precio_previo(serie, ticker, inicio):
    """Último ASK por hora cerrado al menos 30 minutos antes del partido."""
    fin = int((inicio - timedelta(minutes=30)).timestamp())
    respondio = False
    for path in (f"/series/{serie}/markets/{ticker}/candlesticks", f"/historical/markets/{ticker}/candlesticks"):
        try:
            velas = pedir(path, start_ts=fin - 43200, end_ts=fin, period_interval=60).get("candlesticks", [])
        except requests.HTTPError:
            continue
        respondio = True
        for v in reversed(velas):
            a = v.get("yes_ask") or {}
            x = float(a.get("close_dollars") or a.get("close") or 0)
            if 0 < x < 1:
                return x
    if not respondio:
        raise RuntimeError("sin precio: se reintentará")
    return None

def actualizar(juegos_por_liga, maximo=500):
    try:
        with open(RUTA, encoding="utf-8") as fh:
            datos = json.load(fh)
    except FileNotFoundError:
        datos = {}
    errores = []
    for liga, juegos in juegos_por_liga.items():
        serie, nuevos = f"KX{liga}GAME", 0
        try:
            eventos = {}
            for m in liquidados(serie):
                eventos.setdefault(m["event_ticker"], {})[m["ticker"]] = m
            por_dia = {}
            for j in juegos:
                if j["fin"]:
                    por_dia.setdefault((j["fecha"] - timedelta(hours=5)).date(), []).append(j)
            for ev, mercados in sorted(eventos.items(), key=lambda x: str(base.fecha_ticker(x[0])), reverse=True):
                for j in por_dia.get(base.fecha_ticker(ev), []):
                    if not all(any(base.coincide(m.get("yes_sub_title", ""), e) for m in mercados.values())
                               for e in (j["local"], j["visita"])):
                        continue
                    for t, m in mercados.items():
                        if t in datos or m.get("result") not in ("yes", "no") or nuevos >= maximo:
                            continue
                        datos[t] = [liga, j["fecha"].isoformat(), precio_previo(serie, t, j["fecha"]), int(m["result"] == "yes")]
                        nuevos += 1
                    break
        except Exception as e:
            errores.append(f"{liga}: historial de Kalshi incompleto ({type(e).__name__})")
    os.makedirs("docs", exist_ok=True)
    with open(RUTA, "w", encoding="utf-8") as fh:
        json.dump(datos, fh)
    return datos, errores

def medir(filas):
    costos = [p + .07 * p * (1 - p) for _, _, p, _ in filas]
    ganadas, total = sum(g for *_, g in filas), sum(costos)
    roi = sum(g / c - 1 for (*_, g), c in zip(filas, costos)) / len(filas)
    z = (ganadas - total) / math.sqrt(sum(c * (1 - c) for c in costos) or 1)
    return roi, z, ganadas / len(filas)

def analizar(datos):
    """Una franja solo cuenta si gana en el 70% antiguo Y en el 30% más reciente."""
    grupos = {}
    for liga, fecha, precio, gano in datos.values():
        if precio:
            grupos.setdefault((liga, min(int(precio * 10), 9)), []).append((liga, fecha, precio, gano))
    validas, tabla = set(), []
    for (liga, franja), filas in sorted(grupos.items()):
        filas.sort(key=lambda x: x[1])
        n, corte = len(filas), int(len(filas) * .7)
        roi, z, real = medir(filas)
        ok = n >= 200 and z >= 2 and medir(filas[:corte])[0] > 0 and medir(filas[corte:])[0] > 0
        if ok:
            validas.add((liga, franja))
        tabla.append(f"<li><strong>{'✅ ' if ok else ''}{liga} · precio {franja * 10}-{franja * 10 + 10}%</strong>"
                     f"<small>{n} mercados · ganó {real:.0%} · ROI tras comisión {roi:+.1%} · z = {z:+.1f}</small></li>")
    return validas, "".join(tabla)
