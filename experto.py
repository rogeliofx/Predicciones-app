"""Analista experto: nivel del equipo, bajas, cansancio, mariscal de campo, casas de apuestas y lectura de noticias con IA.

Solo aporta números: por decisión de Rogelio, la app no muestra al analista ni a la IA. El porqué queda en docs/experto.json.

Los coeficientes salen de partidos reales (NBA 2023-27: 4.474; NFL 2018-27: 2.475), prediciendo siempre con datos anteriores
a cada partido, salvo las alineaciones: se usó quién jugó de verdad. En NBA (1.834 partidos) el error propio es 0,205 sabiendo
quién juega y 0,210 sin saberlo; en vivo, con el parte médico, debería quedar entre los dos.
"""
import math, re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import NormalDist
import red

RESUMEN = "https://site.api.espn.com/apis/site/v2/sports/{}/summary"
CUADRO = "https://site.api.espn.com/apis/site/v2/sports/{}/teams/{}/depthcharts"
CAJAS = "docs/cache/cajas/{}-{}.json"   # estadísticas de jugadores de cada partido terminado, un archivo por mes
# lo escribe la tarea diaria de IA; va en otra rama para no mezclarse con los datos de cada hora
IA = "https://raw.githubusercontent.com/rogeliofx/predicciones-app/claude/project-thread-p0cknn/ia/analisis.json"
IA_HORAS, IA_TOPE, IA_CAMBIO = 30, .12, .06   # cuánto dura un análisis de IA y cuánto puede mover el número del analista
# Kalshi, casas y analista para el ganador. En 4.238 partidos de NBA, NFL y MLB, cuanto más peso propio, peor: con 10% iguala a Kalshi.
PESOS, PESOS_SIN_CASAS = (.45, .45, .10), (.90, 0, .10)
# hándicap, totales, mitades y cuartos (las casas ya están dentro del número propio): con precios de Kalshi de 302 y 91 partidos
PESOS_LINEAS = {"NBA": (.80, 0, .20), "NFL": (.90, 0, .10)}
AUSENCIA = {"out": 1, "injured reserve": 1, "suspension": 1, "doubtful": .9, "questionable": .5, "day-to-day": .5}
COMENTARIO = (("probable", .15), ("should play", .15), ("expected to play", .15), ("doubtful", .9))   # matiza a los que están en duda
LIGAS = ("NBA", "NFL")
CASAS, LINEAS, PRONOSTICO_ESPN, ANALISIS = {}, {}, {}, {}

recorte = lambda x, m: max(-m, min(m, x))
sigmoide = lambda z: 1 / (1 + math.exp(-recorte(z, 30)))

# ---------- datos ----------

COLUMNAS = {"NBA": "MIN PTS FG 3PT FT REB AST TO STL BLK OREB DREB PF +/-".split(),
            "NFL": "completions/passingAttempts passingYards yardsPerPassAttempt passingTouchdowns interceptions sacks-sackYardsLost".split()}

def leer_caja(liga, d):
    """Del resumen de un partido: ({equipo: [[jugador, ...]]}, {jugador: nombre})."""
    salida, nombres = {}, {}
    for t in (d.get("boxscore") or {}).get("players", []):
        lista = salida.setdefault(str(t["team"]["id"]), [])
        for s in t.get("statistics", []):
            if liga == "NFL" and s.get("name") != "passing":
                continue
            esperadas = COLUMNAS[liga]
            if (s.get("names") or s.get("keys") or [])[:len(esperadas)] != esperadas:
                raise RuntimeError("ESPN cambió las columnas")   # mejor sin dato que con un dato equivocado
            for a in s.get("athletes", []):
                try:
                    fila = (valor_nba if liga == "NBA" else valor_qb)(a["stats"])
                except (ValueError, IndexError, KeyError):
                    continue   # no jugó
                lista.append([a["athlete"]["id"], *fila])
                nombres[a["athlete"]["id"]] = a["athlete"].get("displayName", "?")
    return salida, nombres

def valor_nba(v):
    """Minutos y aportación (Game Score) de un jugador."""
    minutos = int(v[0])
    if not minutos:
        raise ValueError
    n = lambda i: int(v[i])
    (canastas, tiros), (libres, intentos) = (map(int, v[i].split("-")) for i in (2, 4))
    return minutos, round(n(1) + .4 * canastas - .7 * tiros - .4 * (intentos - libres) + .7 * n(10) + .3 * n(11) + n(8)
                          + .7 * n(6) + .7 * n(9) - .4 * n(12) - n(7), 1)

