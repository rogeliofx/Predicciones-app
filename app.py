#!/usr/bin/env python3
"""Genera docs/index.html con probabilidades NFL, NBA y MLB. Requiere predictor_deportivo.py."""
import base64, glob, hashlib, html, json, math, os, re, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone, date
from zoneinfo import ZoneInfo
from urllib.parse import quote_plus
import requests
import predictor_deportivo as base
import estudio
import poly
import futbol
import equipos
import aprende
import control
import vivo
import refresco
import bloqueo
import combos as calculadora_combos
import combos_dia
import analista
import experto
import fuentes
import red
import simulador

# segmento -> (primer período, último); None = partido completo
Q = {"": None, "1Q": (0, 1), "2Q": (1, 2), "3Q": (2, 3), "4Q": (3, 4), "1H": (0, 2), "2H": (2, 4)}
CFG = {
    "NFL": dict(SEG=Q, a=0.10, local=2.0, serie="NFL"),
    "NBA": dict(SEG=Q, a=0.05, local=2.5, serie="NBA"),
    "MLB": dict(SEG={"": None, "F5": (0, 5), "RFI": (0, 1)}, a=0.03, local=0.2, serie="MLB"),
}
NOMBRE = {"": "Partido", "F5": "5 entradas", "RFI": "1ra entrada"}
KAPI = "https://api.elections.kalshi.com/trade-api/v2/events"

CERRADOS = "docs/cache/{}.json"   # meses terminados: ya no cambian y no se vuelven a pedir

def leer_mes(ruta, mes):
    juegos = {}
    for ev in red.pedir(base.ESPN.format(ruta), {"dates": mes, "limit": 500}).get("events", []):
        if ev.get("season", {}).get("type") == 1:
            continue
        c = ev["competitions"][0]
        L = {x["homeAway"]: x for x in c["competitors"]}
        st = c["status"]["type"]
        juegos[ev["id"]] = dict(id=ev["id"], fecha=ev["date"].replace("Z", "+00:00"),
            local=L["home"]["team"]["displayName"], visita=L["away"]["team"]["displayName"],
            marc={k: (int(L[k].get("score") or 0), [q.get("value", 0) for q in L[k].get("linescores", [])]) for k in L},
            equipos={x["team"]["displayName"]: (x["team"].get("id"), x["team"].get("logo", "")) for x in L.values()},
            ciudad=c.get("venue", {}).get("address", {}).get("city"), cubierto=c.get("venue", {}).get("indoor", False),
            fin=st.get("completed", False), pre=st.get("state") == "pre", neutral=c.get("neutralSite", False))
    return juegos

def descargar(liga):
    ruta, archivo = base.LIGAS[liga]["ruta"], CERRADOS.format(liga.lower())
    juegos, ini = {}, date.today() - timedelta(days=750)
    fin = date.today() + timedelta(days=4)
    meses, d = [], ini.replace(day=1)
    while d <= fin:
        meses.append(f"{d:%Y%m}")
        d = (d + timedelta(days=32)).replace(day=1)
    guardados = red.leer_json(archivo, {})
    faltan = [m for m in meses if m not in guardados]   # ESPN ya no acepta rangos de fechas
    nuevos = {}
    for mes, (datos, error) in zip(faltan, red.en_paralelo(lambda m: leer_mes(ruta, m), faltan)):
        if error:
            raise error
        nuevos[mes] = datos
    for mes in meses:
        juegos.update(guardados.get(mes) or nuevos.get(mes) or {})
    limite = f"{date.today() - timedelta(days=40):%Y%m}"
    cerrados = {m: guardados[m] if m in guardados else nuevos[m] for m in meses if m < limite}
    if cerrados != guardados:
        red.guardar_json(archivo, cerrados)
    return sorted((dict(j, fecha=datetime.fromisoformat(j["fecha"])) for j in juegos.values()), key=lambda j: j["fecha"])

def puntos(j, lado, n):
    total, per = j["marc"][lado]
    if n is None:
        return total
    # en Kalshi la segunda mitad incluye la prórroga; el cuarto periodo, no (comprobado con 114 partidos de NBA)
    return sum(per[n[0]:None if n == (2, 4) else n[1]]) if len(per) >= n[1] else None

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
        d = red.pedir(KAPI, params)
        todos += d.get("events", [])
        cursor = d.get("cursor")
        if not cursor:
            return todos

INFO = {}

BAJAS = {}

def lesionados(ruta):
    d = red.pedir(f"https://site.api.espn.com/apis/site/v2/sports/{ruta}/injuries")
    BAJAS[ruta] = experto.leer_bajas(d)
    return {t.get("displayName"): [f"{i['athlete']['displayName']} ({i.get('status', '?')})"
            for i in t.get("injuries", []) if i.get("status") != "Active"] for t in d.get("injuries", [])}

def forma(juegos, equipo, lado):
    res = []
    for j in juegos:
        en = "home" if j["local"] == equipo else "away" if j["visita"] == equipo else None
        if j["fin"] and en and lado in (None, en):
            otro = "away" if en == "home" else "home"
            res.append("G" if j["marc"][en][0] > j["marc"][otro][0] else "P")
    return " ".join(res[-5:]) or "sin datos"

LOGOS = {}

def logo(equipo):
    url = LOGOS.get(equipo)
    return f'<img src="{html.escape(url)}" alt="" loading="lazy">' if url else ""

def temporada(juegos, equipo):
    """Estadísticas de la temporada actual (un parón de 60+ días la reinicia)."""
    datos, previo = [], None
    for j in juegos:
        if not j["fin"]:
            continue
        if previo and (j["fecha"] - previo).days > 60:
            datos = []
        previo = j["fecha"]
        if equipo in (j["local"], j["visita"]):
            yo, otro = ("home", "away") if j["local"] == equipo else ("away", "home")
            datos.append((j["marc"][yo][0], j["marc"][otro][0]))
    if not datos:
        return "Temporada: sin datos"
    n, g = len(datos), sum(a > b for a, b in datos)
    favor, contra = sum(a for a, _ in datos) / n, sum(b for _, b in datos) / n
    return f"Récord {g}-{n - g} · a favor {favor:.1f} · en contra {contra:.1f} · diferencia {favor - contra:+.1f}"

PLANTILLAS, RUTA_PLANTILLAS = {}, "docs/cache/plantillas.json"

def cargar_plantillas(horas=12):
    ahora = time.time()
    PLANTILLAS.update({k: v for k, v in red.leer_json(RUTA_PLANTILLAS, {}).items() if ahora - v[1] < horas * 3600})

def plantilla(ruta, ident):
    clave = f"{ruta}/{ident}"
    if clave not in PLANTILLAS:
        PLANTILLAS[clave] = [pedir_plantilla(ruta, ident), time.time()]
    return PLANTILLAS[clave][0]

