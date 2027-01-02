"""De dónde salen los datos deportivos de la versión pública.

Para cambiar de proveedor basta con escribir otra clase con estos tres métodos y apuntarla en PROVEEDORES:

  ligas    (opcional) deportes que cubre; si falta, todos los de LIGAS

  partidos(liga) -> lista de diccionarios ordenada por fecha, cada uno con
      fecha    datetime con zona horaria
      local, visita   nombre de cada equipo (siempre escrito igual)
      torneo   nombre de la competición
      fin      True si terminó;  pre   True si no ha empezado
      neutral  True si nadie juega en casa
      marc     {"home": (puntos, [por período]), "away": (puntos, [por período])}
               en fútbol, goles de los 90 minutos
               los que están en juego llevan fin y pre en False y el marcador del momento
  lesiones(liga) -> {equipo: ["Jugador (estado)", ...]}, o None si el proveedor no las tiene
  plantillas(liga, equipos) -> {equipo: ["Jugador · posición", ...]}; {} si no las tiene

El resto del código no sabe qué proveedor se usa. Aquí no se lee ningún precio, cuota ni mercado.
"""
import json, os, time
from datetime import date, datetime, timedelta, timezone
import requests
import red

LIGAS = ("NFL", "NBA", "MLB", "Fútbol")
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache")

class Espn:
    """Solo para pruebas privadas. Antes de publicar hace falta un proveedor con permiso de uso comercial."""
    publicable = False
    URL = "https://site.api.espn.com/apis/site/v2/sports/{}/{}"
    RUTAS = {"NFL": {"football/nfl": "NFL"}, "NBA": {"basketball/nba": "NBA"}, "MLB": {"baseball/mlb": "MLB"},
             "Fútbol": {"soccer/eng.1": "Premier League", "soccer/esp.1": "LaLiga", "soccer/ita.1": "Serie A",
                        "soccer/ger.1": "Bundesliga", "soccer/fra.1": "Ligue 1", "soccer/ned.1": "Eredivisie",
                        "soccer/por.1": "Liga Portugal", "soccer/uefa.champions": "Champions League",
                        "soccer/uefa.europa": "Europa League", "soccer/uefa.europa.conf": "Conference League"}}

    def _mes(self, ruta, torneo, mes):
        salida = {}
        for ev in red.pedir(self.URL.format(ruta, "scoreboard"), {"dates": mes, "limit": 500}).get("events", []):
            if ev.get("season", {}).get("type") == 1 and not ruta.startswith("soccer"):   # pretemporada
                continue
            c = ev["competitions"][0]
            lados = {x["homeAway"]: x for x in c["competitors"]}
            if set(lados) != {"home", "away"}:
                continue
            def marcador(x):
                por = [q.get("value", 0) for q in x.get("linescores") or []]
                total = int(x.get("score") or 0)
                if ruta.startswith("soccer") and len(por) > 2:   # prórroga: cuentan los 90 minutos
                    total = int(sum(por[:2]))
                return total, por
            estado = c["status"]["type"]
            salida[ev["id"]] = dict(
                fecha=ev["date"].replace("Z", "+00:00"), torneo=torneo,
                local=lados["home"]["team"]["displayName"], visita=lados["away"]["team"]["displayName"],
                marc={k: marcador(x) for k, x in lados.items()}, neutral=c.get("neutralSite", False),
                fin=estado.get("completed", False), pre=estado.get("state") == "pre")
        return salida

    def partidos(self, liga):
        archivo = os.path.join(CACHE, f"espn_{liga.lower()}.json")
        guardado = red.leer_json(archivo, {})
        meses, d, hoy = [], (date.today() - timedelta(days=750)).replace(day=1), date.today()
        while d <= hoy + timedelta(days=4):
            meses.append(f"{d:%Y%m}")
            d = (d + timedelta(days=32)).replace(day=1)
        todos = [(ruta, torneo, mes) for ruta, torneo in self.RUTAS[liga].items() for mes in meses]
        faltan = [x for x in todos if f"{x[0]}:{x[2]}" not in guardado]
        datos = {f"{r}:{m}": guardado.get(f"{r}:{m}") for r, _, m in todos}
        for (ruta, _, mes), (nuevos, error) in zip(faltan, red.en_paralelo(lambda x: self._mes(*x), faltan)):
            if error:
                raise error
            datos[f"{ruta}:{mes}"] = nuevos
        limite = f"{hoy - timedelta(days=40):%Y%m}"   # los meses cerrados ya no cambian
        red.guardar_json(archivo, {k: v for k, v in datos.items() if k.split(":")[1] < limite})
        juegos = {k: j for mes in datos.values() for k, j in mes.items()}
        return ordenar(juegos.values())

    def lesiones(self, liga):
        if liga == "Fútbol":
            return None
        d = red.pedir(self.URL.format(next(iter(self.RUTAS[liga])), "injuries"))
        return {t.get("displayName"): [f"{i['athlete']['displayName']} ({i.get('status', '?')})"
                                       for i in t.get("injuries", [])] for t in d.get("injuries", [])}

    def plantillas(self, liga, equipos):
        archivo = os.path.join(CACHE, f"espn_plantillas_{liga.lower()}_{date.today()}.json")
        guardado = red.leer_json(archivo, {})
        ids = {}
        if set(equipos) - set(guardado):
            for ruta in self.RUTAS[liga]:
                d = red.pedir(self.URL.format(ruta, "teams"), {"limit": 1000})
                for t in d["sports"][0]["leagues"][0].get("teams", []):
                    ids.setdefault(t["team"]["displayName"], (ruta, t["team"]["id"]))
        def una(eq):
            atletas = []
            for a in red.pedir(self.URL.format(ids[eq][0], f"teams/{ids[eq][1]}/roster")).get("athletes", []):
                atletas += a.get("items", [a])   # NFL y MLB agrupan por posición
            return [f"{a.get('displayName', '?')} · {a.get('position', {}).get('abbreviation', '')}" for a in atletas]
        faltan = [eq for eq in equipos if eq not in guardado and eq in ids]
        for eq, (lista, error) in zip(faltan, red.en_paralelo(una, faltan)):
            if not error:
                guardado[eq] = lista
        red.guardar_json(archivo, guardado)
        return guardado

