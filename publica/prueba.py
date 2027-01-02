"""Pruebas de la versión pública, sin red:  python -m unittest publica.prueba"""
import json, os, tempfile, unittest
from datetime import date, timedelta
from unittest import mock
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

    def test_balldontlie(self):
        """Todas las ligas: lee las páginas y no repite lo guardado (respuestas imitadas según su documentación)."""
        hoy = date.today()
        def juego(liga, n, dia, estado, x=3, y=1):
            g = dict(id=n, date=f"{dia}T23:00:00.000Z", status_state=estado)
            if liga in ("NBA", "NFL"):
                k = "home" if liga == "NBA" else "home_team"
                return dict(g, home_team_score=x, visitor_team_score=y, home_team={"full_name": "A"}, visitor_team={"full_name": "B"}, **{k + "_q1": x})
            if liga == "MLB":
                return dict(g, home_team={"display_name": "A"}, away_team={"display_name": "B"}, season_type="regular",
                            home_team_data={"runs": x, "inning_scores": [x]}, away_team_data={"runs": y, "inning_scores": [y]})
            return dict(g, home_team_id=1, away_team_id=2, home_score=x + 1, away_score=y, first_half_home_score=x, second_half_home_score=0,
                        first_half_away_score=y, second_half_away_score=0)
        for liga, (deporte, _, _, parametro, _) in proveedor.Balldontlie.RUTAS.items():
            pedidos = []
            def imitar(camino, params):
                if camino.endswith("/teams"):
                    return dict(data=[dict(id=1, name="A"), dict(id=2, name="B")])
                pedidos.append(params)
                t = params.get(parametro)
                if t and t < (hoy.year if hoy.month >= proveedor.Balldontlie.RUTAS[liga][4] else hoy.year - 1):
                    n = t * 10 + bool(params.get("cursor"))
                    return dict(data=[juego(liga, n, date(t, 10, 1), "final")], meta={} if params.get("cursor") else {"next_cursor": 5})
                return dict(data=[juego(liga, 1, hoy - timedelta(days=1), "final"), juego(liga, 2, hoy + timedelta(days=1), "scheduled", 0, 0),
                                  juego(liga, 3, hoy, "postponed"), juego(liga, 4, hoy, "in_progress"),
                                  juego(liga, 5, hoy + timedelta(days=30), "scheduled")], meta={})
            with self.subTest(liga), tempfile.TemporaryDirectory() as d, mock.patch.object(proveedor, "CACHE", d), \
                    mock.patch.dict(os.environ, BALLDONTLIE_API_KEY="x", BALLDONTLIE_LIGAS=liga):
                fuente = proveedor.Balldontlie()
                self.assertEqual(fuente.ligas, (deporte,))
                fuente._pedir = imitar
                primera = fuente.partidos(deporte)
                antes = len(pedidos)
                self.assertEqual(primera, fuente.partidos(deporte))
                self.assertEqual(len(pedidos), antes + 1)
                self.assertIn("dates[]", pedidos[-1])
                self.assertEqual([(j["fin"], j["pre"]) for j in primera[-3:]], [(True, False), (False, False), (False, True)])
                self.assertEqual((primera[0]["local"], primera[0]["visita"]), ("A", "B"))
                self.assertEqual((primera[0]["marc"]["home"][0], primera[0]["marc"]["away"][0]), (3, 1))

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
