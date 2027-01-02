"""Datos INVENTADOS para probar la app sin proveedor:  python -m publica.ejemplo <carpeta de salida>"""
import json, os, random, sys, tempfile
from datetime import datetime, timedelta, timezone
from unittest import mock
from publica import generar, proveedor

CIUDADES = ("Puerto Norte", "Valle Alto", "Costa Brava", "Río Claro", "Monte Real", "Bahía Azul", "Campo Verde", "Sierra Sur", "Lago Grande", "Villa Nueva")
APODOS = {"NFL": "Halcones", "NBA": "Cometas", "MLB": "Toros", "Fútbol": "FC"}
BASE = {"NFL": 23, "NBA": 112, "MLB": 5, "Fútbol": 1.5}

def inventar(liga, n=900):
    """Liga inventada en la que el primer equipo es el mejor y el último el peor. El último partido ya jugado queda en juego."""
    azar, ahora, eqs = random.Random(liga), datetime.now(timezone.utc), [f"{c} {APODOS[liga]}" for c in CIUDADES]
    salida = []
    for i in range(n + 10):
        h, a = azar.sample(range(10), 2)
        puntos = lambda yo, otro: max(0, round(azar.gauss(BASE[liga] * (1 + .03 * (otro - yo)), BASE[liga] ** .5)))
        x, y = puntos(h, a), puntos(a, h)
        pre, vivo = i >= n, i == n - 1 and liga in ("NBA", "Fútbol")
        if x == y and liga != "Fútbol":
            x += 1
        fecha = ahora - timedelta(hours=1) if vivo else ahora + timedelta(hours=7 * (i - n) + 2 if pre else 12 * (i - n) - 1)
        salida.append(dict(fecha=fecha.isoformat(), torneo=liga if liga != "Fútbol" else "Liga Ejemplo", local=eqs[h], visita=eqs[a],
                           neutral=False, fin=not pre and not vivo, pre=pre,
                           marc={"home": [0 if pre else x, [x] if vivo else []], "away": [0 if pre else y, [y] if vivo else []]}))
    return salida

def escribir(carpeta):
    """Crea index.html y datos.json con las cuatro ligas inventadas."""
    with tempfile.TemporaryDirectory() as d:
        for liga in proveedor.LIGAS:
            eqs = [f"{c} {APODOS[liga]}" for c in CIUDADES]
            with open(f"{d}/{liga.lower()}.json", "w", encoding="utf-8") as fh:
                json.dump(dict(partidos=inventar(liga), lesiones=None if liga == "Fútbol" else {eqs[1]: ["Jugador Ejemplo (Out)"]},
                               plantillas={eq: [f"Jugador {i} · {'ABC'[i % 3]}" for i in range(1, 12)] for eq in eqs}), fh)
        with mock.patch.dict(os.environ, PUBLICA_PROVEEDOR="archivo", PUBLICA_CARPETA=d), \
                mock.patch.object(generar, "SALIDA", os.path.join(carpeta, "index.html")):
            generar.main()

if __name__ == "__main__":
    escribir(sys.argv[1])
