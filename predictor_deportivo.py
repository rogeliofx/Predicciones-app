#!/usr/bin/env python3
"""Predicciones NFL / NBA / MLB (modelo Elo) comparadas con precios de Kalshi.

Uso:  pip install requests
      python predictor_deportivo.py
No apuesta ni opera: solo analiza.
"""
import csv
import math
import re
from datetime import date, datetime, timedelta, timezone

import requests

LIGAS = {
    # k = velocidad de ajuste, local = ventaja de local en puntos Elo
    "NFL": dict(ruta="football/nfl", serie="KXNFLGAME", k=20, local=48),
    "NBA": dict(ruta="basketball/nba", serie="KXNBAGAME", k=15, local=70),
    "MLB": dict(ruta="baseball/mlb", serie="KXMLBGAME", k=4, local=24),
}
ESPN = "https://site.api.espn.com/apis/site/v2/sports/{}/scoreboard"
KALSHI = "https://api.elections.kalshi.com/trade-api/v2/markets"
VENTAJA_MINIMA = 0.04   # 4 puntos sobre precio + comisión
VENTAJA_SOSPECHOSA = 0.12


def descargar_partidos(ruta, dias_atras=900, dias_adelante=7):
    partidos, inicio = {}, date.today() - timedelta(days=dias_atras)
    fin = date.today() + timedelta(days=dias_adelante)
    while inicio <= fin:
        corte = min(inicio + timedelta(days=27), fin)
        r = requests.get(ESPN.format(ruta), timeout=30, params={
            "dates": f"{inicio:%Y%m%d}-{corte:%Y%m%d}", "limit": 1000})
        r.raise_for_status()
        for ev in r.json().get("events", []):
            if ev.get("season", {}).get("type") == 1:   # pretemporada
                continue
            comp = ev["competitions"][0]
            lados = {c["homeAway"]: c for c in comp["competitors"]}
            estado = comp["status"]["type"]
            partidos[ev["id"]] = dict(
                fecha=datetime.fromisoformat(ev["date"].replace("Z", "+00:00")),
                local=lados["home"]["team"]["displayName"],
                visita=lados["away"]["team"]["displayName"],
                pl=int(lados["home"].get("score") or 0),
                pv=int(lados["away"].get("score") or 0),
                terminado=estado.get("completed", False),
                pendiente=estado.get("state") == "pre",
                neutral=comp.get("neutralSite", False))
        inicio = corte + timedelta(days=1)
    return sorted(partidos.values(), key=lambda p: p["fecha"])


def prob_local(elo, p, cfg):
    ventaja = 0 if p["neutral"] else cfg["local"]
    dif = elo.get(p["local"], 1500) + ventaja - elo.get(p["visita"], 1500)
    return 1 / (1 + 10 ** (-dif / 400))


def entrenar(partidos, cfg):
    elo, historial, anterior = {}, [], None
    for p in (x for x in partidos if x["terminado"] and x["pl"] != x["pv"]):
        if anterior and (p["fecha"] - anterior).days > 60:   # nueva temporada
            elo = {e: 1500 + (v - 1500) * 0.7 for e, v in elo.items()}
        anterior = p["fecha"]
        prob = prob_local(elo, p, cfg)
        gano = 1 if p["pl"] > p["pv"] else 0
        historial.append((prob, gano))
        margen = math.log(abs(p["pl"] - p["pv"]) + 1)
        cambio = cfg["k"] * margen * (gano - prob)
        elo[p["local"]] = elo.get(p["local"], 1500) + cambio
        elo[p["visita"]] = elo.get(p["visita"], 1500) - cambio
    return elo, historial