def guardar_plantillas():
    buenas = {k: v for k, v in PLANTILLAS.items() if v[0] != "<br>no disponible"}
    if buenas != red.leer_json(RUTA_PLANTILLAS, {}):
        red.guardar_json(RUTA_PLANTILLAS, buenas)

def pedir_plantilla(ruta, ident):
    try:
        atletas = []
        for a in red.pedir(f"https://site.api.espn.com/apis/site/v2/sports/{ruta}/teams/{ident}/roster").get("athletes", []):
            atletas += a.get("items", [a])   # NFL y MLB agrupan por posición
        return "".join(f"<br>{html.escape(a.get('displayName', '?'))} · {html.escape(a.get('position', {}).get('abbreviation', ''))}"
                       for a in atletas) or "<br>sin datos"
    except Exception:
        return "<br>no disponible"

def detalles(ruta, ident, clave=None):
    """Datos extra del partido. Cada bloque se omite si ESPN no lo trae."""
    try:
        d = red.pedir(f"https://site.api.espn.com/apis/site/v2/sports/{ruta}/summary", {"event": ident})
    except Exception:
        return ""
    experto.guardar_cuotas(clave, d)
    e, partes = html.escape, []
    def bloque(titulo, fn):
        try:
            lineas = [e(str(x)) for x in fn() if x]
            if lineas:
                partes.append(f"<p><strong>{titulo}</strong><br>" + "<br>".join(lineas) + "</p>")
        except Exception:
            pass
    info = d.get("gameInfo") or {}
    bloque("Estadio y clima", lambda: [info.get("venue", {}).get("fullName"),
        f"Temperatura: {info['weather']['temperature']}°F" if info.get("weather", {}).get("temperature") is not None else None])
    bloque("Líneas de casas de apuestas", lambda: [f"{o.get('provider', {}).get('name', '')}: {o.get('details', '')} · total {o.get('overUnder', '?')}" for o in d.get("pickcenter", [])[:3]])
    bloque("Pronóstico de ESPN", lambda: [f"{n}: {d['predictor'][k]['gameProjection']}%" for k, n in (("homeTeam", "Local"), ("awayTeam", "Visitante"))])
    bloque("Serie de la temporada", lambda: [x.get("summary") for x in d.get("seasonseries", [])])
    bloque("Líderes", lambda: [f"{t['team']['displayName']} · {c['displayName']}: {c['leaders'][0]['athlete']['displayName']} ({c['leaders'][0]['displayValue']})"
        for t in d.get("leaders", []) for c in t.get("leaders", []) if c.get("leaders")])
    bloque("TV", lambda: [b.get("media", {}).get("shortName") for b in d.get("broadcasts", [])])
    return "".join(partes)

def contexto(liga, juegos, lesiones):
    ahora, cache, ruta = datetime.now(timezone.utc), {}, base.LIGAS[liga]["ruta"]
    proximos = [j for j in juegos if j["pre"] and ahora < j["fecha"] < ahora + timedelta(days=3)]
    red.en_paralelo(lambda i: plantilla(ruta, i), {i for j in proximos for i, _ in j.get("equipos", {}).values() if i})
    extras = [x for x, _ in red.en_paralelo(
        lambda j: detalles(ruta, j.get("id"), (liga, j["fecha"], f"{j['visita']} @ {j['local']}")), proximos)]
    for j, extra in zip(proximos, extras):
        for eq, (ident, url) in j.get("equipos", {}).items():
            LOGOS[eq] = url
            if ident and eq not in cache:
                cache[eq] = plantilla(ruta, ident)
        texto = []
        for eq, lado, nombre in ((j["visita"], "away", "fuera"), (j["local"], "home", "en casa")):
            bajas = ", ".join(lesiones.get(eq, [])[:10]) or "sin datos"
            texto.append(f"<p>{logo(eq)} <strong>{html.escape(eq)}</strong><br>{temporada(juegos, eq)}<br>Últimos 5: {forma(juegos, eq, None)} · {nombre}: {forma(juegos, eq, lado)}"
                         f"<br>Lesionados: {html.escape(bajas)}</p>"
                         f"<details><summary>Plantilla</summary><p>{cache.get(eq, '<br>sin datos')}</p></details>")
        texto.append(extra or "")
        q = quote_plus(f"{j['visita']} {j['local']}")
        texto.append(f'<p><a href="https://x.com/search?q={q}&f=live">Ver en X</a> · '
                     f'<a href="https://www.foxsports.com/{liga.lower()}">Ver en Fox Sports</a> · <a href="https://www.flashscore.com/">Ver en Flashscore</a></p>')
        INFO[(liga, j["fecha"], f"{j['visita']} @ {j['local']}")] = "".join(texto)

MODELOS = {}

def que_mide(sufijo, k, j, nombres):
    """(tramo, tipo, ¿es del local?, línea) de un mercado, o None si no es de ganador, margen o puntos."""
    m = re.fullmatch(r"(1Q|2Q|3Q|4Q|1H|2H|F5)?(GAME|WINNER|SPREAD|TOTAL|TEAMTOTAL)?", sufijo)
    if not m:
        return None
    tipo, linea = (m.group(2) or "GAME").replace("WINNER", "GAME"), k.get("floor_strike")
    equipo = next((eq for eq, n in nombres.items() if n.lower() in k.get("yes_sub_title", "").lower()), None)
    if (tipo != "TOTAL" and not equipo) or (tipo != "GAME" and linea is None):
        return None
    return m.group(1) or "", tipo, None if tipo == "TOTAL" else equipo == j["local"], float(linea or 0)

def analizar(liga, cfg, juegos, eventos):
    modelos = MODELOS[liga] = {s: modelo(juegos, n, cfg) for s, n in cfg["SEG"].items()}
    pref = "KX" + cfg["serie"]
    mios = [e for e in eventos if e.get("series_ticker", "").startswith(pref)]
    ganador = [m for e in mios if e["series_ticker"] == pref + "GAME" for m in e.get("markets", [])]
    ahora, filas, usados = datetime.now(timezone.utc), [], set()
    ganador.sort(key=lambda m: m.get("event_ticker", ""))
    por_codigo = {}
    for e in mios:
        por_codigo.setdefault((e.get("event_ticker", "").split("-") + [None])[1], []).append(e)
    for j in juegos:
        if not (j["pre"] and ahora < j["fecha"] < ahora + timedelta(days=3)):
            continue
        dia = (j["fecha"] - timedelta(hours=5)).date()
        equipos = (j["local"], j["visita"])
        # código fecha+equipos que comparten todos los mercados del partido
        codigo, nombres = None, {}
        for g in ganador:
            c = g["event_ticker"].split("-")[1]
            if c in usados or base.fecha_ticker(g["event_ticker"]) != dia:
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
        usados.add(codigo)
        for e in por_codigo.get(codigo, []):
            for k in e.get("markets", []):
                bid = float(k.get("yes_bid_dollars") or 0)
                ask = float(k.get("yes_ask_dollars") or 0)
                if k.get("status") not in (None, "active", "open") or not 0 < ask < 1 or ask - bid > .10:
                    continue
                p, tipo = estimar(e["series_ticker"][len(pref):], k, j, nombres, modelos)
                mide = que_mide(e["series_ticker"][len(pref):], k, j, nombres)
                mercado = (bid + ask) / 2
                v = None if p is None else p - ask - .07 * ask * (1 - ask)
                pick = f"{k.get('title') or e.get('title', '')} → SÍ: {k.get('yes_sub_title', '')}"
                filas.append(dict(liga=liga, fecha=j["fecha"], partido=f"{j['visita']} @ {j['local']}",
                                  tipo=tipo, pick=pick, p=mercado if p is None else p,
                                  precio=ask, v=v, modelo=p is not None, mid=mercado, ticker=k.get("ticker"), mide=mide))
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
    if tipo == "RFI":
        return mayor(.5, h + a, st), etiqueta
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

