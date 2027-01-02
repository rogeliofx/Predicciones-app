"""Pruebas de la versión pública, sin red:  python -m unittest publica.prueba"""
import json, os, tempfile, unittest
from publica import ejemplo, generar, modelo, proveedor
from publica.ejemplo import inventar

class Publica(unittest.TestCase):
    def test_pagina_con_otro_proveedor(self):
        """La página sale entera con un proveedor distinto, sin dinero y con porcentajes que suman 100%."""
        with tempfile.TemporaryDirectory() as d:
            ejemplo.escribir(d)
            salida = f"{d}/index.html"
            with open(f"{d}/datos.json", encoding="utf-8") as fh:
                datos = json.load(fh)
            with open(salida, encoding="utf-8") as fh:
                texto = fh.read()
        self.assertGreaterEqual(texto.count('class="partido"'), 20)
        for pestana in ("conclusion", "vivo", "nfl", "nba", "mlb", "futbol", "top", "valor", "ganancia", "combos", "equipos", "aciertos", "calidad"):
            self.assertIn(f'<section id="{pestana}"', texto)
        self.assertNotRegex(texto.replace("http-equiv", ""), r"https?://")   # no pide nada a otros sitios
        self.assertEqual(len(datos["partidos"]), texto.count('class="partido"') - 12)   # 12 salen también en "Más probables"
        self.assertEqual(len(datos["vivos"]), 2)
        equipos = {x["nombre"] for x in datos["equipos"]}
        for x in datos["partidos"]:
            self.assertTrue({x["local"], x["visita"]} <= equipos)
            self.assertAlmostEqual(sum(r["probabilidad"] for r in x["resultados"]), 1, places=3)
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
        for nombre in ("generar.py", "datos.py", "ganancia.py", "modelo.py", "pestanas.py", "proveedor.py"):
            with open(os.path.join(carpeta, nombre), encoding="utf-8") as fh:
                codigo = fh.read()
            self.assertNotRegex(codigo, r"import (app|poly|control|estudio|combos\w*|vivo|predictor_deportivo)\b|docs/\w+\.json", nombre)

if __name__ == "__main__":
    unittest.main()
