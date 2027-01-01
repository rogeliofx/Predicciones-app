"""Fuentes sin clave: MLB Stats API (abridores) y Open-Meteo (clima)."""
import html
from datetime import date, datetime, timedelta, timezone
import requests

def pedir(url, **params):
    r = requests.get(url, params=params, timeout=20)
    r.raise_for_status()
    return r.json()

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

LUGARES, PRONOSTICOS = {}, {}

def clima(ciudad, fecha):
    if ciudad not in LUGARES:
        r = pedir("https://geocoding-api.open-meteo.com/v1/search", name=ciudad, count=1).get("results")
        LUGARES[ciudad] = (r[0]["latitude"], r[0]["longitude"]) if r else None
    if not LUGARES[ciudad]:
        return None
    if ciudad not in PRONOSTICOS:
        lat, lon = LUGARES[ciudad]
        PRONOSTICOS[ciudad] = pedir("https://api.open-meteo.com/v1/forecast", latitude=lat, longitude=lon, forecast_days=5,
                                    hourly="temperature_2m,precipitation_probability,wind_speed_10m",
                                    temperature_unit="fahrenheit", wind_speed_unit="mph", timezone="UTC")["hourly"]
    h = PRONOSTICOS[ciudad]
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
    for liga, juegos in grupos.items():
        for j in juegos:
            if not (j["pre"] and ahora < j["fecha"] < ahora + timedelta(days=3)):
                continue
            texto = ""
            if liga in ("NFL", "MLB", "Fútbol") and j.get("ciudad") and not j.get("cubierto"):
                try:
                    c = clima(j["ciudad"], j["fecha"])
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