def hora_de(fecha):
    return fecha.astimezone(ZoneInfo("America/Chicago")).strftime("%d/%m %H:%M (Fargo)")

def detalle_precio(f):
    extra = f"precio {f['precio']:.0%} · sin modelo"
    if f["modelo"]:
        aviso = " ⚠️ muy distinto a Kalshi: revisa lesiones" if abs(f["equipos"] - f["mid"]) > .10 else ""
        aviso += f" · calidad: {f.get('estado', 'en prueba')}"
        casas = f" · casas {f['casas']:.0%}" if f.get("casas") is not None else ""
        extra = f"app {final(f):.0%} · equipos {f['equipos']:.0%}{casas} · Kalshi {f['mid']:.0%} · precio {f['precio']:.0%}{aviso}"
    if f.get("poly"):
        extra += f"<br>Por cada $100 cobrarías: {poly.frase(poly.cobros(f))}"
    extra += f"<br>Si aciertas ganas ${pago(f['precio']):.0f} por cada $100; si fallas pierdes los $100"
    return extra

def tarjeta(f):
    hora, extra = hora_de(f["fecha"]), detalle_precio(f)
    return (f"<li><b>{final(f):.0%}</b> {html.escape(f['pick'])}<small>{''.join(map(logo, f['partido'].split(' @ ')))}<br>{f['liga']} · {f['tipo']} · {hora}<br>"
            f"{html.escape(f['partido'])}<br>{extra}</small></li>")

ICONO = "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zM+zyOEng43m8LFCBAzOnjO3i3MJRIQAby9eRFZ3zsy5RhIzpk1vSkvdEnHIF/zWbTe/+PyffFqg941D+35juHMkg1rDS1WEOldJkdoU06I6CTplbDR3weEIEciPTJ08pYuDkIwxSXLJ8qVgYDemjYxjF/ftU1FenpF249uRUkYC4Xse/P7TT/zM5P6iKwf2v3OMU5VBrclpwhB13HX3ug/OW1i35IheaJJQp4aN5ig4GGN22hozevTggYOtjNUVwuEzfbv27N6wYYPu7zYDU865TGbmzJpd2rtvJlNfHnIcJxqMPPnLn99//30G+vLPLy37wXgZb+bWQkQ8rO++b33lq3uQwebLlx55Zbfey9cyf5wcNpq74ICMmj51uqkbXXFekFLqTFuzdm3t4Upd17srcyhSyNlXr7qmsW3HEU5eKPrCKy/efOvNujQic3oNemwSOQoUNV5PSJBeYO57fOOBp7foBSZwBgjbv7Xq4K+26YVGix6gk8FGcxQcRAQ6zp0954RYPS1c/DbIbrOM0jQtXRM/97OfPvecTyTSSc65ECIvGF2w6K1rrrsGLAiOKxjy9GTUmHIUNDxdEkovNg/+etveH32gF5okCRShxpjJd962dt8Tm3ieAVCPj5PERnMRHIho23ZR394V5eW27NLEiqZpqUx66fJlaPJuOVMQUQoRiIR/eP9DihQACCnCwfC699df9KWLrbp0cFB02HNTtYihLIlNkVHkq3x5z5671ytfE21GESBoecbu+9bvvvc9HjUAgSQx46Sw0VwEB2NMpDMTxo0vLSntSgOHUspn+rZu37p582ajmwiHpmlWTfLW226dMGZ80koTUdAf3PPRni9ccF71oapA78iQX00xSoMyJRovriRIyzdr3zq467Z3MyLTr18pY00KdQREpBea+5/asv2mVczHkSNwTO868Ww0RzMHODRn5mwG2MUyPQe2/J13MnXJblnBoet6oqp27qc/ftetdySsJAL4TF9VVdXn55/30fZdgWho0M/Kg2PyZcw5igxJPKInN9Ts/OaadHX8nE9+7MJ5F1i1iWaqPwFJ0vONw7/fufW6d8hRPKSnPjjxbDQXwaGUQj+fNWNmV82sEQFg0ZLFjT+famRU15YNHfz8c79FRCmlrusZK3PxZZe8v+Y9fyBc9uPxeef0ETVHL64kiQc0e19y+7WrEntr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"

