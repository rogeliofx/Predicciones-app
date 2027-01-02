"""Pruebas rápidas y sin internet de los cálculos que más daño hacen si fallan. Ejecutar: python -m unittest discover pruebas"""
import glob, json, math, os, py_compile, sys, tempfile, unittest
from datetime import datetime, timedelta, timezone

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(RAIZ)
sys.path.insert(0, RAIZ)
import analista, app, combos_dia, control, experto, futbol, poly, simulador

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

    def test_polymarket_no_invierte_equipo_ni_linea(self):
        def mercado(tipo, bid, ask, lados, linea=None, pregunta=""):
            return dict(sportsMarketType=tipo, active=True, closed=False, line=linea, question=pregunta, feeCoefficient=.11, comboEnabled=True,
                        bestBidQuote={"value": str(bid)}, bestAskQuote={"value": str(ask)},
                        marketSides=[dict(description=d, long=i == 0, team={"name": e} if e else None) for i, (d, e) in enumerate(lados)])
        A, B = "Cleveland Cavaliers", "Charlotte Hornets"
        m = poly.leer_mercados(dict(markets=[
            mercado("basketball_team_full_game_winner", .57, .58, [("Cavaliers", A), ("Hornets", B)]),
            mercado("basketball_team_full_game_spread", .30, .32, [("-7.50", A), ("+7.50", B)], -7.5),
            mercado("basketball_team_full_game_spread", .90, .92, [("+9.50", A), ("-9.50", B)], 9.5),
            mercado("basketball_team_full_game_total", .50, .52, [("Over", None), ("Under", None)], 217.5)]), "NBA", B, A)   # visita A en casa de B
        self.assertEqual(m["GAME", "V", 0, True]["precio"], .58)
        self.assertEqual(m["GAME", "L", 0, True]["precio"], .43)
        self.assertEqual(m["SPREAD", "V", 7.5, True]["precio"], .32)
        self.assertEqual(m["SPREAD", "V", 7.5, False]["precio"], .70)
        self.assertEqual(m["SPREAD", "L", 9.5, True]["precio"], .10)   # B gana por más de 9.5
        self.assertEqual(m["TOTAL", None, 217.5, True]["precio"], .52)

    def test_polymarket_empareja_solo_el_partido_correcto(self):
        fecha = datetime(2027, 1, 2, 13, tzinfo=timezone.utc)
        ev = lambda slug, *n: dict(slug=slug, startTime="2027-01-02T13:00:00Z", teams=[dict(name=x) for x in n])
        lista = [ev("a", "Rayo Vallecano de Madrid", "Club Atletico de Madrid"), ev("b", "Real Madrid CF", "Getafe CF")]
        self.assertEqual(poly.emparejar(lista, "Atlético Madrid @ Rayo Vallecano", fecha, "Fútbol"), "a")
        self.assertEqual(poly.emparejar(lista, "Getafe @ Real Madrid", fecha, "Fútbol"), "b")
        self.assertIsNone(poly.emparejar(lista, "Sevilla @ Real Sociedad", fecha, "Fútbol"))

    def test_mejor_cuota_cuenta_la_comision(self):
        f = dict(precio=.50, poly=dict(precio=.495, tasa=.11))   # más barato a la vista, más caro con comisión
        self.assertEqual(poly.cobros(f)[0][0], "Kalshi")
        self.assertAlmostEqual(poly.combo_poly(.5), .5 + .5 * (.055 + .06 * .0625) + .6 * .5 ** 10)

    def test_simulacion_respeta_el_limite_y_cuadra(self):
        ahora = datetime(2027, 1, 2, 12, tzinfo=timezone.utc)
        juego = datetime(2027, 1, 2, 20, tzinfo=timezone.utc)
        def fila(i, lado, mid, propia):
            return dict(liga="NBA", tipo=f"Tipo {i % 40}", pick=f"x → {lado}: y", precio=round(mid + .01, 2), mid=mid, equipos=.5,
                        ticker=f"T{i}-{i}", fecha=juego, partido=f"Partido {i // 3}", final=propia)
        filas = [fila(i, "SÍ" if i % 2 else "NO", .6, .7 if i % 5 == 0 else .6) for i in range(120)]
        c = dict(libre=300.0, abiertas=[], cerradas=[], curva=[])
        simulador.comprar(c, filas, lambda f: f["final"], ahora)
        self.assertLessEqual(simulador.en_juego(c), 150)
        self.assertGreater(simulador.en_juego(c), 140)
        self.assertAlmostEqual(simulador.valor(c), 300)
        self.assertEqual(len({x["ticker"] for x in c["abiertas"]}), len(c["abiertas"]))
        self.assertEqual({x["motivo"] for x in c["abiertas"] if x["p"] > .65}, {"ventaja"})
        pocas = dict(libre=300.0, abiertas=[], cerradas=[], curva=[])
        simulador.comprar(pocas, filas[1:3], lambda f: f["final"], ahora)   # se acaban los mercados antes que el dinero
        self.assertEqual(len(pocas["abiertas"]), 2)
        abiertas = [dict(x) for x in c["abiertas"]]
        gana_si = {"markets": [dict(ticker=x["ticker"], result="yes") for x in abiertas]}
        simulador.cerrar(c, datetime(2027, 1, 3, 12, tzinfo=timezone.utc), lambda *a: gana_si)
        self.assertEqual(c["abiertas"], [])
        esperado = 300 + sum((x["n"] if x["si"] else 0) - x["pagado"] for x in abiertas)   # el lado NO pierde si sale SÍ
        self.assertAlmostEqual(c["libre"], esperado, places=2)
        self.assertEqual({x["pago"] for x in c["cerradas"] if not x["si"]}, {0})

    def test_cuenta_principal_compra_del_20_al_50(self):
        ahora, juego = datetime(2027, 1, 2, 12, tzinfo=timezone.utc), datetime(2027, 1, 2, 20, tzinfo=timezone.utc)
        filas = [dict(liga="NBA", tipo=f"Tipo {i % 4}", pick="x → NO: y" if i % 2 else "x → SÍ: y", precio=.7, mid=.69, equipos=.5, ticker=f"T{i}",
                      fecha=juego, partido=f"Partido {i // 2}", final=(.72, .85, .95)[i % 3]) for i in range(40)]
        kalshi = lambda cuantos: lambda u, q: {"markets": [dict(ticker=q["tickers"], yes_ask_dollars="0.7", no_ask_dollars="0.7", yes_ask_size_fp=str(cuantos), yes_bid_size_fp=str(cuantos))]}
        nueva = lambda: dict(libre=300.0, abiertas=[], cerradas=[], curva=[])
        c = nueva()
        simulador.comprar_fuerte(c, filas, lambda f: f["final"], ahora, kalshi(5000))
        self.assertTrue(c["abiertas"])
        for x in c["abiertas"]:
            self.assertTrue(300 * .2 - 2 <= x["pagado"] <= 300 * .5, x["pagado"])
        self.assertAlmostEqual(simulador.valor(c), 300)
        self.assertGreaterEqual(c["libre"], 0)
        self.assertEqual(len({x["g"] for x in c["abiertas"]}), len(c["abiertas"]))   # una por partido
        vacio = nueva()
        simulador.comprar_fuerte(vacio, filas, lambda f: f["final"], ahora, kalshi(3))   # casi nada a la venta
        self.assertEqual(vacio["abiertas"], [])
        self.assertAlmostEqual(simulador.parte_fuerte(.5), .2)
        self.assertAlmostEqual(simulador.parte_fuerte(.95), .5)

    def test_combos_simulados_buscan_el_doble(self):
        ahora = datetime(2027, 1, 2, 12, tzinfo=timezone.utc)
        filas = [dict(liga="NBA", tipo="Partido · GAME", pick="Gana → SÍ: y", precio=pr, mid=pr - .01, equipos=pr, modelo=True, ticker=f"E{i}-{pr}", final=pr,
                      fecha=datetime(2027, 1, 2, 18 + i % 4, tzinfo=timezone.utc), partido=f"A{i} @ B{i}") for i in range(12) for pr in (.58, .72, .8)]
        c = dict(libre=1000.0, abiertas=[], cerradas=[], curva=[])
        simulador.comprar_combos(c, filas, lambda f: f["final"], ahora)
        self.assertTrue(c["abiertas"])
        for x in c["abiertas"]:
            self.assertIn(len(x["piernas"]), (2, 3))
            self.assertTrue(1.88 <= x["n"] / x["pagado"] <= 2.3)   # cobra cerca del doble
            self.assertTrue(all(p["app"] >= .7 for p in x["piernas"]))
            self.assertTrue(190 <= x["pagado"] <= 200)
        partidos = [p["g"] for x in c["abiertas"] for p in x["piernas"]]
        self.assertEqual(len(partidos), len(set(partidos)))
        pierde = c["abiertas"][0]["piernas"][0]["t"]   # el primero falla en un partido; los demás aciertan todo
        antes, libre = [dict(x) for x in c["abiertas"]], c["libre"]
        simulador.cerrar(c, datetime(2027, 1, 3, 12, tzinfo=timezone.utc), lambda u, q: {"markets": [dict(ticker=t, result="no" if t == pierde else "yes") for t in q["tickers"].split(",")]})
        self.assertEqual(c["abiertas"], [])
        self.assertAlmostEqual(c["libre"], libre + sum(x["n"] for x in antes[1:]), places=2)

    def test_ideas_una_compra_por_partido_y_regla(self):
        ahora = datetime(2027, 1, 2, 12, tzinfo=timezone.utc)
        def fila(liga, clase, resto, precio, si=True, minutos=60):
            return dict(liga=liga, tipo="Partido · " + clase, pick="x → " + ("SÍ: y" if si else "NO: y"), precio=precio, mid=precio, ticker=f"KX{liga}{clase}-{resto}",
                        fecha=ahora + timedelta(minutes=minutos), partido=resto.split("-")[0])
        filas = [fila("NBA", "GAME", "AB-A", .8), fila("NBA", "SPREAD", "AB-A11", .5), fila("NBA", "SPREAD", "AB-A11", .52, False), fila("NBA", "SPREAD", "AB-A21", .2),
                 fila("NBA", "SPREAD", "AB-A21", .82, False), fila("NBA", "GAME", "CD-C", .6), fila("NBA", "SPREAD", "CD-C11", .3),   # C no es favorito claro
                 fila("NFL", "GAME", "EF-E", .75), fila("NFL", "SPREAD", "EF-E8", .55), fila("NFL", "GAME", "GH-G", .75, True, 600), fila("NFL", "SPREAD", "GH-G8", .55, True, 600)]
        c = dict(capital=1000.0, libre=1000.0, abiertas=[], cerradas=[], curva=[])
        for _ in range(2):   # la segunda pasada no repite compras
            simulador.comprar_ideas(c, filas, lambda f: f["mid"], ahora)
        self.assertEqual(sorted((x["ticker"], x["si"]) for x in c["abiertas"]), [("KXNBASPREAD-AB-A11", True), ("KXNBASPREAD-AB-A21", False), ("KXNFLSPREAD-EF-E8", True)])
        self.assertTrue(all(18 < x["pagado"] <= 20 for x in c["abiertas"]))
        futbol_ = [fila("EPL", "GAME", "ARSIPS-ARS", .8), fila("EPL", "SPREAD", "ARSIPS-ARS2", .55), fila("EPL", "SPREAD", "ARSIPS-ARS3", .3)]
        for f in futbol_:
            f.update(liga="Fútbol", mid=f["precio"] - .01, tipo="Partido · GAME" if "GAME" in f["ticker"] else "Margen")
        c = dict(capital=1000.0, libre=1000.0, abiertas=[], cerradas=[], curva=[])
        simulador.comprar_ideas(c, futbol_, lambda f: f["mid"], ahora)
        self.assertEqual([(x["ticker"], x["si"], x["precio"], x["p"]) for x in c["abiertas"]], [("KXEPLSPREAD-ARSIPS-ARS2", True, .55, .54), ("KXEPLSPREAD-ARSIPS-ARS2", False, .47, .46)])

    def test_orden_limite_solo_cuenta_si_se_llena(self):
        ahora = datetime(2027, 1, 2, 12, tzinfo=timezone.utc)
        f = dict(liga="NBA", tipo="Partido · TOTAL", pick="x → SÍ: y", precio=.52, mid=.50, equipos=.52, ticker="A", fecha=ahora + timedelta(hours=5), partido="P")
        def kalshi(vendidos):
            return lambda u, q: {"trades": [dict(count_fp=str(vendidos), taker_side="no", yes_price_dollars="0.48", no_price_dollars="0.52"),
                                            dict(count_fp="999", taker_side="yes", yes_price_dollars="0.52", no_price_dollars="0.48")]} if u.endswith("trades") else \
                                {"markets": [dict(ticker="A", yes_bid_dollars="0.4800", yes_ask_dollars="0.5200", yes_bid_size_fp="100", yes_ask_size_fp="50")]}
        for vendidos, compras in ((120, 0), (150, 1)):   # delante hay 100 contratos y la orden es de 41
            c = dict(libre=1000.0, abiertas=[], cerradas=[], curva=[])
            simulador.comprar_limite(c, [f], lambda f: .51, ahora, kalshi(0))
            self.assertEqual((c["libre"], c["abiertas"], c["ordenes"][0]["precio"], c["ordenes"][0]["n"]), (1000, [], .48, 41))
            simulador.comprar_limite(c, [f], lambda f: .51, ahora + timedelta(hours=1), kalshi(vendidos))
            self.assertEqual((len(c["abiertas"]), len(c["ordenes"])), (compras, 1 - compras))
            self.assertAlmostEqual(c["libre"], 1000 - sum(x["pagado"] for x in c["abiertas"]))

    def test_escaleras(self):
        nueva = lambda: dict(capital=0.0, libre=0.0, abiertas=[], cerradas=[], curva=[])
        def termina(c, e, pagado, cobrado):
            c["libre"] = round(c["libre"] - pagado + cobrado, 2)
            c["cerradas"].append(dict(esc=e["id"], paso=e["paso"], pagado=pagado, cobrado=cobrado))
        for retira, dinero, guardado in ((0, 400, 0), (.5, 200, 200)):
            c = nueva()
            simulador.avanzar(c, retira)
            self.assertEqual((c["capital"], c["libre"], len(c["escaleras"])), (1000, 1000, 5))
            a, b = c["escaleras"][:2]
            termina(c, a, 199, 399); termina(c, b, 200, 0)
            simulador.avanzar(c, retira); simulador.avanzar(c, retira)   # repetir la pasada no cambia nada
            self.assertEqual((a["paso"], a["dinero"], a["guardado"], b["estado"]), (2, dinero, guardado, "fallida"))
            self.assertEqual((c["capital"], len(c["escaleras"])), (1200, 6))
            for _ in range(3):
                termina(c, a, a["dinero"], 2 * a["dinero"]); simulador.avanzar(c, retira)
            self.assertEqual((a["estado"], a["aciertos"], a["dinero"]), ("completa", 4, 0))
            self.assertAlmostEqual(simulador.valor(c), sum(e["dinero"] + e["guardado"] for e in c["escaleras"]))

    def test_escaleras_compran_lo_acordado(self):
        ahora = datetime(2027, 1, 2, 12, tzinfo=timezone.utc)
        base = lambda i, precio, mid: dict(liga="NBA", tipo="Partido · GAME", pick="Gana → SÍ: y", precio=precio, mid=mid, equipos=mid, modelo=True, ticker=f"E{i}-{precio}",
                                           fecha=ahora + timedelta(hours=6), partido=f"A{i} @ B{i}")
        c = dict(capital=0.0, libre=0.0, abiertas=[], cerradas=[], curva=[])
        simulador.comprar_escalera_a(c, [base(i, .77, .76) for i in range(6)], lambda f: f["mid"], ahora)
        self.assertEqual(len(c["abiertas"]), 2)   # seis partidos dan para dos combos de tres
        self.assertTrue(all(len(x["piernas"]) == 3 and 2 <= x["n"] / x["pagado"] <= 2.3 and 198 < x["pagado"] <= 200 for x in c["abiertas"]))
        c = dict(capital=0.0, libre=0.0, abiertas=[], cerradas=[], curva=[])
        vivo = lambda u, q: {"trades": []} if u.endswith("trades") else {"markets": [dict(ticker=t, yes_bid_dollars="0.4600", yes_ask_dollars="0.4800", yes_bid_size_fp="10") for t in q["tickers"].split(",")]}
        simulador.comprar_escalera_b(c, [base(i, .48, .47) for i in range(3)] + [base(9, .60, .59)], lambda f: f["mid"], ahora, vivo)
        self.assertEqual([(o["esc"], o["paso"], o["precio"]) for o in c["ordenes"]], [(1, 1, .46), (2, 1, .46), (3, 1, .46)])
        self.assertTrue(all(2.1 < o["n"] / o["pagado"] < 2.2 and o["pagado"] <= 200 for o in c["ordenes"]))
        self.assertEqual(c["abiertas"], [])   # sin ventas a ese precio no hay apuesta

    def test_combo_espera_a_todos_los_partidos(self):
        x = dict(ticker="A+B", si=True, n=10, pagado=3.3, f="2027-01-03T01:00:00+00:00", piernas=[dict(t="A", f="2027-01-02T01:00:00+00:00"), dict(t="B", f="2027-01-03T01:00:00+00:00")])
        c = dict(libre=0.0, abiertas=[x], cerradas=[])
        simulador.cerrar(c, datetime(2027, 1, 2, 12, tzinfo=timezone.utc), lambda *a: {"markets": [dict(ticker="A", result="yes")]})
        self.assertEqual(len(c["abiertas"]), 1)

    def test_simulacion_empate_paga_la_mitad(self):
        x = dict(ticker="A", si=False, n=10, pagado=5.2, f="2027-01-02T01:00:00+00:00")
        c = dict(libre=100.0, abiertas=[x], cerradas=[])
        simulador.cerrar(c, datetime(2027, 1, 2, 12, tzinfo=timezone.utc), lambda *a: {"markets": [dict(ticker="A", result="scalar", settlement_value_dollars="0.5000")]})
        self.assertEqual((c["libre"], x["resultado"]), (105, -.2))

    def test_valor_usa_la_misma_regla_que_conclusion(self):
        f = lambda quien, estudio, precio, final=.55, **mas: dict(tipo="GAME", pick=f"Ganador → SÍ: {quien}", partido="Visita @ Casa", liga="NBA", equipos=estudio,
                                                       precio=precio, mid=precio - .01, comb=final, fecha=datetime(2027, 1, 3, tzinfo=timezone.utc), **mas)
        filas = [f("Casa", .60, .50), f("Casa", .60, .50, .51), f("Visita", .42, .41), f("Casa", .80, .50), f("Casa", .60, .50, estado="no pasa"), f("Casa", None, .50)]
        ops = app.oportunidades(filas)
        self.assertEqual([(o["equipo"], o["ia"]) for o in ops], [("Casa", .55)])
        self.assertEqual(ops[0]["decision"], analista.veredicto(filas[0])[0])

    def test_empate_de_futbol_pierde_y_el_de_nfl_paga_la_mitad(self):
        fecha = datetime(2027, 1, 2, tzinfo=timezone.utc)
        juego = lambda visita, goles, **mas: dict(local="Casa", visita=visita, fecha=fecha, fin=True, marc={"home": (goles, []), "away": (goles, [])}, **mas)
        op = lambda visita: dict(equipo="Casa", costo=.4, ia=.5, partido=f"{visita} @ Casa", fecha=fecha)
        with tempfile.TemporaryDirectory() as d:
            ruta = os.path.join(d, "papel.json")
            app.papel([op("A"), op("B"), op("C")], [], [juego("A", 1, futbol=True), juego("B", 0, futbol=True), juego("C", 13)], ruta)
            with open(ruta, encoding="utf-8") as fh:
                g = [x["ganancia"] for x in json.load(fh).values()]
        self.assertEqual(g[:2], [-100, -100])
        self.assertAlmostEqual(g[2], 25)

if __name__ == "__main__":
    unittest.main()
