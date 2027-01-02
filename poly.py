"""Compara precios y precisión de Kalshi y Polymarket (mercado de ganador)."""
import html, json, os
from datetime import datetime, timezone
import requests

API = "https://gamma-api.polymarket.com"
RUTA = "docs/plataformas.json"

def pedir(path, **params):
    r = requests.get(API + path, params=params, timeout=30)
    r.raise_for_status()
    return r.json()

def partidos(liga):
    serie = next(s["series"] for s in pedir("/sports") if s.get("sport") == liga.lower())
    salida = []
    for ev in pedir("/events", series_id=serie, closed="false", limit=200):
        for m in ev.get("markets", []):
            if m.get("sportsMarketType") != "moneyline" or not m.get("bestAsk") or not m.get("bestBid"):
                continue
            inicio = m.get("gameStartTime") or m.get("eventStartTime") or ev.get("startTime")
            if not inicio:
                continue
            ask, bid = float(m["bestAsk"]), float(m["bestBid"])
            if ask - bid > .1:
                continue
            tasa = (m.get("feeSchedule") or {}).get("rate", .05) if m.get("feesEnabled") else 0
            a, b = json.loads(m["outcomes"])
            lados = {a: (ask, (ask + bid) / 2), b: (1 - bid, 1 - (ask + bid) / 2)}
            fecha = datetime.fromisoformat(inicio.replace(" ", "T").replace("Z", "+00:00").replace("+00", "+00:00").replace(":00:00:00", ":00:00"))
            salida.append((fecha, {n: (p + tasa * p * (1 - p), mid) for n, (p, mid) in lados.items()}))
    return salida

def comparar(filas, jugados):
    try:
        with open(RUTA, encoding="utf-8") as fh:
            h = json.load(fh)
    except FileNotFoundError:
        h = {}
    tarjetas, avisos, cache, ahora = [], [], {}, datetime.now(timezone.utc)
    for f in filas:
        if not (f["tipo"] in ("Partido · GAME", "GAME") and "→ SÍ:" in f["pick"] and f["fecha"] > ahora):
            continue
        liga = f["liga"]
        if liga not in cache:
            try:
                cache[liga] = partidos(liga)
            except Exception as e:
                cache[liga] = []
                avisos.append(f"{liga}: sin datos de Polymarket ({type(e).__name__})")
        visita, local = f["partido"].split(" @ ")
        nombre = f["pick"].split("SÍ: ")[-1].lower()
        equipo = next((t for t in (local, visita) if t.lower().startswith(nombre)), None)
        if not equipo:
            continue
        for fecha, lados in cache[liga]:
            apodos = list(lados)
            if abs((fecha - f["fecha"]).total_seconds()) > 43200 or not all(
                    any(t.lower().endswith(a.lower()) for a in apodos) for t in (local, visita)):
                continue
            costo_p, mid_p = lados[next(a for a in apodos if equipo.lower().endswith(a.lower()))]
            costo_k = f["precio"] + .07 * f["precio"] * (1 - f["precio"])
            mejor = "Kalshi" if costo_k < costo_p else "Polymarket"
            tarjetas.append(f"<li><strong>{html.escape(equipo)}: más barato en {mejor}</strong><small>{html.escape(f['partido'])}<br>"
                            f"Costo con comisión — Kalshi {costo_k:.1%} · Polymarket {costo_p:.1%}<br>Diferencia {abs(costo_k - costo_p) * 100:.1f} puntos</small></li>")
            h[f"{f['partido']}|{f['fecha'].isoformat()}|{equipo}"] = dict(k=f["mid"], p=mid_p, gano=None)
            break
    for j in jugados:
        a, b = j["marc"]["home"][0], j["marc"]["away"][0]
        if not j["fin"] or (a == b and not a):   # 0-0 terminado: partido cancelado
            continue
        for equipo, gano in ((j["local"], a > b), (j["visita"], b > a)):
            x = h.get(f"{j['visita']} @ {j['local']}|{j['fecha'].isoformat()}|{equipo}")
            if x:
                x["gano"] = .5 if a == b else int(gano)   # empate: ambos lados pagan 50¢
    os.makedirs("docs", exist_ok=True)
    with open(RUTA, "w", encoding="utf-8") as fh:
        json.dump(h, fh, ensure_ascii=False)
    r = [x for x in h.values() if x["gano"] is not None]
    resumen = f"<p>Precisión: aún sin resultados ({len(h)} registros).</p>"
    if r:
        bk, bp = (sum((x[c] - x["gano"]) ** 2 for x in r) / len(r) for c in ("k", "p"))
        resumen = (f"<p>Precisión en {len(r)} registros (Brier, menor es mejor): Kalshi {bk:.4f} · Polymarket {bp:.4f}. "
                   f"{'Con menos de 400 no hay un ganador claro.' if len(r) < 400 else 'Diferencias menores de 0.002 son empate práctico.'}</p>")
    return resumen + f"<ul>{''.join(tarjetas) or '<li>Sin partidos comparables ahora</li>'}</ul>", avisos