ESTILO = """<style>:root{color-scheme:dark}
body{font:17px -apple-system,sans-serif;max-width:760px;margin:auto;padding:16px;background:#050805;color:#eef6f0}
h1{background:#07110b;color:#fff;padding:24px;border-radius:20px;margin:0 0 12px;border:1px solid #17301f;border-bottom:5px solid #39e056}
h1 span{color:#39e056}
h1 img{width:56px;height:56px;border-radius:14px;margin-right:14px;padding:0;background:none}
h2{color:#39e056;margin-top:28px}
h2::before{content:"";display:inline-block;width:30px;height:30px;border-radius:8px;margin-right:10px;vertical-align:middle;background:url(icono.png) center/cover}
ul{list-style:none;padding:0}
li{background:#0e1611;border-radius:16px;padding:14px;margin:10px 0;border:1px solid #1b2d21;border-left:6px solid #39e056}
b{display:inline-block;font-size:1.3em;margin-right:10px;padding:4px 12px;border-radius:10px;background:#123a1e;color:#4cf06a}
small{display:block;color:#93ab9a;margin-top:8px;line-height:1.5}
details{background:#0a100c;border:1px solid #1b3a24;border-radius:16px;padding:0 14px;margin:10px 0}
summary{font-weight:600;padding:14px 0;color:#4cf06a}
a{color:#4cf06a}
img{width:38px;height:38px;object-fit:contain;vertical-align:middle;margin-right:8px;background:#fff;border-radius:50%;padding:3px;box-sizing:border-box}
nav{position:sticky;top:0;background:#050805;padding:8px 0}
input{box-sizing:border-box;width:100%;font-size:17px;padding:14px;border-radius:14px;border:2px solid #39e056;background:#0e1611;color:#eef6f0}
button{font-size:15px;margin:8px 6px 0 0;padding:10px 14px;border-radius:20px;border:1px solid #1f4a2c;background:#0e1f13;color:#4cf06a;font-weight:600}
button.on{background:#39e056;color:#04120a}
footer{text-align:center;margin:36px 0 12px;color:#93ab9a}
footer img{width:64px;height:64px;border-radius:16px;padding:0;display:block;margin:0 auto 8px;background:none}
</style>"""
GUION = """<script>
const secs=[...document.querySelectorAll('section')], bts=[...document.querySelectorAll('button[data-s]')], q=document.getElementById('q');
function ver(id){secs.forEach(x=>x.hidden=x.id!==id);bts.forEach(b=>b.classList.toggle('on',b.dataset.s===id))}
const limpio=t=>t.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
const fichas=[...document.querySelectorAll('#estudio>details,#nfl>details,#nba>details,#mlb>details,#equipos>details,#fut>details')].map(d=>[d,limpio(d.querySelector('summary').textContent)]);
function buscar(){const t=limpio(q.value.trim()), pocas=fichas.filter(x=>x[1].includes(t)).length<=12;
 if(t){ver('equipos');['nfl','nba','mlb','estudio'].forEach(i=>document.getElementById(i).hidden=false);document.getElementById('fut').hidden=false} else ver('estudio');
 fichas.forEach(([d,texto])=>{const hay=texto.includes(t);d.hidden=!!t&&!hay;d.open=!!t&&hay&&pocas})}
bts.forEach(b=>b.onclick=()=>{q.value='';buscar();ver(b.dataset.s)}); q.oninput=buscar; ver(location.hash.slice(1)||'estudio');
bts.forEach(b=>b.addEventListener('click',()=>location.hash=b.dataset.s));
// el contenido de cada partido o equipo se descarga solo al abrirlo
const piezas={}, traer=n=>piezas[n]??=fetch(`partidos/${n}.json?v=__VERSION__`).then(r=>{if(!r.ok)throw new Error(r.status);return r.json()}).catch(e=>{delete piezas[n];throw e});
async function abrir(d){const caja=d.querySelector(':scope>div');
 if(!caja||d.dataset.listo)return; d.dataset.listo='1';
 try{const p=await traer(d.dataset.pieza);
  if(d.dataset.clave!==undefined){caja.innerHTML=p[d.dataset.clave];return}
  caja.innerHTML=p.html+'<ul></ul><button class="mas"></button>';
  const ul=caja.querySelector(':scope>ul'), mas=caja.lastElementChild; let n=0;
  const seguir=()=>{const hasta=n?n+200:40;
   ul.insertAdjacentHTML('beforeend',p.filas.slice(n,hasta).map(([x,pick,tipo,extra])=>`<li><b>${x}</b> ${pick}<small>${p.logos}<br>${p.liga} · ${tipo} · ${p.pie}<br>${extra}</small></li>`).join(''));
   n=Math.min(hasta,p.filas.length); mas.hidden=n>=p.filas.length; mas.textContent=`Ver más mercados (quedan ${p.filas.length-n})`};
  mas.onclick=seguir; seguir();
 }catch(e){delete d.dataset.listo;window.revisarVersion?.();caja.innerHTML='<p>No se pudo cargar. Cierra y vuelve a abrir, o actualiza la página.</p>'}}
document.addEventListener('toggle',e=>{if(e.target.open&&e.target.dataset.pieza)abrir(e.target)},true);
</script>"""

def pago(precio):  # ganancia neta por cada $100, con comisión estimada
    costo = precio + .07 * precio * (1 - precio)
    return 100 * (1 - costo) / costo

def ganador(lst):
    """Probabilidad compuesta de ganar (o empatar) de un partido, ajustada a 100%."""
    v = {}
    for f in lst:
        if f["tipo"] in ("Partido · GAME", "GAME", "Empate") and "→ SÍ:" in f["pick"]:
            nombre = "Empate" if f["tipo"] == "Empate" else f["pick"].split("SÍ: ")[-1]
            v["Empate" if f["tipo"] == "Empate" else "Gana " + nombre] = final(f)
    if len(v) < (3 if lst[0]["liga"] == "Fútbol" else 2):
        return ""
    total = sum(v.values())
    return "<p><strong>Resultado (porcentaje compuesto):</strong> " + " · ".join(
        f"{html.escape(k)} {x / total:.0%}" for k, x in sorted(v.items(), key=lambda kv: -kv[1])) + "</p>"

