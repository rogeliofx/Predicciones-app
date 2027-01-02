"""Pruebas rápidas y sin internet de los cálculos que más daño hacen si fallan. Ejecutar: python -m unittest discover pruebas"""
import glob, json, math, os, py_compile, sys, unittest
from datetime import datetime, timezone

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(RAIZ)
sys.path.insert(0, RAIZ)
import app, combos_dia, control, experto, futbol

class Calculos(unittest.TestCase):
    def test_todo_el_codigo_compila(self):
        for ruta in glob.glob("*.py"):
            py_compile.compile(ruta, doraise=True)

    def test_corners_n_o_mas_incluye_n(self):   # el error de enero de 2027: «9 o más» se calculaba como «10 o más»
        exacto = lambda n: math.exp(-9.5) * 9.5 ** n / math.factorial(n)
        self.assertAlmostEqual(futbol.prob_corners(9.5, 9, "greater_or_equal") - futbol.prob_corners(9.5, 9, "greater"), exacto(9))
        self.assertAlmostEqual(futbol.prob_corners(9.5, 8.5, "greater"), futbol.prob_corners(9.5, 9, "greater_or_equal"))

    def test_corners_sin_dato_no_cuentan(self):
        juego = lambda c: dict(fin=True, local="A", visita="B", corners=c)
        buenos = [juego((6, 4))] * 10
        self.assertEqual(futbol.esquinas(buenos, "A", "B"), 10)
        self.assertEqual(futbol.esquinas(buenos + [juego((0, 0))] * 8, "A", "B"), 10)

    def test_resultados_de_futbol_suman_uno(self):
        m = futbol.poisson(1.6, 1.1)
        self.assertAlmostEqual(sum(futbol.prob(m, c) for c in (lambda i, k: i > k, lambda i, k: i == k, lambda i, k: i < k)), 1)

    def test_segunda_mitad_incluye_prorroga_y_cuarto_no(self):
        j = dict(marc={"home": (115, [25, 25, 25, 25, 15])})
        self.assertEqual(app.puntos(j, "home", (2, 4)), 65)
        self.assertEqual(app.puntos(j, "home", (3, 4)), 25)
        self.assertEqual(app.puntos(j, "home", None), 115)

    def test_local_visita_y_linea_no_se_invierten(self):
        j, nombres = dict(local="L", visita="V"), {"L": "Locales", "V": "Visitantes"}
        modelos = {"": (lambda _: (110, 100), ([-12, -6, 0, 6, 12] * 20, [-15, 0, 15] * 30))}
        p = lambda sufijo, sub, linea=None: app.estimar(sufijo, {"yes_sub_title": sub, "floor_strike": linea}, j, nombres, modelos)[0]
        self.assertGreater(p("GAME", "Locales"), .5)
        self.assertAlmostEqual(p("GAME", "Locales") + p("GAME", "Visitantes"), 1, places=1)
        self.assertGreater(p("SPREAD", "Locales wins by over 3.5", 3.5), p("SPREAD", "Locales wins by over 9.5", 9.5))
        self.assertGreater(p("TOTAL", "Over 200.5", 200.5), p("TOTAL", "Over 220.5", 220.5))
        self.assertGreater(p("TEAMTOTAL", "Locales over 104.5", 104.5), p("TEAMTOTAL", "Visitantes over 104.5", 104.5))

    def test_pesos_suman_uno_y_final_queda_entre_sus_datos(self):
        for pesos in (experto.PESOS, experto.PESOS_SIN_CASAS, *experto.PESOS_LINEAS.values()):
            self.assertAlmostEqual(sum(pesos), 1)
        f = dict(mid=.60, casas=.64, equipos=.50, pesos=experto.PESOS, experto=True)
        self.assertTrue(.50 <= app.final(f) <= .64)
        self.assertEqual(app.final(dict(mid=.42, equipos=None)), .42)   # sin análisis propio, solo Kalshi

    def test_lado_no_es_el_complemento_del_si(self):
        clave = ("NBA", "hoy", "Visita Uno @ Local Dos")
        experto.ANALISIS[clave] = dict(local="Local Dos", visita="Visita Uno", datos=.7, ia=None, casas=(.66, "casa"))
        try:
            def fila(lado, mid, propio):
                f = dict(liga="NBA", fecha="hoy", partido=clave[2], tipo="Partido · GAME", pick=f"Gana → {lado}: Local Dos", mid=mid, equipos=propio)
                experto.mezclar(f)
                self.assertAlmostEqual(f["casas"], .66 if lado == "SÍ" else .34)   # el local es el favorito
                return experto.final(f)
            self.assertAlmostEqual(fila("SÍ", .6, .7) + fila("NO", .4, .3), 1)
        finally:
            del experto.ANALISIS[clave]

    def test_cuotas_americanas(self):
        self.assertAlmostEqual(experto.americana(-150), .6)
        self.assertAlmostEqual(experto.americana("+150"), .4)
        self.assertAlmostEqual(experto.americana("EVEN"), .5)

    def test_regreso_de_un_lesionado(self):
        dia = datetime(2027, 1, 3, 0, 30, tzinfo=timezone.utc)   # 2 de enero por la tarde en EE. UU.
        self.assertEqual(experto.falta_el_dia((1, "x", "Out", "2027-01-10"), dia), 1)
        self.assertEqual(experto.falta_el_dia((1, "x", "Out", "2027-01-02"), dia), .5)

    def test_comision_y_su_inversa(self):
        for precio in (.05, .5, .92):
            self.assertAlmostEqual(app.precio_de(precio + .07 * precio * (1 - precio)), precio)
        self.assertLess(app.pago(.9), 100 * (1 - .9) / .9)   # la comisión siempre baja la ganancia

    def test_un_combo_justo_pierde_por_la_comision(self):
        m = combos_dia.medir([dict(app=.8, kalshi=.8, precio=.8)] * 3)
        self.assertAlmostEqual(m["app"], .512)
        self.assertLess(m["media"], 0)
        self.assertEqual(combos_dia.decision([], m)[0], "NO COMPENSA")

    def test_registros_erroneos_no_cuentan(self):
        self.assertTrue(control.apartado("KXEPLTCORNERS-X-1", {"l": "Fútbol"}))
        self.assertFalse(control.apartado("KXEPL1HTOTAL-X-1", {"l": "Fútbol", "p": .5}))

    def test_pronosticos_guardados_en_rango(self):
        with open("docs/control.json", encoding="utf-8") as fh:
            h = json.load(fh)
        malos = [t for t, x in h.items() if any(x.get(k) is not None and not 0 <= x[k] <= 1 for k in ("m", "e", "p", "d", "c", "i"))]
        self.assertEqual(malos, [])

if __name__ == "__main__":
    unittest.main()