def valor_qb(v):
    """Jugadas de pase y yardas ajustadas por anotaciones, intercepciones y capturas."""
    _, pases = map(int, v[0].split("/"))
    capturas, perdidas = map(int, v[5].split("-"))
    return pases + capturas, int(v[1]) + 20 * int(v[3]) - 45 * int(v[4]) - perdidas

def cajas(liga, ruta, juegos):
    """Cajas de todos los partidos terminados; solo descarga las que faltan."""
    meses = defaultdict(list)
    for j in juegos:
        if j["fin"]:
            meses[f"{j['fecha']:%Y%m}"].append(j)
    guardadas = {m: red.leer_json(CAJAS.format(liga.lower(), m), {"j": {}, "n": {}}) for m in meses}
    faltan = [(m, j) for m, lista in meses.items() for j in lista if j["id"] not in guardadas[m]["j"]]
    cambios, todas, nombres, fallos = set(), {}, {}, 0
    for (m, j), (d, error) in zip(faltan, red.en_paralelo(lambda x: leer_caja(liga, red.pedir(RESUMEN.format(ruta), {"event": x[1]["id"]})), faltan)):
        completa = d and sum(bool(v) for v in d[0].values()) == 2
        fallos += error is not None
        viejo = datetime.now(timezone.utc) - j["fecha"] > timedelta(days=3)
        if not error and (completa or viejo):   # si aún no está completa, se vuelve a pedir en la próxima hora
            guardadas[m]["j"][j["id"]] = d[0]
            guardadas[m]["n"].update(d[1])
            cambios.add(m)
    if fallos > 20:
        raise RuntimeError("faltan demasiados partidos")
    for m, g in guardadas.items():
        if m in cambios:
            red.guardar_json(CAJAS.format(liga.lower(), m), g)
        todas.update(g["j"])
        nombres.update(g["n"])
    return todas, nombres

def leer_bajas(d):
    """{equipo: {jugador: (probabilidad de no jugar, nombre, estado, fecha de regreso)}} de la lista de lesionados de ESPN."""
    salida = {}
    for t in (d or {}).get("injuries", []):
        for i in t.get("injuries", []):
            estado = i.get("status", "")
            ident = next((m.group(1) for l in i["athlete"].get("links", []) if (m := re.search(r"/id/(\d+)", l.get("href", "")))), None)
            if ident and estado.lower() in AUSENCIA:
                p = AUSENCIA[estado.lower()]
                if p == .5:
                    nota = (i.get("shortComment") or "").lower()
                    p = next((v for clave, v in COMENTARIO if clave in nota), p)
                salida.setdefault(t.get("displayName"), {}).setdefault(ident, (
                    p, i["athlete"].get("displayName", "?"), estado, (i.get("details") or {}).get("returnDate")))
    return salida

def falta_el_dia(baja, fecha):
    """Probabilidad de que no juegue ese día: si ESPN espera su regreso antes, queda en duda."""
    p, _, _, regreso = baja
    local = (fecha - timedelta(hours=5)).date().isoformat()
    return min(p, .5) if regreso and regreso <= local else p

def americana(x):
    x = float(str(x).replace("EVEN", "100"))
    return 100 / (x + 100) if x > 0 else -x / (100 - x)

def guardar_cuotas(clave, d):
    """Del resumen de ESPN: probabilidad del local según la casa de apuestas (sin su margen) y según ESPN."""
    for o in d.get("pickcenter") or []:
        try:
            a, b = (americana(o[k]["moneyLine"]) for k in ("homeTeamOdds", "awayTeamOdds"))
            CASAS[clave] = (a / (a + b), (o.get("provider") or {}).get("name", "casa"))
            break
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            continue
    for o in d.get("pickcenter") or []:   # margen del local y total de puntos que esperan las casas
        try:
            LINEAS[clave] = (-float(o["spread"]), float(o["overUnder"]))
            break
        except (KeyError, TypeError, ValueError):
            continue
    try:
        PRONOSTICO_ESPN[clave] = float(d["predictor"]["homeTeam"]["gameProjection"]) / 100
    except (KeyError, TypeError, ValueError):
        pass

