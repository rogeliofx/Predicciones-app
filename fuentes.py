"""Fuentes sin clave: MLB Stats API (abridores) y Open-Meteo (clima)."""
import html
from datetime import date, datetime, timedelta, timezone
import red

def pedir(url, **params):
    return red.pedir(url, params, timeout=20)

def abridores():
    d = pedir("https://statsapi.mlb.com/api/v1/schedule", sportId=1, hydrate="probablePitcher",
              startDate=str(date.today()), endDate=str(date.today() + timedelta(days=3)))
    salida = {}
    for dia in d.get("dates", []):
        for g in dia.get("games", []):
            for lado in g["teams"].values():
                p = lado.get("probablePitcher", {}).get("fullName")
                if p:
                    salida[(g["gameDate"][:13], lado["team"]["name"])] = p
    return salida

RUTA_LUGARES = "docs/cache/lugares.json"   # coordenadas de cada ciudad: se buscan una sola vez

def lugar(ciudad):
    r = pedir("https://geocoding-api.open-meteo.com/v1/search", name=ciudad, count=1).get("results")
    return [r[0]["latitude"], r[0]["longitude"]] if r else None

def pronosticos(ciudades):
    """{ciudad: pronóstico por hora}, pidiendo hasta 40 ciudades por petición. Devuelve también si algo falló."""
    guardados = red.leer_json(RUTA_LUGARES, {})
    faltan, salida, fallo = [c for c in ciudades if c not in guardados], {}, False
    for c, (donde, error) in zip(faltan, red.en_paralelo(lugar, faltan)):
        fallo |= error is not None
        if donde:
            guardados[c] = donde
    if any(c in guardados for c in faltan):
        red.guardar_json(RUTA_LUGARES, guardados)
    conocidas = [c for c in ciudades if c in guardados]
    def pedir_grupo(grupo):
        d = pedir("https://api.open-meteo.com/v1/forecast", latitude=",".join(str(guardados[c][0]) for c in grupo),
                  longitude=",".join(str(guardados[c][1]) for c in grupo), forecast_days=5,
                  hourly="temperature_2m,precipitation_probability,wind_speed_10m",
                  temperature_unit="fahrenheit", wind_speed_unit="mph", timezone="UTC")
        return dict(zip(grupo, [x["hourly"] for x in (d if isinstance(d, list) else [d])], strict=True))
    for datos, error in red.en_paralelo(pedir_grupo, [conocidas[i:i + 40] for i in range(0, len(conocidas), 40)]):
        fallo |= error is not None
        salida.update(datos or {})
    return salida, fallo

def clima(h, ciudad, fecha):
    hora = fecha.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:00")
    if hora not in h["time"]:
        return None
    i = h["time"].index(hora)
    return (f"{h['temperature_2m'][i]:.0f}°F · lluvia {h['precipitation_probability'][i]}% · "
            f"viento {h['wind_speed_10m'][i]:.0f} mph (en {ciudad})")

def agregar(grupos, INFO, errores):
    """Añade clima y abridores a la ficha de cada partido próximo. No cambia las probabilidades."""
    ahora, fallos, lanzadores = datetime.now(timezone.utc), set(), {}
    try:
        lanzadores = abridores()
    except Exception:
        fallos.add("MLB Stats API")
    proximos = [(liga, j) for liga, juegos in grupos.items() for j in juegos
                if j["pre"] and ahora < j["fecha"] < ahora + timedelta(days=3)]
    al_aire = lambda liga, j: liga in ("NFL", "MLB", "Fútbol") and j.get("ciudad") and not j.get("cubierto")
    tiempo, fallo = pronosticos(list(dict.fromkeys(j["ciudad"] for liga, j in proximos if al_aire(liga, j))))
    if fallo:
        fallos.add("Open-Meteo")
    for liga, j in proximos:
        texto = ""
        if al_aire(liga, j) and j["ciudad"] in tiempo:
            try:
                c = clima(tiempo[j["ciudad"]], j["ciudad"], j["fecha"])
                texto += f"<p><strong>Clima (Open-Meteo)</strong><br>{html.escape(c)}</p>" if c else ""
            except Exception:
                fallos.add("Open-Meteo")
        if liga == "MLB":
            hora = j["fecha"].astimezone(timezone.utc).strftime("%Y-%m-%dT%H")
            for eq in (j["visita"], j["local"]):
                p = lanzadores.get((hora, eq))
                texto += f"<p>Abridor probable de {html.escape(eq)}: {html.escape(p)}</p>" if p else ""
        clave = (liga, j["fecha"], f"{j['visita']} @ {j['local']}")
        if texto:
            INFO[clave] = INFO.get(clave, "") + texto
    if fallos:
        errores.append("Sin respuesta de: " + ", ".join(sorted(fallos)))
