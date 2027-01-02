"""Pruebas de la versión pública, sin red:  python -m unittest publica.prueba"""
import json, os, random, re, tempfile, unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
from publica import generar, modelo, proveedor

def inventar(liga, n=900):
    """Liga inventada en la que el equipo 0 es el mejor y el último el peor."""
    azar, ahora, eqs = random.Random(1), datetime.now(timezone.utc), [f"Equipo {c}" for c in "ABCDEFGHIJ"]
    base = {"NFL": 23, "NBA": 112, "MLB": 5, "Fútbol": 1.5}[liga]
    salida = []
    for i in range(n + 10):
        h, a = azar.sample(range(10), 2)
        puntos = lambda yo, otro: max(0, round(azar.gauss(base * (1 + .05 * (otro - yo)), base ** .5)))
        x, y = puntos(h, a), puntos(a, h)
        pre = i >= n
        if x == y and liga != "Fútbol":
            x += 1
        salida.append(dict(fecha=(ahora + timedelta(hours=12 * (i - n) + 1)).isoformat(), torneo=liga, local=eqs[h], visita=eqs[a],
                           neutral=False, fin=not pre, pre=pre, marc={"home": [0 if pre else x, []], "away": [0 if pre else y, []]}))
    return salida

class Publica(unittest.TestCase):
    def test_pagina_con_otro_proveedor(self):
        """La página sale entera con un proveedor distinto, sin dinero y con porcentajes que suman 100%."""
        with tempfile.TemporaryDirectory() as d:
            for liga in proveedor.LIGAS:
                with open(f"{d}/{liga.lower()}.json", "w", encoding="utf-8") as fh:
                    json.dump({"partidos": inventar(liga), "lesiones": {}}, fh)
            salida = f"{d}/index.html"
            with mock.patch.dict(os.environ, PUBLICA_PROVEEDOR="archivo", PUBLICA_CARPETA=d), mock.patch.object(generar, "SALIDA", salida):
                generar.main()
            with open(salida, encoding="utf-8") as fh:
                texto = fh.read()
        self.assertGreaterEqual(texto.count('class="partido"'), 20)
        for pestana in ("conclusion", "vivo", "nfl", "nba", "mlb", "futbol", "top", "combos", "equipos", "aciertos", "calidad"):
            self.assertIn(f'<section id="{pestana}"', texto)
        self.assertNotRegex(texto.replace("http-equiv", ""), r"https?://")   # no pide nada a otros sitios
        for liga in proveedor.LIGAS:
            js = proveedor.ordenar(inventar(liga))
            probs = (modelo.tres_resultados(js) if liga == "Fútbol" else modelo.dos_resultados(liga, js))[0]
            self.assertTrue(probs)
            for p in probs.values():
                self.assertAlmostEqual(sum(p), 1)

    def test_no_mira_el_futuro(self):
        """Cambiar los últimos resultados no cambia las predicciones de los partidos anteriores."""
        js = inventar("NBA")
        antes = modelo.dos_resultados("NBA", proveedor.ordenar(js))[1]
        for j in js[700:900]:
            j["marc"] = {"home": j["marc"]["away"], "away": j["marc"]["home"]}
        despues = modelo.dos_resultados("NBA", proveedor.ordenar(js))[1]
        n = len(antes) - 200
        self.assertGreater(n, 100)
        self.assertEqual([p for _, p, _ in antes[:n]], [p for _, p, _ in despues[:n]])

    def test_bloquea_dinero(self):
        for malo in ("Precio 54", "en Kalshi", "ganas $20", "54¢", "operaciones", "<img alt='polymarket'>"):
            with self.assertRaises(ValueError, msg=malo):
                generar.revisar(f"<p>{malo}</p>")
        generar.revisar("<p>Gana Boston 70%</p><script>`${x}`</script>")

    def test_codigo_sin_mercados(self):
        """El código público no usa los módulos ni los archivos que llevan precios."""
        carpeta = os.path.dirname(os.path.abspath(generar.__file__))
        for nombre in ("generar.py", "modelo.py", "pestanas.py", "proveedor.py"):
            with open(os.path.join(carpeta, nombre), encoding="utf-8") as fh:
                codigo = fh.read()
            self.assertNotRegex(codigo, r"import (app|poly|control|estudio|combos\w*|vivo|predictor_deportivo)\b|docs/\w+\.json", nombre)

if __name__ == "__main__":
    unittest.main()
