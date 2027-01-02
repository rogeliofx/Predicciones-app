"""Probabilidades propias: solo resultados de partidos anteriores, sin mirar ningún mercado."""
import math
from collections import defaultdict
import aprende
import futbol

# k: cuánto cambia la fuerza tras cada partido; local: ventaja de jugar en casa (puntos Elo); a, casa: lo mismo en marcador
CFG = {"NFL": dict(k=20, local=48, a=.10, casa=2.0), "NBA": dict(k=15, local=70, a=.05, casa=2.5),
       "MLB": dict(k=4, local=24, a=.03, casa=.2)}
MINIMO = {"NFL": 200, "NBA": 250, "MLB": 250}   # partidos de los que aprender antes de dar un porcentaje
METODOS = (None, 2, 7)   # fuerza simple, fuerza corregida y completo (forma, temporada, duelos, descanso)

def _aplicar(w, x, p):
    return p if w is None else aprende.sigmoide(sum(a * b for a, b in zip(w, x)))

def _aprender(hist):
    """Elige el método con el tramo más reciente y lo vuelve a ajustar con todo lo conocido."""
    corte = int(len(hist) * .8)
    def error(n):
        w = None if n is None else aprende.ajustar([(x, y) for x, y, _ in hist[:corte]], n)
        return sum((_aplicar(w, x, p) - y) ** 2 for x, y, p in hist[corte:])
    n = min(METODOS, key=error)
    return None if n is None else aprende.ajustar([(x, y) for x, y, _ in hist], n)

def dos_resultados(liga, juegos):
    """NFL, NBA y MLB. Devuelve ({id(partido): probabilidad del local}, prueba).

    prueba: [(partido, probabilidades, resultado)] de partidos pasados. Cada mes se predice solo con lo anterior.
    """
    filas = aprende.rasgos(juegos, CFG[liga])
    calentar, hist, mes, w, probs, prueba = len(filas) // 8, [], None, None, {}, []
    for i, (j, x, real, p) in enumerate(filas):
        actual = (j["fecha"].year, j["fecha"].month)
        if len(hist) >= MINIMO[liga] and actual != mes:
            mes, w = actual, _aprender(hist)
        if mes:
            q = _aplicar(w, x, p)
            if not j["fin"]:
                probs[id(j)] = [q, 1 - q]
            elif real is not None:
                prueba.append((j, [q, 1 - q], 0 if real == 1 else 1))
        if real is not None and i >= calentar:
            hist.append((x, real, p))
    return probs, prueba

def tres_resultados(juegos):
    """Fútbol: local, empate o visitante en 90 minutos, también mes a mes."""
    goles, n, _, muestras = futbol.modelo(juegos)
    meses = defaultdict(list)
    for j, p in muestras:
        meses[(j["fecha"].year, j["fecha"].month)].append((j, p))
    vistas, prueba = [], []
    for mes in sorted(meses):
        if len(vistas) >= 500:
            q, _ = aprende.futbol(juegos, vistas, {id(j): p for j, p in meses[mes]})
            for j, _ in meses[mes]:
                a, b = j["marc"]["home"][0], j["marc"]["away"][0]
                prueba.append((j, q[id(j)], 0 if a > b else 1 if a == b else 2))
        vistas += meses[mes]
    proximos = {}
    for j in juegos:
        if not j["fin"] and min(n.get(j["local"], 0), n.get(j["visita"], 0)) >= 10:
            m = futbol.poisson(*goles(j))
            proximos[id(j)] = [futbol.prob(m, c) for c in (lambda i, k: i > k, lambda i, k: i == k, lambda i, k: i < k)]
    return aprende.futbol(juegos, vistas, proximos)[0], prueba

def tres_goles(juegos):
    """Fútbol: probabilidad de 3 goles o más, según los goles de los partidos recientes de los dos equipos y de su torneo.

    Devuelve ({id(partido): probabilidad}, prueba) como dos_resultados, también mes a mes.
    """
    totales, torneo = defaultdict(list), defaultdict(list)
    hist, mes, w, probs, prueba = [], None, None, {}, []
    for j in juegos:
        th, ta, tt = totales[j["local"]][-20:], totales[j["visita"]][-20:], torneo[j["torneo"]][-200:]
        x = None
        if min(len(th), len(ta)) >= 10 and len(tt) >= 50:
            x = [1.0, sum(th) / len(th) + sum(ta) / len(ta) - 5.4, sum(tt) / len(tt) - 2.7]
        total = j["marc"]["home"][0] + j["marc"]["away"][0]
        if x and len(hist) >= 500:
            if (j["fecha"].year, j["fecha"].month) != mes:
                mes, w = (j["fecha"].year, j["fecha"].month), aprende.ajustar(hist, 3)
            q = _aplicar(w, x, None)
            if j["pre"]:
                probs[id(j)] = q
            elif j["fin"]:
                prueba.append((j, [q, 1 - q], 0 if total > 2 else 1))
        if j["fin"]:
            if x:
                hist.append((x, int(total > 2)))
            for lista in (totales[j["local"]], totales[j["visita"]], torneo[j["torneo"]]):
                lista.append(total)
    return probs, prueba

def marcador(liga, juegos):
    """Marcador esperado de cada partido próximo de NFL, NBA y MLB."""
    cfg, atk, dfn, prom, previo, n, salida = CFG[liga], defaultdict(float), defaultdict(float), None, None, defaultdict(int), {}
    for j in juegos:
        h, a, v = j["local"], j["visita"], 0 if j["neutral"] else cfg["casa"] / 2
        if prom is not None:
            eh, ea = prom + atk[h] + dfn[a] + v, prom + atk[a] + dfn[h] - v
            if j["pre"] and min(n[h], n[a]) >= 10:
                salida[id(j)] = (eh, ea)
        if not j["fin"]:
            continue
        x, y = j["marc"]["home"][0], j["marc"]["away"][0]
        if previo and (j["fecha"] - previo).days > 60:   # nueva temporada
            for d in (atk, dfn):
                for e in d:
                    d[e] *= .7
        previo = j["fecha"]
        if prom is None:
            prom, eh, ea = (x + y) / 2, (x + y) / 2, (x + y) / 2
        prom += .01 * ((x + y) / 2 - prom)
        for eq, riv, real, esp in ((h, a, x, eh), (a, h, y, ea)):
            atk[eq] += cfg["a"] * (real - esp)
            dfn[riv] += cfg["a"] * (real - esp)
            n[eq] += 1
    return salida

def medir(prueba):
    """Aciertos y error de las predicciones pasadas, y qué pasó cuando dijo cada porcentaje."""
    if not prueba:
        return None
    franjas = defaultdict(list)
    aciertos = error = 0
    for _, p, real in prueba:
        favorito = max(range(len(p)), key=p.__getitem__)
        aciertos += favorito == real
        error += sum((q - (i == real)) ** 2 for i, q in enumerate(p))
        franjas[min(int(p[favorito] * 10), 9)].append((p[favorito], favorito == real))
    n = len(prueba)
    return dict(n=n, acierto=aciertos / n, error=error / n, desde=prueba[0][0]["fecha"],
                franjas=[(f, len(v), sum(p for p, _ in v) / len(v), sum(ok for _, ok in v) / len(v))
                         for f, v in sorted(franjas.items())])
