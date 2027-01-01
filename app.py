#!/usr/bin/env python3
"""Genera docs/index.html con probabilidades NFL, NBA y MLB. Requiere predictor_deportivo.py."""
import html, math, os, re, time
from datetime import datetime, timedelta, timezone, date
from zoneinfo import ZoneInfo
from urllib.parse import quote_plus
import requests
import predictor_deportivo as base

# segmento -> (primer período, último); None = partido completo
Q = {"": None, "1Q": (0, 1), "2Q": (1, 2), "3Q": (2, 3), "4Q": (3, 4), "1H": (0, 2), "2H": (2, 4)}
CFG = {
    "NFL": dict(SEG=Q, a=0.10, local=2.0, serie="NFL"),
    "NBA": dict(SEG=Q, a=0.05, local=2.5, serie="NBA"),
    "MLB": dict(SEG={"": None, "F5": (0, 5), "RFI": (0, 1)}, a=0.03, local=0.2, serie="MLB"),
}
NOMBRE = {"": "Partido", "F5": "5 entradas", "RFI": "1ra entrada"}
KAPI = "https://api.elections.kalshi.com/trade-api/v2/events"

def descargar(ruta):
    juegos, ini = {}, date.today() - timedelta(days=750)
    fin = date.today() + timedelta(days=4)
    meses, d = [], ini.replace(day=1)
    while d <= fin:
        meses.append(f"{d:%Y%m}")
        d = (d + timedelta(days=32)).replace(day=1)
    for mes in meses:   # ESPN ya no acepta rangos de fechas
        r = requests.get(base.ESPN.format(ruta), timeout=30, params={"dates": mes, "limit": 500})
        r.raise_for_status()
        for ev in r.json().get("events", []):
            if ev.get("season", {}).get("type") == 1:
                continue
            c = ev["competitions"][0]
            L = {x["homeAway"]: x for x in c["competitors"]}
            st = c["status"]["type"]
            juegos[ev["id"]] = dict(
                fecha=datetime.fromisoformat(ev["date"].replace("Z", "+00:00")),
                local=L["home"]["team"]["displayName"], visita=L["away"]["team"]["displayName"],
                marc={k: (int(L[k].get("score") or 0), [q.get("value", 0) for q in L[k].get("linescores", [])]) for k in L},
                fin=st.get("completed", False), pre=st.get("state") == "pre", neutral=c.get("neutralSite", False))
    return sorted(juegos.values(), key=lambda j: j["fecha"])

def puntos(j, lado, n):
    total, per = j["marc"][lado]
    if n is None:
        return total
    return sum(per[n[0]:n[1]]) if len(per) >= n[1] else None