# ---------- modelos ----------

def campana(liga, fecha):
    return fecha.year + (fecha.month >= 9) if liga == "NBA" else fecha.year - (fecha.month < 8)

def ids(j):
    return [str(j["equipos"][j[lado]][0]) for lado in ("local", "visita")]

def validos(juegos):   # fuera partidos de exhibición, con equipos que no son de la liga
    return [j for j in juegos if len(j.get("equipos", {})) == 2 and all(i.isdigit() and int(i) <= 34 for i in ids(j))]

class NBA:
    GRUPOS = {"Nivel reciente del equipo": ("nivel",), "Jugar en casa": ("casa",),
              "Jugadores disponibles": ("plantel", "faltan"), "Cansancio": ("seguidos", "cargados")}
    SUPLENTE = .28   # aportación por minuto de un suplente cualquiera

    def __init__(self):
        self.nivel, self.normal = defaultdict(float), defaultdict(float)
        self.jug, self.ultimo, self.fechas, self.temp = {}, {}, defaultdict(list), None

    def temporada(self, t):
        if t != self.temp:
            self.temp = t
            for e in self.nivel:
                self.nivel[e] *= .7
            self.normal.clear(); self.ultimo.clear(); self.fechas.clear()
            for p in self.jug.values():
                p[3] = 0

    def equipo(self, e, fecha, juega):
        """juega(jugador, partidos seguidos sin jugar) -> probabilidad de que juegue."""
        plantel, falta, ausentes = [], 0, []
        for i, (minutos, valor, eq, sin) in self.jug.items():
            if eq != e or sin >= 25:
                continue
            p = juega(i, sin)
            if p:
                plantel.append((minutos, valor, p))
            if minutos >= 12 and p < 1:
                pierde = (1 - p) * minutos * max(0, valor - self.SUPLENTE)
                falta += pierde
                ausentes.append((pierde, i, minutos, p))
        plantel.sort(reverse=True)
        cupo = suma = total = 0
        for minutos, valor, p in plantel:   # los 10 con más minutos
            p = min(p, 10 - cupo)
            cupo += p; suma += p * minutos * valor; total += p * minutos
        dias = min((fecha - self.ultimo[e]).total_seconds() / 86400, 5) if e in self.ultimo else 5
        return dict(plantel=48 * suma / total if total else 0, faltan=-falta, seguidos=float(dias < 1.6),
                    cargados=sum((fecha - x).total_seconds() < 4.6 * 86400 for x in self.fechas[e]),
                    nivel=self.nivel[e], ausentes=sorted(ausentes, reverse=True))

    def rasgos(self, a, b, neutral):
        x = {k: a[k] - b[k] for k in ("nivel", "plantel", "faltan", "seguidos", "cargados")}
        return dict(x, casa=0 if neutral else 1)

    def jugado(self, j, caja):
        """Aprende de un partido terminado. Devuelve sus rasgos, calculados antes de aprender."""
        self.temporada(campana("NBA", j["fecha"]))
        h, a = ids(j)
        minutos = {e: {i: (m, g) for i, m, g in caja.get(e, [])} for e in (h, a)}
        if not (minutos[h] and minutos[a]):
            return None
        ficha = {e: self.equipo(e, j["fecha"], lambda i, _, e=e: float(i in minutos[e])) for e in (h, a)}
        x = self.rasgos(ficha[h], ficha[a], j["neutral"])
        extra = (ficha[h]["faltan"] + self.normal[h]) - (ficha[a]["faltan"] + self.normal[a])
        esperado = x["nivel"] + (0 if j["neutral"] else 2.3) + .35 * extra
        cambio = .07 * (recorte(j["marc"]["home"][0] - j["marc"]["away"][0], 25) - recorte(esperado, 25))
        self.nivel[h] += cambio; self.nivel[a] -= cambio
        for e in (h, a):
            self.normal[e] += .12 * (-ficha[e]["faltan"] - self.normal[e])
            self.ultimo[e] = j["fecha"]
            self.fechas[e] = self.fechas[e][-5:] + [j["fecha"]]
            for i, p in self.jug.items():
                if p[2] == e and i not in minutos[e]:
                    p[3] += 1
            for i, (m, g) in minutos[e].items():
                p = self.jug.setdefault(i, [m * .6, .35, e, 0])
                p[0] += .15 * (m - p[0])
                p[1] += .06 * min(m, 36) / 24 * (g / m - p[1])
                p[2], p[3] = e, 0
        return x

    def programado(self, j):
        """Un partido aún sin terminar también cansa para los siguientes."""
        for e in ids(j):
            self.ultimo[e] = j["fecha"]
            self.fechas[e] = self.fechas[e][-5:] + [j["fecha"]]

    def proximo(self, j, bajas, nombres, en_plantilla):
        self.temporada(campana("NBA", j["fecha"]))
        fichas, notas = [], {}
        for eq, e in zip((j["local"], j["visita"]), ids(j)):
            lista = bajas.get(eq, {})
            def juega(i, sin):
                if i in lista:
                    return 1 - falta_el_dia(lista[i], j["fecha"])
                if sin <= 2:
                    return 1
                # lleva tiempo sin jugar y ya no está de baja: si sigue en la plantilla, puede volver; si no, se fue
                return .5 if sin <= 6 or en_plantilla(e, nombres.get(i)) else 0
            f = self.equipo(e, j["fecha"], juega)
            fichas.append(f)
            notas[eq] = [f"{nombres.get(i, '?')} ({minutos:.0f} min por partido{'' if p == 0 else ', probable' if p > .8 else ', en duda'})"
                         for pierde, i, minutos, p in f["ausentes"][:5] if pierde > .5]
            if f["seguidos"]:
                notas[eq].append("juega en días seguidos")
        return self.rasgos(*fichas, j["neutral"]), notas