def recordar(nuevo, ruta="docs/previo.json", horas=12):
    try:
        with open(ruta, encoding="utf-8") as fh:
            guardado = json.load(fh)
    except Exception:
        guardado = {}
    ahora = time.time()
    guardado = {k: v for k, v in guardado.items() if ahora - v[1] < horas * 3600}
    guardado.update({k: [v, ahora] for k, v in nuevo.items()})
    os.makedirs("docs", exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(guardado, fh, ensure_ascii=False)
    return {k: v[0] for k, v in guardado.items()}

def en_vivo(filas):
    """Script de la pestaña En vivo, con el porcentaje previo de cada partido."""
    previo = {}
    grupos = {}
    for f in filas:
        grupos.setdefault(f["partido"], []).append(f)
    for partido, lst in grupos.items():
        texto = ganador(lst)
        if texto:
            previo[partido] = html.unescape(re.sub("<[^>]+>", "", texto)).split(": ", 1)[-1]
    previo = recordar(previo)
    ligas = [(k, base.LIGAS[k]["ruta"]) for k in CFG] + [("Fútbol", "soccer/" + c) for c in futbol.LIGAS]
    return vivo.guion(ligas, previo)

PIEZAS, VERSION = "docs/partidos", str(int(time.time()))
ESCRITAS = set()

def pieza(clave, datos):
    """Guarda aparte un contenido que la página solo descarga al abrirlo. Devuelve su nombre."""
    nombre = hashlib.md5(clave.encode()).hexdigest()[:12]
    red.guardar_json(f"{PIEZAS}/{nombre}.json", datos)
    ESCRITAS.add(nombre)
    return nombre

def limpiar_piezas():   # quita los partidos que ya no salen en la página
    for ruta in glob.glob(f"{PIEZAS}/*.json"):
        if os.path.basename(ruta)[:-5] not in ESCRITAS:
            os.remove(ruta)

def favoritos(filas):
    """El equipo más probable de cada partido: {(liga, fecha, partido): fila}."""
    mejor = {}
    for f in filas:
        if f["tipo"] in ("Partido · GAME", "GAME") and "→ SÍ:" in f["pick"]:
            k = (f["liga"], f["fecha"], f["partido"])
            if k not in mejor or final(f) > final(mejor[k]):
                mejor[k] = f
    return mejor

def por_probabilidad(ganan):
    """Partidos de mayor a menor probabilidad de su favorito; con el mismo porcentaje, el que empieza antes."""
    return sorted(ganan, key=lambda k: (-final(ganan[k]), k[1], k[2]))

def deportes(ganan):
    """Deportes ordenados por su partido más probable; al final, los que no tienen partidos."""
    con = list(dict.fromkeys(k[0] for k in por_probabilidad(ganan)))
    return con + [x for x in (*CFG, "Fútbol") if x not in con]

def partidos(filas, liga):
    salida, grupos, ganan = "", {}, favoritos(filas)
    for f in filas:
        if f["liga"] == liga:
            grupos.setdefault((f["liga"], f["fecha"], f["partido"]), []).append(f)
    for partido in sorted(grupos, key=lambda k: (-final(ganan[k]) if k in ganan else 0, *k[1:])):
        lst = sorted(grupos[partido], key=lambda f: -final(f))
        logos = "".join(map(logo, partido[2].split(" @ ")))
        nombre = pieza("|".join(map(str, partido)), dict(
            html=ganador(lst) + INFO.get(partido, ""), logos=logos,
            pie=f"{hora_de(partido[1])}<br>{html.escape(partido[2])}", liga=partido[0],
            filas=[[f"{final(f):.0%}", html.escape(f["pick"]), f["tipo"], detalle_precio(f)] for f in lst]))
        g = ganan.get(partido)
        favorito = f" · {html.escape(g['pick'].split('SÍ: ')[-1])} {final(g):.0%}" if g else ""
        salida += (f'<details data-pieza="{nombre}"><summary>{logos} {html.escape(partido[2])}{favorito} ({len(lst)})</summary>'
                   '<div><p>Cargando…</p></div></details>')
    return salida

def pagina(filas, errores):
    def bloque(t, lst):
        return f"<h2>{t}</h2><ul>{''.join(map(tarjeta, lst)) or '<li>Nada hoy</li>'}</ul>"
    ganan = favoritos(filas)
    orden = por_probabilidad(ganan)
    fiables = [f for f in filas if f["modelo"] and f.get("estado") != "no pasa" and abs(f["equipos"] - f["mid"]) <= .08 and .2 <= f["precio"] <= .85]
    fiables.sort(key=lambda f: -final(f))
    lineas, tipos = "", {}
    for liga in deportes(ganan):
        suyos = [ganan[k] for k in orden if k[0] == liga]
        if suyos:
            f = suyos[0]
            lineas += (f"<li><b>{final(f):.0%}</b>{liga}: {html.escape(f['pick'].split('SÍ: ')[-1])}<small>{html.escape(f['partido'])} · {hora_de(f['fecha'])}<br>"
                       f"{len(suyos)} partidos · el favorito tiene de media un {sum(map(final, suyos)) / len(suyos):.0%}</small></li>")
    for f in fiables:   # ya van de mayor a menor: queda el primero de cada tipo
        tipos.setdefault(f["tipo"].split(" · ")[-1], f)
    prob = ("<p>Todo va de mayor a menor probabilidad. Que algo sea muy probable no significa que el precio compense.</p>"
            f"<h2>Deportes, por su partido más probable</h2><ul>{lineas or '<li>Nada hoy</li>'}</ul>")
    prob += bloque("Quién gana cada partido", [ganan[k] for k in orden])
    prob += bloque("Más probables (mercado y modelo coinciden)", fiables[:15])
    prob += bloque("El más probable de cada tipo de mercado", list(tipos.values()))
    gana = "<p>Más ganancia significa más riesgo: mira siempre el porcentaje.</p>"
    gana += bloque("Mayor pago entre opciones de 40% o más", sorted((f for f in fiables if f["mid"] >= .4), key=lambda f: f["precio"])[:15])
    combo = INFO.get("combos", "") + calculadora_combos.calculadora(filas, final)
    ligas = ""
    for liga in CFG:
        dentro = partidos(filas, liga) or "<p>Sin partidos con mercado abierto en los próximos 3 días (puede estar fuera de temporada).</p>"
        top = [f for f in fiables if f["liga"] == liga][:8]
        ligas += f'<section id="{liga.lower()}">{bloque(liga + ": más probables", top)}<h2>Partidos</h2>{dentro}</section>'
    hoy = datetime.now(ZoneInfo("America/Chicago")).strftime("%d/%m/%Y %H:%M (Fargo)")
    botones = "".join(f'<button data-s="{"fut" if x == "Fútbol" else x.lower()}">{x}</button>' for x in deportes(ganan))
    return (f'<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="apple-mobile-web-app-capable" content="yes"><title>Pro Edge AI</title><meta name="apple-mobile-web-app-title" content="Pro Edge AI"><meta name="theme-color" content="#07110b"><link rel="apple-touch-icon" href="icono.png"><link rel="icon" href="icono.png">{ESTILO}{bloqueo.CABECERA}'
            f'<h1><img src="icono.png" alt="">Pro Edge <span>AI</span></h1><p>Actualizado {hoy}. El número grande es la conclusión de la app: datos de los equipos combinados con Kalshi (sin modelo, solo Kalshi). No hay garantías.</p>'
            f'<p><strong>{html.escape(INFO.get("resumen", ""))}</strong></p><p>{html.escape(" | ".join(errores))}</p>{bloqueo.BOTON}<nav><input id="q" type="search" placeholder="Buscar equipo…">'
            '<button data-s="estudio">🧠 Conclusión</button><button data-s="vivo">🔴 En vivo</button>'
            f'{botones}<button data-s="valor">Valor</button><button data-s="kalshi">Kalshi real</button><button data-s="poly">Mejor cuota</button><button data-s="prob">Más probables</button><button data-s="gana">Mayor ganancia</button>'
            '<button data-s="combo">Combos</button><button data-s="equipos">Equipos</button><button data-s="hist">Aciertos</button><button data-s="calidad">Calidad</button></nav>'
            f'<section id="estudio">{INFO.get("estudio", "")}</section><section id="prob">{prob}</section><section id="gana">{gana}</section>'
            f'<section id="poly">{INFO.get("poly", "")}</section><section id="equipos">{INFO.get("equipos", "")}</section><section id="fut"><p>El mercado más probable no siempre es el que paga mejor. Estimaciones del modelo.</p>{INFO.get("fut", "") or "<p>Sin partidos con datos suficientes.</p>"}<h2>Mercados con porcentaje compuesto</h2>{partidos(filas, "Fútbol")}</section><section id="kalshi">{INFO.get("kalshi", "")}</section><section id="valor">{INFO.get("valor", "")}</section><section id="calidad">{INFO.get("calidad", "")}</section><section id="hist">{INFO.get("historial", "")}</section><section id="combo">{combo}</section>{ligas}{vivo.SECCION}<footer><img src="icono.png" alt="">Pro Edge AI</footer>{GUION.replace("__VERSION__", VERSION)}{en_vivo(filas)}{refresco.guion(VERSION)}{bloqueo.GUION}</html>')

APRENDIDO = {}

def combinar(filas, grupos):
    """Probabilidad combinada: 65% precio de Kalshi y 35% datos de los equipos (pesos sin validar)."""
    indice = {(liga, j["fecha"], f"{j['visita']} @ {j['local']}"): j for liga, js in grupos.items() for j in js}
    recorte = lambda x, m: max(-m, min(m, x))
    def puntos(j, equipo):
        return {"G": 1, "E": .5, "P": 0}[equipos.resultado(j, equipo)]
    for f in filas:
        f["equipos"], f["comb"] = None, f["mid"]
        if not f["modelo"]:
            continue
        ajuste = 0
        j = indice.get((f["liga"], f["fecha"], f["partido"]))
        if j and f["tipo"] in ("Partido · GAME", "GAME") and not f.get("aprendido"):
            lado = f["pick"].split("→ ")[-1]
            nombre = lado.split(": ", 1)[-1]
            ambos = (j["local"], j["visita"])
            eq = next((t for t in ambos if t == nombre or base.coincide(nombre, t)), None)
            if eq:
                rival = ambos[1] if eq == ambos[0] else ambos[0]
                jugados = [x for x in grupos[f["liga"]] if x["fin"]]
                forma = []
                for t in (eq, rival):
                    u = [puntos(x, t) for x in jugados if t in (x["local"], x["visita"])][-10:]
                    forma.append(sum(u) / len(u) if u else .5)
                duelos = [puntos(x, eq) for x in jugados if {x["local"], x["visita"]} == set(ambos)][-8:]
                ajuste = recorte(.06 * (forma[0] - forma[1]), .03)
                if duelos:
                    ajuste += recorte(.08 * (sum(duelos) / len(duelos) - .5) * len(duelos) / (len(duelos) + 6), .03)
                if lado.startswith("NO"):
                    ajuste = -ajuste
        f["equipos"] = max(.01, min(.99, f["p"] + ajuste))
        clave = (f["liga"], f["fecha"], f["partido"])
        if clave in APRENDIDO and j and f["tipo"] in ("Partido · GAME", "GAME"):
            lado = f["pick"].split("→ ")[-1]
            nombre = lado.split(": ", 1)[-1]
            local, visita = base.coincide(nombre, j["local"]), base.coincide(nombre, j["visita"])
            if local != visita:
                q = APRENDIDO[clave] if local else 1 - APRENDIDO[clave]
                f["equipos"] = max(.01, min(.99, 1 - q if lado.startswith("NO") else q))
        f["comb"] = .65 * f["mid"] + .35 * f["equipos"]

def final(f):
    """Datos de equipos combinados con Kalshi; sin modelo, solo Kalshi."""
    if f.get("equipos") is None:
        return f["mid"]
    if f.get("experto"):
        return experto.final(f)
    w = f.get("peso", control.PESO_INICIAL)
    return w * f["mid"] + (1 - w) * f["equipos"]

def registro(filas, jugados, ruta="docs/historial.json"):
    """Guarda el favorito de cada partido antes de jugarse y luego anota si acertó."""
    try:
        with open(ruta, encoding="utf-8") as fh:
            h = json.load(fh)
    except FileNotFoundError:
        h = {}
    for f in filas:   # solo hay partidos que no han empezado
        if f["tipo"] in ("Partido · GAME", "GAME") and "→ SÍ:" in f["pick"] and f["mid"] > .5:
            visita, local = f["partido"].split(" @ ")
            equipo = next((t for t in (local, visita) if base.coincide(f["pick"].split("SÍ: ")[-1], t)), None)
            if equipo:
                h[f"{f['partido']}|{f['fecha'].isoformat()}"] = dict(equipo=equipo, mid=f["mid"], p=f["equipos"], comb=f["comb"], ok=None)
    for j in jugados:
        x = h.get(f"{j['visita']} @ {j['local']}|{j['fecha'].isoformat()}")
        a, b = j["marc"]["home"][0], j["marc"]["away"][0]
        if x and j["fin"] and (a != b or j.get("futbol")):   # en fútbol empatar es fallar
            x["ok"] = a != b and x["equipo"] == (j["local"] if a > b else j["visita"])
        elif x and j["fin"] and a:   # empate de NFL: cuenta medio acierto, como paga Kalshi
            x["ok"] = .5
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(h, fh, ensure_ascii=False)
    r = [x for x in h.values() if x["ok"] is not None]
    if not r:
        return f"<ul><li>Registrando {len(h)} favoritos. Los resultados aparecerán cuando terminen los partidos.</li></ul>"
    ok, esperado = sum(x["ok"] for x in r), sum(x["mid"] for x in r)
    c = [x for x in r if x.get("p") is not None]
    nota = ""
    if c:
        brier = lambda k: sum((x[k] - x["ok"]) ** 2 for x in c) / len(c)
        nota = (f"<br>Error en {len(c)} partidos (menor es mejor): Kalshi {brier('mid'):.3f} · "
                f"equipos {brier('p'):.3f} · combinada {brier('comb'):.3f}")
    return (f"<ul><li><b>{ok / len(r):.0%}</b>Favoritos acertados<small>{ok:g} de {len(r)} · "
            f"según los precios se esperaban {esperado:.1f}{nota}<br>Con menos de 100 partidos, la diferencia puede ser suerte.</small></li></ul>")

def calibracion(liga, juegos):
    """Elo independiente del mercado: mide su calibración con partidos pasados."""
    cfg = base.LIGAS[liga]
    conv = [dict(j, terminado=j["fin"], pl=j["marc"]["home"][0], pv=j["marc"]["away"][0]) for j in juegos]
    elo, hist = base.entrenar(conv, cfg)
    prueba = hist[len(hist) // 3:]
    if len(prueba) < 100:
        return f"<p>{liga}: datos insuficientes para medir el modelo básico.</p>"
    n = len(prueba)
    brier = sum((p - g) ** 2 for p, g in prueba) / n
    logloss = -sum(math.log(max(p if g else 1 - p, 1e-6)) for p, g in prueba) / n
    ece, tabla = 0, ""
    for i in range(10):
        grupo = [(p, g) for p, g in prueba if min(int(p * 10), 9) == i]
        if grupo:
            pm, real = sum(p for p, _ in grupo) / len(grupo), sum(g for _, g in grupo) / len(grupo)
            ece += abs(pm - real) * len(grupo) / n
            tabla += f"<br>Predijo {pm:.0%} → ocurrió {real:.0%} ({len(grupo)} partidos)"
    info = (f"<ul><li><strong>{liga}: calibración del modelo (equipo local)</strong><small>Brier {brier:.3f} (0.250 = azar) · "
            f"log loss {logloss:.3f} · error de calibración {ece:.1%}{tabla}</small></li></ul>")
    if brier >= .25 or ece > .06:
        info += f"<p>{liga}: este modelo básico no pasa el control de calidad.</p>"
    return info

def oportunidades(filas):
    """Ganadores que pasan la regla de Conclusión (analista.veredicto) y cuyo porcentaje final supera en medio punto el precio con comisión.

    El margen se mide con el final y no con el estudio: en 176 compras pasadas con margen según un estudio propio,
    este decía 63%, acertaron 53% y se perdían 6,5 dólares por cada 100."""
    ops = []
    for f in filas:
        if f["tipo"] not in ("Partido · GAME", "GAME") or "→ SÍ:" not in f["pick"] or f.get("equipos") is None:
            continue
        costo = analista.costo(f["precio"])
        edge = f["comb"] - costo
        nombre, visita_local = f["pick"].split("SÍ: ")[-1], f["partido"].split(" @ ")
        equipo = next((t for t in visita_local if t == nombre or base.coincide(nombre, t)), None)
        if equipo and edge >= simulador.VENTAJA and analista.veredicto(f)[0] != "NO OPERAR":
            ops.append(dict(f, equipo=equipo, ia=f["comb"], edge=edge, costo=costo, decision=analista.veredicto(f)[0]))
    return ops

def tarjeta_valor(o):
    nivel = "pequeño" if o["edge"] < .03 else "interesante" if o["edge"] < .06 else "alto (revisa lesiones)"
    return (f"<li><b>+{o['edge'] * 100:.1f}</b>{logo(o['equipo'])}{html.escape(o['equipo'])}<small>{o['liga']} · {html.escape(o['partido'])}"
            f"<br>{o['decision']} · estudio {o['equipos']:.0%} · Kalshi {o['mid']:.0%} · final {o['comb']:.0%} · precio de compra {o['precio']:.0%} · margen {nivel}"
            f"<br>Según el final, por cada 100 dólares: {100 * o['edge'] / o['costo']:+.0f} · compra máxima aprox. {o['ia'] - .02:.0%}"
            f"<br>Probabilidad mínima para no perder: {o['costo']:.0%} · perderías {1 - o['ia']:.0%} de las veces"
            f"{'' if o['comb'] > .5 else '<br>No es lo más probable del partido: solo destaca por el precio'}</small></li>")

def precio_de(costo):
    """Precio ASK a partir del costo con comisión (inversa de precio + .07 * precio * (1 - precio))."""
    return (1.07 - math.sqrt(1.07 ** 2 - .28 * costo)) / .14

def resumen_clv(h):
    """CLV: precio justo justo antes del partido menos el precio al que se compró."""
    v = [x["cierre"] - x["precio"] for x in h.values() if x["ganancia"] is not None and x.get("cierre") is not None]
    if not v:
        return "<br>CLV: aún sin operaciones cerradas con precio de cierre."
    return (f"<br>CLV medio: {100 * sum(v) / len(v):+.1f} puntos en {len(v)} operaciones · compró mejor que el cierre en "
            f"{sum(x > 0 for x in v) / len(v):.0%}. El cierre es el último precio visto, hasta una hora o más antes del partido.")

def papel(ops, filas, jugados, ruta="docs/papel.json"):
    """Compra simulada de $100 en cada oportunidad, al primer precio visto. Guarda también el último antes del partido."""
    try:
        with open(ruta, encoding="utf-8") as fh:
            h = json.load(fh)
    except FileNotFoundError:
        h = {}
    for o in ops:
        h.setdefault(f"{o['partido']}|{o['fecha'].isoformat()}", dict(equipo=o["equipo"], costo=o["costo"], ia=o["ia"], regla=2, ganancia=None))
    for x in h.values():
        x.setdefault("precio", round(precio_de(x["costo"]), 4))   # también en las guardadas antes de este cambio
    for f in filas:   # solo hay partidos que no han empezado
        x = h.get(f"{f['partido']}|{f['fecha'].isoformat()}")
        if (x and f["tipo"] in ("Partido · GAME", "GAME") and "→ SÍ:" in f["pick"]
                and base.coincide(f["pick"].split("SÍ: ")[-1], x["equipo"])):
            x["cierre"], x["cierre_visto"] = f["mid"], datetime.now(timezone.utc).isoformat()
    for j in jugados:
        x = h.get(f"{j['visita']} @ {j['local']}|{j['fecha'].isoformat()}")
        a, b = j["marc"]["home"][0], j["marc"]["away"][0]
        if x and j["fin"] and a != b:
            gano = x["equipo"] == (j["local"] if a > b else j["visita"])
            x["ganancia"] = 100 * (1 - x["costo"]) / x["costo"] if gano else -100
        elif x and j["fin"] and j.get("futbol"):   # en fútbol, si empatan pierde
            x["ganancia"] = -100
        elif x and j["fin"] and a:   # empate de NFL: cada contrato paga 50¢
            x["ganancia"], x["empate"] = 100 * (.5 - x["costo"]) / x["costo"], True
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(h, fh, ensure_ascii=False)
    r = [x["ganancia"] for x in h.values() if x["ganancia"] is not None]
    ganadas = sum(x["ganancia"] > 0 and not x.get("empate") for x in h.values() if x["ganancia"] is not None)
    empates = sum(bool(x.get("empate")) for x in h.values())
    if not r:
        return f"<ul><li>Operaciones simuladas abiertas: {len(h)}. Aún sin resultados.</li></ul>"
    return (f"<ul><li><strong>Operaciones simuladas</strong><small>{len(r)} cerradas · ganadas {ganadas} · empates {empates} · "
            f"resultado ${sum(r):+.0f} · ROI {sum(r) / (100 * len(r)):+.1%}<br>Con menos de 200 operaciones no demuestra ventaja.{resumen_clv(h)}</small></li></ul>")

def main():
    inicio = time.time()
    filas, errores, jugados, calidad = [], [], [], []
    por_liga = {}
    cargar_plantillas()
    # todo lo que no depende de otra cosa se descarga a la vez
    grupo = ThreadPoolExecutor(12)
    t_eventos, t_futbol = grupo.submit(eventos_kalshi), grupo.submit(futbol.descargar, errores)
    t_juegos = {liga: grupo.submit(descargar, liga) for liga in CFG}
    t_ia = grupo.submit(experto.leer_ia, errores)
    t_lesiones = {liga: grupo.submit(lesionados, base.LIGAS[liga]["ruta"]) for liga in CFG}
    try:
        eventos = t_eventos.result()
    except requests.RequestException as e:
        print("Kalshi no respondió; se conserva la página anterior:", e)
        return
    # después de los precios, para no repartir con ellos el cupo de Kalshi
    t_liquidados = {liga: grupo.submit(estudio.eventos_liquidados, liga) for liga in CFG}
    grupo.shutdown(wait=False)
    for liga, cfg in CFG.items():
        try:
            juegos = t_juegos[liga].result()
            filas += analizar(liga, cfg, juegos, eventos)
            try:
                lesiones = t_lesiones[liga].result()
            except Exception:
                lesiones = {}; errores.append(f"{liga}: sin lista de lesionados")
            if lesiones:
                INFO[("lesiones", liga)] = lesiones
            contexto(liga, juegos, lesiones)
            jugados += juegos
            por_liga[liga] = juegos
            probs, nota = aprende.entrenar(liga, juegos, base.LIGAS[liga])
            APRENDIDO.update(probs)
            if liga not in experto.LIGAS:
                experto.solo_casas(liga, probs)
            else:
                try:   # si falla, queda el método anterior
                    APRENDIDO.update(experto.analizar(liga, base.LIGAS[liga]["ruta"], juegos, BAJAS.get(base.LIGAS[liga]["ruta"], {}), t_ia.result(),
                        lambda e, nombre, ruta=base.LIGAS[liga]["ruta"]: bool(nombre) and html.escape(nombre) in plantilla(ruta, e)))
                    experto.mercados(liga, juegos, filas, MODELOS[liga])
                except Exception as e:
                    errores.append(f"{liga}: sin bajas ni casas de apuestas en el porcentaje ({type(e).__name__})")
            calidad += [calibracion(liga, juegos), nota]
        except Exception as e:
            errores.append(f"{liga}: error {e}")
    try:
        f_filas, f_juegos, f_calidad = futbol.analizar(eventos, t_futbol.result(), INFO, LOGOS)
        filas += f_filas
        jugados += f_juegos
        calidad.append(f_calidad)
    except Exception as e:
        errores.append(f"Fútbol: error {type(e).__name__}")
    combinar(filas, dict(por_liga, **{"Fútbol": locals().get("f_juegos", [])}))
    for f in filas:
        experto.mezclar(f)
    experto.publicar(filas)
    INFO["control"] = control.aplicar(filas, errores, final)
    for f in filas:
        f["comb"] = final(f)
    ops = oportunidades(filas)
    INFO["historial"] = registro(filas, jugados)
    try:
        poly.cargar(filas, errores)
    except Exception as e:
        errores.append(f"Polymarket: error {type(e).__name__}")
    try:   # sin dinero real; solo guarda un archivo, no sale en la página
        simulador.actualizar(filas, final)
    except Exception as e:
        print("Simulación: error", type(e).__name__, e)
    try:
        INFO["combos"] = combos_dia.actualizar(filas, final, errores)
    except Exception as e:
        errores.append(f"Combos: error {type(e).__name__}")
    fuentes.agregar(dict(por_liga, **{"Fútbol": locals().get("f_juegos", [])}), INFO, errores)
    equipos.previos(dict(por_liga, **{"Fútbol": locals().get("f_juegos", [])}), INFO)
    INFO["equipos"] = equipos.fichas(dict(por_liga, **{"Fútbol": locals().get("f_juegos", [])}), ops, plantilla,
                                     {k: v["ruta"] for k, v in base.LIGAS.items()}, logo, pieza)
    try:   # después de fuentes y equipos, para que la conclusión quede arriba de cada partido
        INFO["estudio"] = analista.analizar(filas, dict(por_liga, **{"Fútbol": locals().get("f_juegos", [])}), INFO, logo)
    except Exception as e:
        errores.append(f"Estudio: error {type(e).__name__}")
    tarjetas = "".join(map(tarjeta_valor, sorted(ops, key=lambda o: -o["edge"] / o["costo"])))
    INFO["valor"] = ("<h2>Oportunidades de valor</h2><p>Ganadores cuyo porcentaje final supera lo que cuestan con comisión. Ninguna sale aquí si Conclusión dice NO OPERAR sobre ese equipo. Sin demostrar con dinero: úsalas primero en simulación.</p>"
                     f"<ul>{tarjetas or '<li>Ahora ninguna: con el porcentaje final, ningún precio deja margen después de la comisión</li>'}</ul>")
    INFO["calidad"] = INFO.get("control", "") + papel(ops, filas, jugados, "docs/papel.json") + "".join(calidad)
    datos, avisos = estudio.actualizar(por_liga, t_liquidados)
    errores += avisos
    validas, tabla = estudio.analizar(datos)
    hist = [f for f in filas if f["tipo"] in ("Partido · GAME", "GAME") and "→ SÍ:" in f["pick"]
            and (f["liga"], min(int(f["precio"] * 10), 9)) in validas]
    INFO["kalshi"] = (f"<h2>Ventaja histórica en Kalshi</h2><p>{len(datos)} mercados reales estudiados. "
                      "Solo cuentan franjas con 200+ casos, ganancia antigua y reciente.</p>"
                      f"<ul>{''.join(map(tarjeta, sorted(hist, key=lambda f: -final(f)))) or '<li>NO BET: ninguna ventaja demostrada hoy</li>'}</ul><ul>{tabla}</ul>")
    ganan = favoritos(filas)
    puesto = {k: i for i, k in enumerate(por_probabilidad(ganan))}
    try:
        INFO["poly"] = poly.comparar(sorted(filas, key=lambda f: (puesto.get((f["liga"], f["fecha"], f["partido"]), len(puesto)), -final(f))), jugados)
    except Exception as e:
        errores.append(f"Mejor cuota: error {type(e).__name__}")
    mejor = max(ops, key=lambda o: o["edge"], default=None)
    INFO["resumen"] = (f"Ventaja estimada hoy: {len(ops)} oportunidades. Mayor: {mejor['equipo']} +{mejor['edge'] * 100:.1f} puntos (ver Valor)."
                       if mejor else "Ventaja estadística hoy: ninguna detectada (NO BET).")
    guardar_plantillas()
    os.makedirs("docs", exist_ok=True)
    with open("docs/icono.png", "wb") as fh:
        fh.write(base64.b64decode(ICONO))
    with open("docs/index.html", "w", encoding="utf-8") as fh:
        fh.write(pagina(filas, errores))
    red.guardar_json(refresco.RUTA, {"v": VERSION})
    limpiar_piezas()
    print(len(filas), "predicciones", errores, f"en {time.time() - inicio:.0f} s")

if __name__ == "__main__":
    main()