def modelo(juegos, n, cfg):
    """Ataque/defensa de cada equipo y error típico del margen y del total."""
    atk, dfn, errores, prom, prev = {}, {}, [], None, None
    ventaja = cfg["local"] * (1 if n is None else (n[1] - n[0]) / (9 if cfg["serie"] == "MLB" else 4))
    def esperado(j):
        v = 0 if j["neutral"] else ventaja / 2
        h, a = j["local"], j["visita"]
        return (prom + atk.get(h, 0) + dfn.get(a, 0) + v, prom + atk.get(a, 0) + dfn.get(h, 0) - v)
    for j in juegos:
        if not j["fin"]:
            continue
        x, y = puntos(j, "home", n), puntos(j, "away", n)
        if x is None or y is None:
            continue
        if prev and (j["fecha"] - prev).days > 60:
            atk = {k: v * .7 for k, v in atk.items()}; dfn = {k: v * .7 for k, v in dfn.items()}
        prev = j["fecha"]
        prom = (x + y) / 2 if prom is None else prom + .01 * ((x + y) / 2 - prom)
        eh, ea = esperado(j)
        errores.append(((x - y) - (eh - ea), (x + y) - (eh + ea)))
        for eq, riv, real, esp in ((j["local"], j["visita"], x, eh), (j["visita"], j["local"], y, ea)):
            atk[eq] = atk.get(eq, 0) + cfg["a"] * (real - esp)
            dfn[riv] = dfn.get(riv, 0) + cfg["a"] * (real - esp)
    rec = errores[len(errores) // 3:]
    if len(rec) < 20:
        return None
    sd = [max((sum(e[i] ** 2 for e in rec) / len(rec)) ** .5, .5) for i in (0, 1)]
    return esperado, [[e[i] for e in rec] for i in (0, 1)]

def mayor(x, mu, errores):  # frecuencia histórica de (esperado + error) > x
    n = sum(mu + e > x for e in errores)
    return (n + 1) / (len(errores) + 2)

def eventos_kalshi():
    """Todos los eventos abiertos de Kalshi con sus mercados."""
    todos, cursor = [], None
    while True:
        params = {"status": "open", "limit": 200, "with_nested_markets": "true"}
        if cursor:
            params["cursor"] = cursor
        for intento in range(5):
            r = requests.get(KAPI, params=params, timeout=30)
            if r.status_code != 429:
                break
            time.sleep(2 ** intento)
        r.raise_for_status()
        d = r.json()
        todos += d.get("events", [])
        cursor = d.get("cursor")
        if not cursor:
            return todos
        time.sleep(.2)

INFO = {}

def lesionados(ruta):
    r = requests.get(f"https://site.api.espn.com/apis/site/v2/sports/{ruta}/injuries", timeout=30)
    r.raise_for_status()
    return {t.get("displayName"): [f"{i['athlete']['displayName']} ({i.get('status', '?')})"
            for i in t.get("injuries", [])] for t in r.json().get("injuries", [])}

def forma(juegos, equipo, lado):
    res = []
    for j in juegos:
        en = "home" if j["local"] == equipo else "away" if j["visita"] == equipo else None
        if j["fin"] and en and lado in (None, en):
            otro = "away" if en == "home" else "home"
            res.append("G" if j["marc"][en][0] > j["marc"][otro][0] else "P")
    return " ".join(res[-5:]) or "sin datos"

def contexto(liga, juegos, lesiones):
    for j in juegos:
        texto = []
        for eq, lado, nombre in ((j["visita"], "away", "fuera"), (j["local"], "home", "en casa")):
            bajas = ", ".join(lesiones.get(eq, [])[:10]) or "sin datos"
            texto.append(f"<p><b>{html.escape(eq)}</b><br>Últimos 5: {forma(juegos, eq, None)} · {nombre}: {forma(juegos, eq, lado)}"
                         f"<br>Lesionados: {html.escape(bajas)}</p>")
        q = quote_plus(f"{j['visita']} {j['local']}")
        texto.append(f'<p><a href="https://x.com/search?q={q}&f=live">Ver en X</a> · '
                     f'<a href="https://www.foxsports.com/{liga.lower()}">Ver en Fox Sports</a> · <a href="https://www.flashscore.com/">Ver en Flashscore</a></p>')
        INFO[(liga, j["fecha"], f"{j['visita']} @ {j['local']}")] = "".join(texto)

def analizar(liga, cfg, juegos, eventos):
    modelos = {s: modelo(juegos, n, cfg) for s, n in cfg["SEG"].items()}
    pref = "KX" + cfg["serie"]
    mios = [e for e in eventos if e.get("series_ticker", "").startswith(pref)]
    ganador = [m for e in mios if e["series_ticker"] == pref + "GAME" for m in e.get("markets", [])]
    ahora, filas = datetime.now(timezone.utc), []
    for j in juegos:
        if not (j["pre"] and ahora < j["fecha"] < ahora + timedelta(days=3)):
            continue
        dia = (j["fecha"] - timedelta(hours=5)).date()
        equipos = (j["local"], j["visita"])
        # código fecha+equipos que comparten todos los mercados del partido
        codigo, nombres = None, {}
        for g in ganador:
            c = g["event_ticker"].split("-")[1]
            if base.fecha_ticker(g["event_ticker"]) != dia:
                continue
            n = {}
            for x in ganador:
                if x["event_ticker"] == g["event_ticker"]:
                    for eq in equipos:
                        if base.coincide(x.get("yes_sub_title", ""), eq):
                            n[eq] = x["yes_sub_title"]
            if len(n) == 2:
                codigo, nombres = c, n
                break
        if not codigo:
            continue
        for e in mios:
            partes = e.get("event_ticker", "").split("-")
            if len(partes) < 2 or partes[1] != codigo:
                continue
            for k in e.get("markets", []):
                bid = float(k.get("yes_bid_dollars") or 0)
                ask = float(k.get("yes_ask_dollars") or 0)
                if k.get("status") not in (None, "active", "open") or not 0 < ask < 1 or ask - bid > .10:
                    continue
                p, tipo = estimar(e["series_ticker"][len(pref):], k, j, nombres, modelos)
                mercado = (bid + ask) / 2
                v = None if p is None else p - ask - .07 * ask * (1 - ask)
                pick = f"{k.get('title') or e.get('title', '')} → SÍ: {k.get('yes_sub_title', '')}"
                filas.append(dict(liga=liga, fecha=j["fecha"], partido=f"{j['visita']} @ {j['local']}",
                                  tipo=tipo, pick=pick, p=mercado if p is None else p,
                                  precio=ask, v=v, modelo=p is not None, mid=mercado))
                # el lado NO del mismo mercado
                no = 1 - bid
                if 0 < no < 1:
                    q = None if p is None else 1 - p
                    filas.append(dict(filas[-1], pick=pick.replace("→ SÍ:", "→ NO:"), precio=no, mid=1 - mercado,
                                      p=1 - mercado if q is None else q,
                                      v=None if q is None else q - no - .07 * no * (1 - no)))
    return filas

def estimar(sufijo, k, j, nombres, modelos):
    """Probabilidad del modelo para un mercado, o (None, serie) si no lo sabe calcular."""
    m = re.fullmatch(r"(1Q|2Q|3Q|4Q|1H|2H|F5)?(GAME|WINNER|SPREAD|TOTAL|TEAMTOTAL)?", sufijo)
    seg, tipo = (m.group(1) or "", m.group(2) or "GAME") if m else ("", None)
    if sufijo == "RFI":
        seg, tipo = "RFI", "RFI"
    if tipo is None or not modelos.get(seg):
        return None, sufijo
    esperado, (sm, st) = modelos[seg]
    h, a = esperado(j)
    etiqueta = f"{NOMBRE.get(seg, seg)} · {tipo}"
    sub, linea = k.get("yes_sub_title", ""), k.get("floor_strike")
    equipo = next((eq for eq, n in nombres.items() if n.lower() in sub.lower()), None)
    mu = h - a if equipo == j["local"] else a - h
    if tipo in ("GAME", "WINNER") and equipo:
        return mayor(0 if seg == "" else .5, mu, sm if equipo == j["local"] else [-e for e in sm]), etiqueta
    if tipo == "SPREAD" and equipo and linea is not None:
        return mayor(float(linea), mu, sm if equipo == j["local"] else [-e for e in sm]), etiqueta
    if tipo == "TOTAL" and linea is not None:
        return mayor(float(linea), h + a, st), etiqueta
    if tipo == "TEAMTOTAL" and equipo and linea is not None:
        puntos_eq = h if equipo == j["local"] else a
        return mayor(float(linea), puntos_eq, [(t + d) / 2 for d, t in zip(sm, st)] if equipo == j["local"] else [(t - d) / 2 for d, t in zip(sm, st)]), etiqueta
    return None, sufijo

def tarjeta(f):
    hora = f["fecha"].astimezone(ZoneInfo("America/New_York")).strftime("%d/%m %H:%M ET")
    extra = f"precio {f['precio']:.0%} · sin modelo"
    if f["modelo"]:
        aviso = " ⚠️ no coinciden: no confiar" if abs(f["p"] - f["mid"]) > .08 else ""
        extra = f"mercado {f['mid']:.0%} · modelo {f['p']:.0%} · precio {f['precio']:.0%}{aviso}"
    return (f"<li><b>{f['mid']:.0%}</b> {html.escape(f['pick'])}<small>{f['liga']} · {f['tipo']} · {hora}<br>"
            f"{html.escape(f['partido'])}<br>{extra}</small></li>")

def pagina(filas, errores):
    def bloque(t, lst):
        return f"<h2>{t}</h2><ul>{''.join(map(tarjeta, lst)) or '<li>Nada hoy</li>'}</ul>"
    rango = [f for f in filas if .2 <= f["precio"] <= .85]  # evita líneas obvias
    con = [f for f in rango if f["modelo"] and abs(f["p"] - f["mid"]) <= .08]
    cuerpo = "<p>El número grande es la probabilidad según el mercado. El modelo aún no está validado.</p>"
    ganan = {}
    for f in filas:
        if f["tipo"] in ("Partido · GAME", "GAME") and "→ SÍ:" in f["pick"]:
            k = (f["fecha"], f["partido"])
            if k not in ganan or f["mid"] > ganan[k]["mid"]:
                ganan[k] = f
    cuerpo += bloque("Quién gana cada partido (favorito)", [ganan[k] for k in sorted(ganan)])
    cuerpo += bloque("Más probables (mercado y modelo coinciden)", sorted(con, key=lambda f: -f["mid"])[:15])
    cuerpo += bloque("Props y otros (según el mercado)", sorted((f for f in rango if not f["modelo"]), key=lambda f: -f["mid"])[:10])
    for partido in sorted({(f["liga"], f["fecha"], f["partido"]) for f in filas}):
        todo = sorted((f for f in filas if (f["liga"], f["fecha"], f["partido"]) == partido), key=lambda f: -f["p"])
        cuerpo += f"<details><summary>{partido[0]}: {html.escape(partido[2])} ({len(todo)})</summary>{INFO.get(partido, '')}<ul>{''.join(map(tarjeta, todo))}</ul></details>"
    hoy = datetime.now(ZoneInfo("America/New_York")).strftime("%d/%m/%Y %H:%M ET")
    return f"""<!doctype html><html lang="es"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="apple-mobile-web-app-capable" content="yes"><title>Predicciones</title>
<style>:root{{color-scheme:light dark}}body{{font:17px -apple-system,sans-serif;max-width:700px;margin:auto;padding:16px}}
ul{{list-style:none;padding:0}}li{{border:1px solid #8885;border-radius:12px;padding:12px;margin:8px 0}}
b{{font-size:1.4em;margin-right:8px}}small{{display:block;opacity:.7}}summary{{font-size:1.2em;padding:12px 0}}</style>
<h1>Predicciones</h1><p>Actualizado {hoy}. Estimaciones de un modelo, no garantías.</p>
<p>{html.escape(' | '.join(errores))}</p>{cuerpo}</html>"""

def main():
    filas, errores = [], []
    try:
        eventos = eventos_kalshi()
    except requests.RequestException as e:
        eventos = []; errores.append(f"Kalshi no respondió: {e}")
    for liga, cfg in CFG.items():
        try:
            juegos = descargar(base.LIGAS[liga]["ruta"])
            filas += analizar(liga, cfg, juegos, eventos)
            try:
                lesiones = lesionados(base.LIGAS[liga]["ruta"])
            except Exception:
                lesiones = {}; errores.append(f"{liga}: sin lista de lesionados")
            contexto(liga, juegos, lesiones)
        except Exception as e:
            errores.append(f"{liga}: error {e}")
    os.makedirs("docs", exist_ok=True)
    with open("docs/index.html", "w", encoding="utf-8") as fh:
        fh.write(pagina(filas, errores))
    print(len(filas), "predicciones", errores)

if __name__ == "__main__":
    main()