def evaluar(historial):
    prueba = historial[len(historial) // 3:]   # el primer tercio es calentamiento
    if not prueba:
        return "sin datos"
    acierto = sum((p > 0.5) == bool(g) for p, g in prueba) / len(prueba)
    brier = sum((p - g) ** 2 for p, g in prueba) / len(prueba)
    return f"acierto {acierto:.1%}, Brier {brier:.3f} ({len(prueba)} partidos; 0.250 = azar)"


def mercados_kalshi(serie):
    mercados, cursor = [], None
    while True:
        params = {"series_ticker": serie, "status": "open", "limit": 1000}
        if cursor:
            params["cursor"] = cursor
        r = requests.get(KALSHI, params=params, timeout=30)
        r.raise_for_status()
        datos = r.json()
        mercados += datos.get("markets", [])
        cursor = datos.get("cursor")
        if not cursor:
            return mercados


def coincide(nombre_kalshi, equipo):
    alias = {"a's": "athletics", "chicago ws": "chicago white sox"}
    n = nombre_kalshi.lower().strip()
    n = alias.get(n, n)
    e = equipo.lower()
    return bool(n) and (e.startswith(n) or e.endswith(n))


def fecha_ticker(ticker):
    m = re.search(r"-(\d{2}[A-Z]{3}\d{2})", ticker)
    return datetime.strptime(m.group(1), "%y%b%d").date() if m else None


def buscar_precio(mercados, partido, equipo):
    eventos = {}
    for m in mercados:
        eventos.setdefault(m["event_ticker"], []).append(m)
    # fecha aproximada en hora del este de EE. UU.
    dia = (partido["fecha"] - timedelta(hours=5)).date()
    for ticker, lista in eventos.items():
        if fecha_ticker(ticker) != dia:
            continue
        nombres = [m.get("yes_sub_title", "") for m in lista]
        if not all(any(coincide(n, t) for n in nombres)
                   for t in (partido["local"], partido["visita"])):
            continue
        for m in lista:
            if coincide(m.get("yes_sub_title", ""), equipo):
                precio = float(m.get("yes_ask_dollars") or 0)
                return precio if 0 < precio < 1 else None
    return None


def main():
    filas = []
    ahora = datetime.now(timezone.utc)
    for liga, cfg in LIGAS.items():
        try:
            partidos = descargar_partidos(cfg["ruta"])
        except requests.RequestException as err:
            print(f"{liga}: error al descargar partidos ({err})")
            continue
        elo, historial = entrenar(partidos, cfg)
        print(f"{liga}: {evaluar(historial)}")
        try:
            mercados = mercados_kalshi(cfg["serie"])
        except requests.RequestException as err:
            print(f"{liga}: sin precios de Kalshi ({err})")
            mercados = []
        for p in partidos:
            if not p["pendiente"] or not ahora < p["fecha"] < ahora + timedelta(days=7):
                continue
            prob = prob_local(elo, p, cfg)
            equipo, prob = (p["local"], prob) if prob >= 0.5 else (p["visita"], 1 - prob)
            # se evalúan ambos lados: el valor puede estar en el no favorito
            rival = p["visita"] if equipo == p["local"] else p["local"]
            for eq, pr in ((equipo, prob), (rival, 1 - prob)):
                precio = buscar_precio(mercados, p, eq)
                ventaja, senal = None, "sin precio"
                if precio:
                    comision = 0.07 * precio * (1 - precio)
                    ventaja = pr - precio - comision
                    if ventaja >= VENTAJA_SOSPECHOSA:
                        senal = "REVISAR (lesiones/alineación?)"
                    elif ventaja >= VENTAJA_MINIMA:
                        senal = "VALOR"
                    else:
                        senal = "pasar"
                elif eq != equipo:
                    continue
                filas.append(dict(
                    liga=liga, fecha=f"{p['fecha'].astimezone():%Y-%m-%d %H:%M}",
                    partido=f"{p['visita']} @ {p['local']}", equipo=eq,
                    probabilidad=round(pr, 3), precio=precio,
                    ventaja=None if ventaja is None else round(ventaja, 3),
                    senal=senal))

    if not filas:
        print("No hay partidos próximos.")
        return
    filas.sort(key=lambda f: f["probabilidad"], reverse=True)
    print("\n=== MÁS PROBABLES ===")
    for f in filas[:10]:
        print(f"{f['probabilidad']:.0%}  {f['equipo']} | {f['liga']} {f['fecha']} | "
              f"precio {f['precio']} | {f['senal']}")
    valor = sorted((f for f in filas if f["senal"] == "VALOR"),
                   key=lambda f: f["ventaja"], reverse=True)
    print("\n=== CON VALOR (probabilidad > precio + comisión) ===")
    for f in valor:
        print(f"+{f['ventaja']:.1%}  {f['equipo']} | modelo {f['probabilidad']:.0%} "
              f"vs precio {f['precio']} | {f['partido']}")
    if not valor:
        print("Ninguno hoy.")
    archivo = f"predicciones_{date.today()}.csv"
    with open(archivo, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=filas[0].keys())
        w.writeheader()
        w.writerows(filas)
    print(f"\nGuardado en {archivo}")


if __name__ == "__main__":
    main()