class NFL:
    GRUPOS = {"Nivel reciente del equipo": ("nivel",), "Jugar en casa": ("casa",), "Mariscal de campo": ("qb_cambio", "qb")}
    MEDIA, FRENO = 4.6, 300   # yardas ajustadas por pase de un mariscal sin historial

    def __init__(self):
        self.nivel, self.qb, self.normal, self.temp, self.ultimo_qb = defaultdict(float), {}, {}, None, {}

    def temporada(self, t):
        if t != self.temp:
            self.temp = t
            for e in self.nivel:
                self.nivel[e] *= .6
            self.qb = {i: (n * .7, y * .7) for i, (n, y) in self.qb.items()}

    def valor(self, i):
        n, y = self.qb.get(i, (0, 0))
        return (y + self.FRENO * self.MEDIA) / (n + self.FRENO)

    def rasgos(self, h, a, vh, va, neutral):
        return dict(nivel=self.nivel[h] - self.nivel[a], casa=0 if neutral else 1, qb=vh - va,
                    qb_cambio=(vh - self.normal.get(h, vh)) - (va - self.normal.get(a, va)))

    def jugado(self, j, caja):
        self.temporada(campana("NFL", j["fecha"]))
        h, a = ids(j)
        if not (caja.get(h) and caja.get(a)):
            return None
        for e in (h, a):
            self.ultimo_qb[e] = max(caja[e], key=lambda x: x[1])[0]
        v = {e: self.valor(self.ultimo_qb[e]) for e in (h, a)}
        x = self.rasgos(h, a, v[h], v[a], j["neutral"])
        cambio = .06 * (recorte(j["marc"]["home"][0] - j["marc"]["away"][0], 24) - (x["nivel"] + 1.8 + 2.5 * x["qb_cambio"]))
        self.nivel[h] += cambio; self.nivel[a] -= cambio
        for e in (h, a):
            self.normal[e] = self.normal.get(e, v[e]) + .12 * (v[e] - self.normal.get(e, v[e]))
            for i, n, y in caja[e]:
                n0, y0 = self.qb.get(i, (0, 0))
                self.qb[i] = (n0 * .997 ** n + n, y0 * .997 ** n + y)
        return x

    def programado(self, j):
        pass

    def proximo(self, j, bajas, nombres, en_plantilla):
        self.temporada(campana("NFL", j["fecha"]))
        valores, notas = [], {}
        for eq, e in zip((j["local"], j["visita"]), ids(j)):
            lista = bajas.get(eq, {})
            orden = mariscales(e) or ([(self.ultimo_qb[e], nombres.get(self.ultimo_qb[e], "?"))] if e in self.ultimo_qb else [])
            libre, valor, notas[eq] = 1, 0, []
            for i, nombre in orden:   # cada suplente entra con la probabilidad de que falten los anteriores
                p = 1 - falta_el_dia(lista[i], j["fecha"]) if i in lista else 1
                valor += libre * p * self.valor(i)
                notas[eq].append(f"mariscal {nombre}" + (" (baja)" if p <= .1 else " (probable)" if .8 < p < 1 else " (en duda)" if p < 1 else ""))
                libre *= 1 - p
                if libre < .05:
                    break
            valores.append(valor + libre * self.valor(None))
        return self.rasgos(*ids(j), *valores, j["neutral"]), notas