class Balldontlie:
    """Proveedor con permiso de uso comercial. De momento solo la NBA, que entra en su plan gratis.

    La clave va en la variable BALLDONTLIE_API_KEY (un secreto de GitHub), nunca en el código ni en la app.
    Hecho con su documentación (https://docs.balldontlie.io/); falta probarlo con una clave real.
    """
    publicable = True
    ligas = ("NBA",)
    URL = "https://api.balldontlie.io/v1/"
    POR_MINUTO = int(os.environ.get("BALLDONTLIE_POR_MINUTO", 5))   # plan gratis: 5; de pago: 60

    def __init__(self):
        self.clave, self.ultima = os.environ["BALLDONTLIE_API_KEY"], 0.0

    def _pedir(self, camino, params):
        for intento in range(4):
            time.sleep(max(0, self.ultima + 60 / self.POR_MINUTO - time.monotonic()))
            self.ultima = time.monotonic()
            r = requests.get(self.URL + camino, params=params, headers={"Authorization": self.clave}, timeout=30)
            if r.status_code != 429 and r.status_code < 500:
                break
            time.sleep(15 * (intento + 1))
        r.raise_for_status()
        return r.json()

    def _juegos(self, **params):
        """Todas las páginas de una consulta, ya con la forma que usa el modelo."""
        salida, cursor = {}, None
        while True:
            d = self._pedir("games", dict(params, per_page=100, **({"cursor": cursor} if cursor else {})))
            for g in d["data"]:
                estado = g.get("status_state")
                if estado in ("postponed", "canceled", "abandoned", "suspended", "unknown") or g.get("postponed"):
                    continue
                def periodos(lado):
                    return [g[k] for k in [f"{lado}_{x}" for x in ("q1", "q2", "q3", "q4", "ot1", "ot2", "ot3")] if g.get(k) is not None]
                salida[str(g["id"])] = dict(
                    fecha=(g.get("datetime") or g["date"] + "T23:00:00Z").replace("Z", "+00:00"), torneo="NBA",
                    local=g["home_team"]["full_name"], visita=g["visitor_team"]["full_name"], neutral=False,
                    marc={"home": [g.get("home_team_score") or 0, periodos("home")], "away": [g.get("visitor_team_score") or 0, periodos("visitor")]},
                    fin=estado == "final", pre=estado in ("scheduled", "delayed"))
            cursor = d.get("meta", {}).get("next_cursor")
            if not cursor:
                return salida

    def partidos(self, liga):
        archivo, hoy = os.path.join(CACHE, "balldontlie_nba.json"), date.today()
        guardado = red.leer_json(archivo, {})
        actual = hoy.year if hoy.month >= 9 else hoy.year - 1
        for t in (actual - 2, actual - 1):   # las temporadas cerradas se piden una sola vez
            if str(t) not in guardado:
                guardado[str(t)] = self._juegos(**{"seasons[]": t})
                red.guardar_json(archivo, guardado)
        # de la actual, solo lo nuevo; los últimos días se repiten por si cambió algo
        clave, vistos = f"{actual}", guardado.get(f"{actual}", {})
        desde = guardado.get("hasta", f"{actual}-09-01") if vistos else f"{actual}-09-01"
        nuevos = self._juegos(start_date=desde, end_date=str(hoy + timedelta(days=4)))
        viejos = {k: j for k, j in vistos.items() if j["fecha"][:10] < desde}
        todos = {**viejos, **nuevos}
        corte = str(hoy - timedelta(days=5))
        guardado[clave] = {k: j for k, j in todos.items() if j["fin"]}
        guardado["hasta"] = corte
        red.guardar_json(archivo, {k: v for k, v in guardado.items() if k == "hasta" or int(k) >= actual - 2})
        return ordenar([j for t in (actual - 2, actual - 1) for j in guardado[str(t)].values()] + list(todos.values()))

    def lesiones(self, liga):
        return None   # no entran en el plan gratis

    def plantillas(self, liga, equipos):
        return {}

class Archivo:
    """Lee los partidos ya preparados de una carpeta: <carpeta>/<liga>.json = {"partidos": [...], "lesiones": {...}}."""
    publicable = False

    def __init__(self, carpeta=None):
        self.carpeta = carpeta or os.environ["PUBLICA_CARPETA"]

    def _leer(self, liga):
        with open(os.path.join(self.carpeta, f"{liga.lower()}.json"), encoding="utf-8") as fh:
            return json.load(fh)

    def partidos(self, liga):
        return ordenar(self._leer(liga)["partidos"])

    def lesiones(self, liga):
        return self._leer(liga).get("lesiones")

    def plantillas(self, liga, equipos):
        return self._leer(liga).get("plantillas", {})

def ordenar(juegos):
    return sorted((dict(j, fecha=datetime.fromisoformat(j["fecha"]).astimezone(timezone.utc)) for j in juegos),
                  key=lambda j: j["fecha"])

PROVEEDORES = {"espn": Espn, "archivo": Archivo, "balldontlie": Balldontlie}

def elegido():
    return PROVEEDORES[os.environ.get("PUBLICA_PROVEEDOR", "espn")]()
