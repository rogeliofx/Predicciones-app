#!/usr/bin/env python3
"""Genera docs/index.html con probabilidades NFL, NBA y MLB. Requiere predictor_deportivo.py."""
import html, json, math, os, re, time
from datetime import datetime, timedelta, timezone, date
from zoneinfo import ZoneInfo
from urllib.parse import quote_plus
import requests
import predictor_deportivo as base
import estudio
import poly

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
            juegos[ev["id"]] = dict(id=ev["id"],
                fecha=datetime.fromisoformat(ev["date"].replace("Z", "+00:00")),
                local=L["home"]["team"]["displayName"], visita=L["away"]["team"]["displayName"],
                marc={k: (int(L[k].get("score") or 0), [q.get("value", 0) for q in L[k].get("linescores", [])]) for k in L},
                equipos={x["team"]["displayName"]: (x["team"].get("id"), x["team"].get("logo", "")) for x in L.values()},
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

def plantilla(ruta, ident):
    try:
        r = requests.get(f"https://site.api.espn.com/apis/site/v2/sports/{ruta}/teams/{ident}/roster", timeout=30)
        r.raise_for_status()
        atletas = []
        for a in r.json().get("athletes", []):
            atletas += a.get("items", [a])   # NFL y MLB agrupan por posición
        return "".join(f"<br>{html.escape(a.get('displayName', '?'))} · {html.escape(a.get('position', {}).get('abbreviation', ''))}"
                       for a in atletas) or "<br>sin datos"
    except Exception:
        return "<br>no disponible"

def detalles(ruta, ident):
    """Datos extra del partido. Cada bloque se omite si ESPN no lo trae."""
    try:
        r = requests.get(f"https://site.api.espn.com/apis/site/v2/sports/{ruta}/summary", params={"event": ident}, timeout=30)
        r.raise_for_status()
        d = r.json()
    except Exception:
        return ""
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
    ahora, cache = datetime.now(timezone.utc), {}
    for j in juegos:
        if not (j["pre"] and ahora < j["fecha"] < ahora + timedelta(days=3)):
            continue
        for eq, (ident, url) in j.get("equipos", {}).items():
            LOGOS[eq] = url
            if ident and eq not in cache:
                cache[eq] = plantilla(base.LIGAS[liga]["ruta"], ident)
        texto = []
        for eq, lado, nombre in ((j["visita"], "away", "fuera"), (j["local"], "home", "en casa")):
            bajas = ", ".join(lesiones.get(eq, [])[:10]) or "sin datos"
            texto.append(f"<p>{logo(eq)} <strong>{html.escape(eq)}</strong><br>{temporada(juegos, eq)}<br>Últimos 5: {forma(juegos, eq, None)} · {nombre}: {forma(juegos, eq, lado)}"
                         f"<br>Lesionados: {html.escape(bajas)}</p>"
                         f"<details><summary>Plantilla</summary><p>{cache.get(eq, '<br>sin datos')}</p></details>")
        texto.append(detalles(base.LIGAS[liga]["ruta"], j.get("id")))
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
    hora = f["fecha"].astimezone(ZoneInfo("America/Chicago")).strftime("%d/%m %H:%M (Fargo)")
    extra = f"precio {f['precio']:.0%} · sin modelo"
    if f["modelo"]:
        aviso = " ⚠️ no coinciden: no confiar" if abs(f["p"] - f["mid"]) > .08 else ""
        extra = f"mercado {f['mid']:.0%} · modelo {f['p']:.0%} · precio {f['precio']:.0%}{aviso}"
    extra += f"<br>Si aciertas ganas ${pago(f['precio']):.0f} por cada $100; si fallas pierdes los $100"
    return (f"<li><b>{f['mid']:.0%}</b> {html.escape(f['pick'])}<small>{''.join(map(logo, f['partido'].split(' @ ')))}<br>{f['liga']} · {f['tipo']} · {hora}<br>"
            f"{html.escape(f['partido'])}<br>{extra}</small></li>")

ESTILO = """<style>:root{color-scheme:light}
body{font:17px -apple-system,sans-serif;max-width:760px;margin:auto;padding:16px;background:#eef4ff;color:#0f1f3d}
h1{background:linear-gradient(135deg,#1346d8,#12b5cb);color:#fff;padding:24px;border-radius:20px;margin:0 0 12px}
h2{color:#1346d8;margin-top:28px}
ul{list-style:none;padding:0}
li{background:#fff;border-radius:16px;padding:14px;margin:10px 0;box-shadow:0 2px 10px #1346d81f;border-left:6px solid #1346d8}
b{display:inline-block;font-size:1.3em;margin-right:10px;padding:4px 12px;border-radius:10px;background:#e3edff;color:#1346d8}
small{display:block;color:#5a6b8c;margin-top:8px;line-height:1.5}
details{background:#dbe8ff;border-radius:16px;padding:0 14px;margin:10px 0}
summary{font-weight:600;padding:14px 0;color:#1346d8}
a{color:#1346d8}
img{width:38px;height:38px;object-fit:contain;vertical-align:middle;margin-right:8px}
nav{position:sticky;top:0;background:#eef4ff;padding:8px 0}
input{box-sizing:border-box;width:100%;font-size:17px;padding:14px;border-radius:14px;border:2px solid #1346d8}
button{font-size:15px;margin:8px 6px 0 0;padding:10px 14px;border-radius:20px;border:0;background:#dbe8ff;color:#1346d8;font-weight:600}
button.on{background:#1346d8;color:#fff}
</style>"""
GUION = """<script>
const secs=[...document.querySelectorAll('section')], bts=[...document.querySelectorAll('button')], q=document.getElementById('q');
function ver(id){secs.forEach(x=>x.hidden=x.id!==id);bts.forEach(b=>b.classList.toggle('on',b.dataset.s===id))}
const limpio=t=>t.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
function buscar(){const t=limpio(q.value.trim());
 if(t)ver('todos'); else ver('prob');
 document.querySelectorAll('#todos>details').forEach(d=>{const hay=limpio(d.querySelector('summary').textContent).includes(t);d.hidden=!!t&&!hay;d.open=!!t&&hay})}
bts.forEach(b=>b.onclick=()=>{q.value='';buscar();ver(b.dataset.s)}); q.oninput=buscar; ver('prob');
</script>"""

def pago(precio):  # ganancia neta por cada $100, con comisión estimada
    costo = precio + .07 * precio * (1 - precio)
    return 100 * (1 - costo) / costo

def combos(favoritos):
    mejores = sorted(favoritos, key=lambda f: -f["mid"])
    salida = []
    for legs in (mejores[:2], mejores[:3], mejores[3:6]):
        if len(legs) < 2:
            continue
        prob, precio = math.prod(f["mid"] for f in legs), math.prod(f["precio"] for f in legs)
        lista = "".join(f"<br>• {html.escape(f['pick'].split(': ')[-1])} ({f['mid']:.0%}) · {html.escape(f['partido'])}" for f in legs)
        salida.append(f"<li><b>{prob:.0%}</b>Combo de {len(legs)}<small>{lista}<br>Pasan todos: {prob:.0%} · falla alguno: {1 - prob:.0%}"
                      f"<br>Ganancia teórica por $100: ${100 / precio - 100:.0f} (antes de comisiones; confirma el precio real en Kalshi)</small></li>")
    return "".join(salida) or "<li>No hay suficientes favoritos fiables hoy</li>"

def pagina(filas, errores):
    def bloque(t, lst):
        return f"<h2>{t}</h2><ul>{''.join(map(tarjeta, lst)) or '<li>Nada hoy</li>'}</ul>"
    ganan = {}
    for f in filas:
        if f["tipo"] in ("Partido · GAME", "GAME") and "→ SÍ:" in f["pick"]:
            k = (f["fecha"], f["partido"])
            if k not in ganan or f["mid"] > ganan[k]["mid"]:
                ganan[k] = f
    fiables = [f for f in filas if f["modelo"] and abs(f["p"] - f["mid"]) <= .08 and .2 <= f["precio"] <= .85]
    prob = bloque("Quién gana cada partido", [ganan[k] for k in sorted(ganan)])
    prob += bloque("Más probables (mercado y modelo coinciden)", sorted(fiables, key=lambda f: -f["mid"])[:15])
    gana = "<p>Más ganancia significa más riesgo: mira siempre el porcentaje.</p>"
    gana += bloque("Mayor pago entre opciones de 40% o más", sorted((f for f in fiables if f["mid"] >= .4), key=lambda f: f["precio"])[:15])
    combo = "<p>Cada partido extra baja la probabilidad. Los combos suelen costar más de lo que valen.</p>"
    combo += f"<ul>{combos([f for f in ganan.values() if f['modelo'] and abs(f['p'] - f['mid']) <= .08])}</ul>"
    todos = ""
    for partido in sorted({(f["liga"], f["fecha"], f["partido"]) for f in filas}):
        lst = sorted((f for f in filas if (f["liga"], f["fecha"], f["partido"]) == partido), key=lambda f: -f["mid"])
        todos += f"<details><summary>{''.join(map(logo, partido[2].split(' @ ')))} {partido[0]}: {html.escape(partido[2])} ({len(lst)})</summary>{INFO.get(partido, '')}<ul>{''.join(map(tarjeta, lst))}</ul></details>"
    hoy = datetime.now(ZoneInfo("America/Chicago")).strftime("%d/%m/%Y %H:%M (Fargo)")
    return (f'<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta name="apple-mobile-web-app-capable" content="yes"><title>Predicciones</title>{ESTILO}'
            f'<h1>Predicciones</h1><p>Actualizado {hoy}. El número grande es la probabilidad según el mercado. No hay garantías.</p>'
            f'<p><strong>{html.escape(INFO.get("resumen", ""))}</strong></p><p>{html.escape(" | ".join(errores))}</p><nav><input id="q" type="search" placeholder="Buscar equipo…">'
            '<button data-s="valor">Valor</button><button data-s="kalshi">Kalshi real</button><button data-s="poly">Vs Polymarket</button><button data-s="prob">Más probables</button><button data-s="gana">Mayor ganancia</button>'
            '<button data-s="combo">Combos</button><button data-s="todos">Partidos</button><button data-s="hist">Aciertos</button><button data-s="calidad">Calidad</button></nav>'
            f'<section id="prob">{prob}</section><section id="gana">{gana}</section>'
            f'<section id="poly">{INFO.get("poly", "")}</section><section id="kalshi">{INFO.get("kalshi", "")}</section><section id="valor">{INFO.get("valor", "")}</section><section id="calidad">{INFO.get("calidad", "")}</section><section id="hist">{INFO.get("historial", "")}</section><section id="combo">{combo}</section><section id="todos">{todos}</section>{GUION}</html>')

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
                h[f"{f['partido']}|{f['fecha'].isoformat()}"] = dict(equipo=equipo, mid=f["mid"], ok=None)
    for j in jugados:
        x = h.get(f"{j['visita']} @ {j['local']}|{j['fecha'].isoformat()}")
        a, b = j["marc"]["home"][0], j["marc"]["away"][0]
        if x and j["fin"] and a != b:
            x["ok"] = x["equipo"] == (j["local"] if a > b else j["visita"])
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(h, fh, ensure_ascii=False)
    r = [x for x in h.values() if x["ok"] is not None]
    if not r:
        return f"<ul><li>Registrando {len(h)} favoritos. Los resultados aparecerán cuando terminen los partidos.</li></ul>"
    ok, esperado = sum(x["ok"] for x in r), sum(x["mid"] for x in r)
    return (f"<ul><li><b>{ok / len(r):.0%}</b>Favoritos acertados<small>{ok} de {len(r)} · "
            f"según los precios se esperaban {esperado:.1f}<br>Con menos de 100 partidos, la diferencia puede ser suerte.</small></li></ul>")

def valor_y_calibracion(liga, juegos, filas):
    """Elo independiente del mercado: mide su calibración y busca valor en mercados de ganador."""
    cfg = base.LIGAS[liga]
    conv = [dict(j, terminado=j["fin"], pl=j["marc"]["home"][0], pv=j["marc"]["away"][0]) for j in juegos]
    elo, hist = base.entrenar(conv, cfg)
    prueba = hist[len(hist) // 3:]
    if len(prueba) < 100:
        return [], f"<p>{liga}: datos insuficientes. NO BET.</p>"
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
    ops = []
    if brier >= .25 or ece > .06:
        return ops, info + f"<p>{liga}: el modelo no pasa el control de calidad. NO BET.</p>"
    por_partido = {(j["fecha"], f"{j['visita']} @ {j['local']}"): j for j in conv}
    for f in filas:
        j = por_partido.get((f["fecha"], f["partido"]))
        if not (j and f["liga"] == liga and f["modelo"] and f["tipo"] in ("Partido · GAME", "GAME") and "→ SÍ:" in f["pick"]):
            continue
        pl = base.prob_local(elo, j, cfg)
        nombre = f["pick"].split("SÍ: ")[-1]
        equipo = next((t for t in (j["local"], j["visita"]) if base.coincide(nombre, t)), None)
        if not equipo:
            continue
        p = pl if equipo == j["local"] else 1 - pl
        costo = f["precio"] + .07 * f["precio"] * (1 - f["precio"])
        edge = p - costo
        # exige ventaja, acuerdo entre modelos y que no sea una diferencia sospechosa
        if edge >= .02 and abs(p - f["p"]) <= .08 and p - f["mid"] <= .12:
            ops.append(dict(f, equipo=equipo, ia=p, otro=f["p"], edge=edge, costo=costo))
    return ops, info

def tarjeta_valor(o):
    nivel = "moderada" if o["edge"] < .05 else "interesante" if o["edge"] < .08 else "alta (revisa lesiones)"
    return (f"<li><b>+{o['edge'] * 100:.1f}</b>{logo(o['equipo'])}{html.escape(o['equipo'])}<small>{o['liga']} · {html.escape(o['partido'])}"
            f"<br>Pinnacle {o['ia']:.0%} (modelo propio {o['otro']:.0%}) · precio ASK {o['precio']:.0%} · ventaja {nivel}"
            f"<br>Cuota de Pinnacle de hace {o.get('edad', 0):.0f} h<br>Valor esperado por cada 100 dólares: {100 * o['edge'] / o['costo']:+.0f} · compra máxima aprox. {o['ia'] - .04:.0%}"
            f"<br>Probabilidad mínima para no perder: {o['costo']:.0%} · perderías {1 - o['ia']:.0%} de las veces</small></li>")

def papel(ops, jugados, ruta="docs/papel.json"):
    """Compra simulada de $100 en cada oportunidad, al primer precio visto."""
    try:
        with open(ruta, encoding="utf-8") as fh:
            h = json.load(fh)
    except FileNotFoundError:
        h = {}
    for o in ops:
        h.setdefault(f"{o['partido']}|{o['fecha'].isoformat()}", dict(equipo=o["equipo"], costo=o["costo"], ia=o["ia"], ganancia=None))
    for j in jugados:
        x = h.get(f"{j['visita']} @ {j['local']}|{j['fecha'].isoformat()}")
        a, b = j["marc"]["home"][0], j["marc"]["away"][0]
        if x and j["fin"] and a != b:
            gano = x["equipo"] == (j["local"] if a > b else j["visita"])
            x["ganancia"] = 100 * (1 - x["costo"]) / x["costo"] if gano else -100
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(h, fh, ensure_ascii=False)
    r = [x["ganancia"] for x in h.values() if x["ganancia"] is not None]
    if not r:
        return f"<ul><li>Operaciones simuladas abiertas: {len(h)}. Aún sin resultados.</li></ul>"
    return (f"<ul><li><strong>Operaciones simuladas</strong><small>{len(r)} cerradas · ganadas {sum(g > 0 for g in r)} · "
            f"resultado ${sum(r):+.0f} · ROI {sum(r) / (100 * len(r)):+.1%}<br>Con menos de 200 operaciones no demuestra ventaja.</small></li></ul>")

DEPORTE = {"NFL": "americanfootball_nfl", "NBA": "basketball_nba", "MLB": "baseball_mlb"}

def cuotas_pinnacle(liga, clave, ruta="docs/cuotas.json"):
    """Pide cuotas como máximo cada 6 horas para no agotar el plan gratis."""
    try:
        with open(ruta, encoding="utf-8") as fh:
            cache = json.load(fh)
    except FileNotFoundError:
        cache = {}
    x = cache.get(liga)
    if x and time.time() - x["hora"] < 5.8 * 3600:
        return x["eventos"], (time.time() - x["hora"]) / 3600
    r = requests.get(f"https://api.the-odds-api.com/v4/sports/{DEPORTE[liga]}/odds", timeout=30,
                     params={"apiKey": clave, "bookmakers": "pinnacle", "markets": "h2h", "oddsFormat": "decimal"})
    r.raise_for_status()
    cache[liga] = dict(hora=time.time(), eventos=r.json())
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(cache, fh)
    return cache[liga]["eventos"], 0

def comparar(liga, juegos, filas):
    """Compara el precio de Kalshi con la probabilidad de Pinnacle sin margen."""
    clave = os.environ.get("ODDS_API_KEY")
    if not clave:
        return [], "Falta configurar ODDS_API_KEY: sin comparación con Pinnacle."
    ahora = datetime.now(timezone.utc)
    if not any(j["pre"] and ahora < j["fecha"] < ahora + timedelta(days=3) for j in juegos):
        return [], None   # no gastar créditos sin partidos
    try:
        eventos, edad = cuotas_pinnacle(liga, clave)
    except Exception as e:   # no mostrar la URL: contiene la clave
        return [], f"{liga}: no se pudieron leer las cuotas ({type(e).__name__})."
    norma = lambda n: n.replace("Los Angeles Clippers", "LA Clippers")
    ops = []
    for ev in eventos:
        inicio = datetime.fromisoformat(ev["commence_time"].replace("Z", "+00:00"))
        if inicio <= ahora:
            continue   # cuotas en vivo no comparables
        try:
            cuotas = {norma(o["name"]): 1 / o["price"] for o in ev["bookmakers"][0]["markets"][0]["outcomes"]}
        except (IndexError, KeyError):
            continue
        for f in filas:
            if not (f["liga"] == liga and f["tipo"] in ("Partido · GAME", "GAME") and "→ SÍ:" in f["pick"]
                    and f["partido"] == f"{norma(ev['away_team'])} @ {norma(ev['home_team'])}"
                    and abs((f["fecha"] - inicio).total_seconds()) < 43200 and len(cuotas) == 2):
                continue
            equipo = next((t for t in cuotas if base.coincide(f["pick"].split("SÍ: ")[-1], t)), None)
            if not equipo:
                continue
            p = cuotas[equipo] / sum(cuotas.values())
            costo = f["precio"] + .07 * f["precio"] * (1 - f["precio"])
            if .02 <= p - costo <= .15:
                ops.append(dict(f, equipo=equipo, ia=p, otro=f["p"], edge=p - costo, costo=costo, edad=edad))
    return ops, None

def main():
    filas, errores, jugados, ops, calidad = [], [], [], [], []
    por_liga = {}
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
            jugados += juegos
            por_liga[liga] = juegos
            o, c = valor_y_calibracion(liga, juegos, filas)
            o, aviso = comparar(liga, juegos, filas)
            ops += o
            if aviso:
                errores.append(aviso)
            calidad.append(c)
        except Exception as e:
            errores.append(f"{liga}: error {e}")
    INFO["historial"] = registro(filas, jugados)
    tarjetas = "".join(map(tarjeta_valor, sorted(ops, key=lambda o: -o["edge"] / o["costo"])))
    INFO["valor"] = ("<h2>Oportunidades de valor</h2><p>Precio de Kalshi por debajo de Pinnacle. Confirma que siga así antes de operar; usa primero la simulación.</p>"
                     f"<ul>{tarjetas or '<li>NO BET: sin oportunidad que cumpla los criterios</li>'}</ul>")
    INFO["calidad"] = papel(ops, jugados, "docs/papel_pinnacle.json") + "".join(calidad)
    datos, avisos = estudio.actualizar(por_liga)
    errores += avisos
    validas, tabla = estudio.analizar(datos)
    hist = [f for f in filas if f["tipo"] in ("Partido · GAME", "GAME") and "→ SÍ:" in f["pick"]
            and (f["liga"], min(int(f["precio"] * 10), 9)) in validas]
    INFO["kalshi"] = (f"<h2>Ventaja histórica en Kalshi</h2><p>{len(datos)} mercados reales estudiados. "
                      "Solo cuentan franjas con 200+ casos, ganancia antigua y reciente.</p>"
                      f"<ul>{''.join(map(tarjeta, hist)) or '<li>NO BET: ninguna ventaja demostrada hoy</li>'}</ul><ul>{tabla}</ul>")
    texto, avisos = poly.comparar(filas, jugados)
    errores += avisos
    INFO["poly"] = "<h2>Kalshi vs Polymarket</h2><p>Precios de Polymarket internacional, no de Polymarket US.</p>" + texto
    mejor = max(ops, key=lambda o: o["edge"], default=None)
    INFO["resumen"] = (f"Ventaja estimada hoy: {len(ops)} oportunidades. Mayor: {mejor['equipo']} +{mejor['edge'] * 100:.1f} puntos (ver Valor)."
                       if mejor else "Ventaja estadística hoy: ninguna detectada (NO BET).")
    os.makedirs("docs", exist_ok=True)
    with open("docs/index.html", "w", encoding="utf-8") as fh:
        fh.write(pagina(filas, errores))
    print(len(filas), "predicciones", errores)

if __name__ == "__main__":
    main()