CUADROS = {}

def mariscales(equipo):
    """Orden de mariscales en el cuadro de titulares de ESPN."""
    if equipo not in CUADROS:
        try:
            d = red.pedir(CUADRO.format("football/nfl", equipo))
            CUADROS[equipo] = next(([(str(a["id"]), a.get("displayName", "?")) for a in c["positions"]["qb"]["athletes"]]
                                    for c in d.get("depthchart", []) if "qb" in c.get("positions", {})), [])
        except Exception:
            CUADROS[equipo] = []
    return CUADROS[equipo]

COEF = {"NBA": (-.0772, dict(nivel=.10136, casa=.26056, plantel=.09501, seguidos=-.23077, cargados=-.03483, faltan=.0239)),
        "NFL": (.0873, dict(nivel=.11952, casa=.0613, qb_cambio=.15801, qb=.42715))}

def probabilidad(liga, x, sin=()):
    base, w = COEF[liga]
    base = base if x["casa"] else 0   # en campo neutral nadie tiene ventaja de partida
    return sigmoide(base + sum(w[k] * x[k] for k in w if k not in sin))

# ---------- lectura de noticias con IA ----------

def leer_ia(errores):
    """Análisis de la IA por partido. Si falta, está viejo o mal escrito, la app sigue con sus números."""
    try:
        datos = red.pedir(IA)["partidos"]
    except Exception as e:
        if getattr(getattr(e, "response", None), "status_code", None) != 404:
            errores.append(f"Noticias no disponibles ({type(e).__name__})")
        return {}
    salida, ahora = {}, datetime.now(timezone.utc)
    for clave, x in datos.items():
        try:
            visto, p = datetime.fromisoformat(x["visto"]), float(x["p_local"])
            if 0 < p < 1 and visto <= ahora < visto + timedelta(hours=IA_HORAS):
                salida[clave] = dict(p=p, datos=float(x["p_datos"]), visto=x["visto"], resumen=str(x.get("resumen", ""))[:900],
                                     razones=[str(r)[:300] for r in x.get("razones", [])[:6]],
                                     fuentes=[(str(f["titulo"])[:120], f["url"]) for f in x.get("fuentes", [])[:6]
                                              if str(f.get("url", "")).startswith("https://")])
        except (KeyError, TypeError, ValueError):
            continue
    return salida

clave_ia = lambda liga, j: f"{liga}|{j['fecha'].isoformat()}|{j['visita']} @ {j['local']}"

# ---------- conclusión ----------

def analizar(liga, ruta, juegos, bajas, ia, en_plantilla=lambda equipo, nombre: False):
    """{(liga, fecha, partido): probabilidad del local} y guarda en ANALISIS el porqué de cada una."""
    juegos = validos(juegos)
    datos, nombres = cajas(liga, ruta, juegos)
    m, ahora, probs = {"NBA": NBA, "NFL": NFL}[liga](), datetime.now(timezone.utc), {}
    for j in juegos:
        if j["fin"]:
            m.jugado(j, datos.get(j["id"], {}))
    for j in juegos:
        if j["fin"] or not ahora - timedelta(hours=8) < j["fecha"] < ahora + timedelta(days=3):
            continue
        if not j["pre"] or j["fecha"] <= ahora:   # en juego: solo cuenta para el cansancio de los siguientes
            m.programado(j)
            continue
        x, notas = m.proximo(j, bajas, nombres, en_plantilla)
        m.programado(j)
        p = probabilidad(liga, x)
        clave, lectura = (liga, j["fecha"], f"{j['visita']} @ {j['local']}"), ia.get(clave_ia(liga, j))
        if lectura and abs(p - lectura["datos"]) > IA_CAMBIO:
            lectura = None   # los datos cambiaron desde que la IA leyó las noticias: su número ya no vale
        final = p + recorte(lectura["p"] - p, IA_TOPE) if lectura else p
        probs[clave] = max(.02, min(.98, final))
        ANALISIS[clave] = dict(local=j["local"], visita=j["visita"], datos=p, p=probs[clave], notas=notas, ia=lectura,
                               casas=CASAS.get(clave), espn=PRONOSTICO_ESPN.get(clave),
                               factores={g: p - probabilidad(liga, x, ks) for g, ks in m.GRUPOS.items()})
    return probs

