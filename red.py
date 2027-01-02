"""Red compartida: descargas en paralelo, con reintentos y un límite de peticiones por sitio."""
import json, os, random, threading, time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse
import requests

# sitio: (peticiones simultáneas, segundos mínimos entre una y otra)
LIMITES = {"site.api.espn.com": (8, .03), "api.elections.kalshi.com": (3, .05)}
NORMAL = (4, .05)
ESPERA_MAXIMA = 90   # segundos que se insiste con un sitio que pide ir más despacio
FALLOS_MAXIMOS = 4   # fallos seguidos tras los que se deja de insistir con un sitio

class Sitio:
    def __init__(self, nombre):
        simultaneas, self.pausa = LIMITES.get(nombre, NORMAL)
        self.turnos, self.candado = threading.Semaphore(simultaneas), threading.Lock()
        self.libre, self.fallos, self.minima = 0.0, 0, self.pausa

    def esperar(self):
        with self.candado:
            turno = max(time.monotonic(), self.libre)
            self.libre = turno + self.pausa
        time.sleep(max(0, turno - time.monotonic()))

    def frenar(self, segundos):   # el sitio pidió ir más despacio: frena a todos los hilos
        with self.candado:
            self.libre = max(self.libre, time.monotonic() + segundos)

    def leer_cupo(self, h):
        """Kalshi dice en cada respuesta cuánto cupo queda: cerca del límite, va justo al ritmo al que se repone."""
        try:
            costo, queda, tope, lleno = (float(h["x-ratelimit-" + k]) for k in ("cost", "remaining", "limit", "reset"))
            ritmo = (tope - queda) / lleno   # cupo que se repone por segundo
            self.pausa = self.minima if queda >= 3 * costo else costo / ritmo
            return max(0, costo - queda) / ritmo + .05
        except (KeyError, ValueError, ZeroDivisionError):
            return None

SITIOS, CANDADO = {}, threading.Lock()
SESION = requests.Session()
SESION.mount("https://", requests.adapters.HTTPAdapter(pool_maxsize=32))

def pedir(url, params=None, timeout=30):
    """GET que devuelve el JSON. Si el sitio falla, reintenta una vez; si pide ir más despacio, espera e insiste."""
    nombre = urlparse(url).netloc
    with CANDADO:
        sitio = SITIOS.setdefault(nombre, Sitio(nombre))
    with sitio.turnos:
        limite, frenos, fallo = time.monotonic() + ESPERA_MAXIMA, 0, False
        while True:
            if sitio.fallos >= FALLOS_MAXIMOS:
                raise requests.ConnectionError(f"{nombre} no responde")
            sitio.esperar()
            try:
                r = SESION.get(url, params=params, timeout=(10, timeout))
            except (requests.ConnectionError, requests.Timeout):
                sitio.fallos += 1
                if fallo:
                    raise
                fallo = True
                continue
            cupo = sitio.leer_cupo(r.headers)
            if r.status_code == 429 and time.monotonic() < limite and (cupo or frenos < 4):
                espera = r.headers.get("Retry-After", "")
                # espera variable: el cupo es por dirección IP y puede haber otros programas gastándolo
                sitio.frenar(min(int(espera), 30) if espera.isdigit() else
                             cupo * random.uniform(.6, 1.6) if cupo else 2 ** frenos)
                frenos += 1
                continue
            if r.status_code >= 500 and not fallo:
                fallo = True
                sitio.frenar(1)
                continue
            sitio.fallos = sitio.fallos + 1 if r.status_code == 429 or r.status_code >= 500 else 0
            r.raise_for_status()
            return r.json()

def en_paralelo(funcion, lista, hilos=16):
    """Aplica la función a cada elemento. Devuelve, en el mismo orden, (resultado, error)."""
    def probar(x):
        try:
            return funcion(x), None
        except Exception as e:
            return None, e
    lista = list(lista)
    if not lista:
        return []
    with ThreadPoolExecutor(min(hilos, len(lista))) as grupo:
        return list(grupo.map(probar, lista))

def leer_json(ruta, vacio):
    try:
        with open(ruta, encoding="utf-8") as fh:
            return json.load(fh)
    except (FileNotFoundError, ValueError):
        return vacio

def guardar_json(ruta, datos):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    with open(ruta, "w", encoding="utf-8") as fh:
        json.dump(datos, fh, ensure_ascii=False, separators=(",", ":"))
