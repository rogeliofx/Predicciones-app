"""Control de calidad: guarda cada predicción y la compara con el resultado real de Kalshi."""
import html, json, os
from datetime import datetime, timedelta, timezone
import requests

RUTA = "docs/control.json"
API = "https://api.elections.kalshi.com/trade-api/v2/markets"
PESO_INICIAL, MINIMO = .80, 100   # peso de Kalshi y partidos mínimos para juzgar

def cargar():
    try:
        with open(RUTA, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}

def guardar(h):
    os.makedirs("docs", exist_ok=True)
    with open(RUTA, "w", encoding="utf-8") as fh:
        json.dump(h, fh, ensure_ascii=False)

def liquidar(h, errores):
    limite = (datetime.now(timezone.utc) - timedelta(hours=4)).isoformat()
    abiertos = [t for t, x in h.items() if x["r"] is None and not x.get("nulo") and x["f"] < limite][:1000]
    try:
        for i in range(0, len(abiertos), 100):
            r = requests.get(API, params={"tickers": ",".join(abiertos[i:i + 100]), "limit": 200}, timeout=30)
            r.raise_for_status()
            for m in r.json().get("markets", []):
                if m.get("ticker") not in h:
                    continue
                if m.get("result") in ("yes", "no"):
                    h[m["ticker"]]["r"] = int(m["result"] == "yes")
                elif m.get("result") == "scalar" and m.get("settlement_value_dollars") not in (None, ""):
                    valor = float(m["settlement_value_dollars"])
                    if valor == .5:   # empate: cada lado paga 50¢
                        h[m["ticker"]]["r"] = .5
                    else:   # otro pago parcial (p. ej. partido cancelado): se cierra sin juzgar la predicción
                        h[m["ticker"]]["nulo"] = True
    except Exception as e:
        errores.append(f"Control de calidad sin resultados nuevos ({type(e).__name__})")

def apartado(t, x):
    """Predicciones de fútbol guardadas con un cálculo erróneo: se conservan, pero no cuentan para la nota ni el peso."""
    serie = t.split("-")[0]
    if x["l"] != "Fútbol":
        return False
    if serie.endswith("TCORNERS") or "1H" in serie or "2H" in serie:
        return True   # un solo equipo o un solo tiempo calculados como partido completo
    return serie.endswith("CORNERS") and x.get("calc") != 2   # «9+» calculado como «10+»

def evaluar(h):
    """Por deporte y tipo de mercado: error de la app y de Kalshi, y el mejor peso."""
    grupos = {}
    for t, x in h.items():
        if x["r"] is not None and not apartado(t, x):
            grupos.setdefault((x["l"], x["t"]), []).append(x)
    info = {}
    for clave, v in grupos.items():
        v.sort(key=lambda x: x["f"])
        partidos = len({x["g"] for x in v})
        brier = lambda w, t: sum((w * x["m"] + (1 - w) * x["e"] - x["r"]) ** 2 for x in t) / len(t)
        mejor = lambda t: min((i / 10 for i in range(11)), key=lambda w: brier(w, t))
        # el peso se elige con los primeros 70% y se juzga con los 30% más recientes
        corte = int(len(v) * .7)
        antes, despues = v[:corte] or v, v[corte:] or v
        peso, estado = PESO_INICIAL, "en prueba"
        if partidos >= 2 * MINIMO:
            peso = mejor(antes)
        if partidos >= MINIMO:
            dif = brier(peso, despues) - brier(1, despues)
            # mejora solo si es clara: por partido, más allá de dos errores estándar
            por_partido = {}
            for x in despues:
                d = (peso * x["m"] + (1 - peso) * x["e"] - x["r"]) ** 2 - (x["m"] - x["r"]) ** 2
                por_partido.setdefault(x["g"], []).append(d)
            d = [sum(v_) / len(v_) for v_ in por_partido.values()]
            media = sum(d) / len(d)
            se = (sum((z - media) ** 2 for z in d) / max(len(d) - 1, 1) / len(d)) ** .5
            estado = ("solo Kalshi (los equipos no aportan)" if peso == 1 else
                      "mejora a Kalshi" if dif < -.001 and media + 2 * se < 0
                      else "igual que Kalshi" if dif <= .001 else "no pasa")
        info[clave] = dict(n=len(v), partidos=partidos, app=brier(peso, despues), kalshi=brier(1, despues),
                           equipos=brier(0, despues), peso=peso, estado=estado)
    return info

def aplicar(filas, errores):
    h = cargar()
    liquidar(h, errores)
    info, ahora = evaluar(h), datetime.now(timezone.utc)
    for f in filas:
        x = info.get((f["liga"], f["tipo"]))
        f["peso"] = x["peso"] if x else PESO_INICIAL
        f["estado"] = x["estado"] if x else "en prueba"
        t = f.get("ticker")
        if t and f.get("equipos") is not None and "→ SÍ:" in f["pick"] and f["fecha"] > ahora:
            # m0/p0/v0: primer precio medio, primer precio de compra y cuándo se vieron; m/v: el último antes del partido (casi el cierre).
            # Los registros antiguos sin m0 guardaban en m el primer precio, sin la hora.
            x = h.get(t) or dict(m0=f["mid"], p0=f["precio"], v0=ahora.isoformat())
            h[t] = dict(l=f["liga"], t=f["tipo"], g=f"{f['partido']}|{f['fecha'].date()}",
                        f=f["fecha"].isoformat(), m=f["mid"], e=f["equipos"], r=None,
                        m0=x["m0"] if "m0" in x else x["m"], p0=x.get("p0"), v0=x.get("v0"), v=ahora.isoformat())
            if f["tipo"] == "Córners":
                h[t]["calc"] = 2   # versión del cálculo: las de antes quedan apartadas
    guardar(h)
    filas_html = "".join(
        f"<li><strong>{html.escape(l)} · {html.escape(t)}: {x['estado']}</strong><small>{x['n']} mercados de {x['partidos']} partidos · "
        f"error (menor es mejor): app {x['app']:.4f} · Kalshi {x['kalshi']:.4f} · solo equipos {x['equipos']:.4f}<br>"
        f"Peso de Kalshi usado: {x['peso']:.0%}</small></li>" for (l, t), x in sorted(info.items()))
    apartadas = sum(apartado(t, x) for t, x in h.items())
    pendientes = sum(x["r"] is None and not x.get("nulo") and not apartado(t, x) for t, x in h.items())
    return (f"<h2>Control de calidad por mercado</h2><p>{pendientes} predicciones esperando resultado. "
            f"Se juzga a partir de {MINIMO} partidos."
            + (f" {apartadas} predicciones de fútbol mal calculadas quedan apartadas: se guardan, pero no cuentan." if apartadas else "")
            + f"</p><ul>{filas_html or '<li>Aún sin resultados.</li>'}</ul>")