def solo_casas(liga, probs):
    """Ligas sin analista (MLB): el método anterior, ahora mezclado también con las casas."""
    for clave, p in probs.items():
        if clave in CASAS:
            visita, local = clave[2].split(" @ ")
            ANALISIS[clave] = dict(local=local, visita=visita, datos=p, p=p, notas={}, ia=None, casas=CASAS[clave], espn=PRONOSTICO_ESPN.get(clave), factores={})

# ---------- hándicap, totales, puntos por equipo, mitades y cuartos ----------

# Margen y total de cada tramo según los del partido entero: margen = a + b·margen, total = c + d·total.
TRAMOS = {"NBA": {"": (0, 1, 0, 1), "1Q": (-.017, .329, 5.569, .227), "2Q": (-.481, .271, 10.884, .202), "3Q": (.032, .28, 4.087, .236),
                  "4Q": (-.029, .17, 6.691, .211), "1H": (-.498, .599, 16.453, .429), "2H": (.015, .455, 9.674, .456)},
          "NFL": {"": (0, 1, 0, 1), "1Q": (.324, .25, -1.697, .237), "2Q": (.41, .392, 2.897, .246), "3Q": (-.545, .309, -1.535, .243),
                  "4Q": (-.016, .162, 2.199, .245), "1H": (.734, .642, 1.2, .483), "2H": (-.511, .481, 1.003, .488)}}
# empates de cada tramo (ahí pierden los dos lados), medidos en los mismos partidos
EMPATES = {"NBA": {"1Q": .049, "2Q": .046, "3Q": .05, "4Q": .051, "1H": .035, "2H": .033},
           "NFL": {"1Q": .223, "2Q": .126, "3Q": .196, "4Q": .162, "1H": .07, "2H": .087}}
DESVIO, SUAVE, PROPIO = {"NBA": 14.5, "NFL": 12.5}, {"NBA": 2, "NFL": 1}, .15   # peso propio en el centro del partido

def cruce(escalera):
    """Línea en la que el precio de Kalshi pasa por el 50%."""
    v = sorted(escalera)
    return next((x + (p - .5) / (p - q) * (y - x) for (x, p), (y, q) in zip(v, v[1:]) if p >= .5 > q), None)

def supera(linea, centro, errores, suave):
    """Probabilidad de pasar la línea con los errores reales del pasado, suavizados."""
    return sum(1 / (1 + math.exp(recorte(1.702 * (linea - centro - e) / suave, 50))) for e in errores) / len(errores)

def mercados(liga, juegos, filas, modelos):
    """Recalcula el porcentaje propio de los demás mercados: parte del margen y del total que esperan Kalshi, las casas y el analista."""
    grupos = defaultdict(list)
    for f in filas:
        if f["liga"] == liga and f.get("mide") and "→ SÍ:" in f["pick"]:
            grupos[(f["liga"], f["fecha"], f["partido"])].append(f)
    del_no = {f["ticker"]: f for f in filas if f["liga"] == liga and f.get("mide") and "→ NO:" in f["pick"]}
    errores = {}
    for tramo, m in modelos.items():
        if m:   # errores de margen y total, sin su sesgo
            errores[tramo] = [[e - sum(v) / len(v) for e in v] for v in m[1]]
    partidos = {(liga, j["fecha"], f"{j['visita']} @ {j['local']}"): j for j in juegos}
    for clave, lista in grupos.items():
        a, j = ANALISIS.get(clave), partidos.get(clave)
        if not a or not j or not modelos.get(""):
            continue
        enteros = [f for f in lista if f["mide"][0] == ""]
        margen_k = cruce([(f["mide"][3], f["mid"]) if f["mide"][2] else (-f["mide"][3], 1 - f["mid"]) for f in enteros if f["mide"][1] == "SPREAD"])
        total_k = cruce([(f["mide"][3], f["mid"]) for f in enteros if f["mide"][1] == "TOTAL"])
        margen_c, total_c = LINEAS.get(clave, (None, None))
        def centro(propio, *otros):
            otros = [x for x in otros if x is not None]
            return PROPIO * propio + (1 - PROPIO) * sum(otros) / len(otros) if otros else propio
        margen = centro(DESVIO[liga] * NormalDist().inv_cdf(a["p"]), margen_k, margen_c)
        total = centro(sum(modelos[""][0](j)), total_k, total_c)
        a["margen"], a["total"] = round(margen, 1), round(total, 1)
        for f in lista:
            tramo, tipo, local, linea = f["mide"]
            if tramo not in errores or (tramo, tipo) == ("", "GAME"):
                continue
            b = TRAMOS[liga][tramo]
            m, t, (em, et) = b[0] + b[1] * margen, b[2] + b[3] * total, errores[tramo]
            s, suave = 1 if local else -1, SUAVE[liga]
            if tipo == "TOTAL":
                p = supera(linea, t, et, suave)
            elif tipo == "TEAMTOTAL":
                p = supera(linea, (t + s * m) / 2, [(y + s * x) / 2 for x, y in zip(em, et)], suave / 2 + .5)
            elif tipo == "GAME":
                gana, pierde = (supera(.5, g * m, [g * x for x in em], suave) for g in (s, -s))
                p = gana / (gana + pierde) * (1 - EMPATES[liga][tramo])
            else:
                p = supera(linea, s * m, [s * x for x in em], suave)
            for g, q in ((f, p), (del_no.get(f["ticker"]), 1 - p)):
                if g:
                    g["p"], g["v"], g["lineas"] = q, q - g["precio"] - .07 * g["precio"] * (1 - g["precio"]), True

def mezclar(f):
    """Pone en la fila las cuotas de las casas y los pesos del analista experto, si el partido los tiene."""
    if f.get("lineas"):
        f.update(experto=True, datos=f["equipos"], casas=None, ia=None, pesos=PESOS_LINEAS[f["liga"]])
        return
    a = ANALISIS.get((f["liga"], f["fecha"], f["partido"]))
    if not a or f["tipo"] not in ("Partido · GAME", "GAME") or f.get("equipos") is None:
        return
    from predictor_deportivo import coincide
    lado = f["pick"].split("→ ")[-1]
    local, visita = (coincide(lado.split(": ", 1)[-1], a[k]) for k in ("local", "visita"))
    if local == visita:
        return
    gira = lambda p: None if p is None else p if local != lado.startswith("NO") else 1 - p
    f["experto"] = True
    f["datos"], f["ia"] = gira(a["datos"]), gira(a["ia"] and a["ia"]["p"])
    f["casas"] = gira(a["casas"] and a["casas"][0])
    f["pesos"] = PESOS if f["casas"] is not None else PESOS_SIN_CASAS

def final(f):
    k, c, e = f["pesos"]
    return k * f["mid"] + c * (f["casas"] or 0) + e * f["equipos"]

def publicar(filas):
    """docs/experto.json: lo que la IA necesita leer de cada partido próximo."""
    partidos = {}
    for f in filas:
        a = ANALISIS.get((f["liga"], f["fecha"], f["partido"]))
        if a and f.get("experto") and not f.get("lineas") and "→ SÍ:" in f["pick"]:
            x = partidos.setdefault(f"{f['liga']}|{f['fecha'].isoformat()}|{f['partido']}", dict(
                p_local_datos=round(a["datos"], 3), casas_local=a["casas"] and round(a["casas"][0], 3), espn_local=a["espn"],
                factores={k: round(v, 3) for k, v in a["factores"].items()}, notas=a["notas"]))
            x.setdefault("kalshi", {})[f["pick"].split("SÍ: ")[-1]] = round(f["mid"], 3)
    red.guardar_json("docs/experto.json", dict(actualizado=datetime.now(timezone.utc).isoformat(), partidos=partidos))
