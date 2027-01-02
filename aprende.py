"""Aprende de partidos pasados cuánto pesan temporada, forma, duelos directos y descanso."""
import math
from datetime import datetime, timedelta, timezone
import numpy as np

def rasgos(juegos, cfg):
    """Para cada partido, datos conocidos ANTES de jugarse."""
    elo, ultimo, temporada, duelos, filas = {}, {}, {}, {}, []
    margenes, tipico, vistos = {}, 0.0, 0
    encogido = {}
    media = lambda v: (sum(v) + 1) / (len(v) + 2)
    for j in juegos:
        h, a = j["local"], j["visita"]
        for e in (h, a):
            if e in ultimo and (j["fecha"] - ultimo[e]).days > 60 and encogido.get(e) != ultimo[e]:   # nueva temporada
                encogido[e] = ultimo[e]
                temporada[e] = []
                elo[e] = 1500 + (elo.get(e, 1500) - 1500) * .7
        ventaja = 0 if j.get("neutral") else cfg["local"]
        dif = elo.get(h, 1500) + ventaja - elo.get(a, 1500)
        p = 1 / (1 + 10 ** (-dif / 400))
        th, ta = temporada.get(h, []), temporada.get(a, [])
        d = duelos.get(frozenset((h, a)), [])[-8:]
        gano_h = sum(1 if g == h else .5 if g is None else 0 for g in d)
        descanso = lambda e: min((j["fecha"] - ultimo[e]).days, 10) if e in ultimo else 5
        x = [1.0, math.log(p / (1 - p)),
             media(th) - media(ta),
             media(th[-10:]) - media(ta[-10:]),
             (gano_h - len(d) / 2) / (len(d) + 4),
             max(-3, min(3, descanso(h) - descanso(a))) / 3,
             0.0]
        fh, fa = margenes.get(h, [])[-20:], margenes.get(a, [])[-20:]
        if fh and fa and tipico:   # fuerza: margen medio reciente
            x[6] = max(-2, min(2, (sum(fh) / len(fh) - sum(fa) / len(fa)) / tipico))
        pl, pv = j["marc"]["home"][0], j["marc"]["away"][0]
        real = None
        if j["fin"] and (pl != pv or cfg.get("empates")):
            real = .5 if pl == pv else int(pl > pv)
        filas.append((j, x, real, p))
        if real is not None:
            cambio = cfg["k"] * math.log((abs(pl - pv) or 1) + 1) * (real - p)
            elo[h], elo[a] = elo.get(h, 1500) + cambio, elo.get(a, 1500) - cambio
            temporada.setdefault(h, []).append(real)
            temporada.setdefault(a, []).append(1 - real)
            duelos.setdefault(frozenset((h, a)), []).append(None if real == .5 else h if real else a)
            ultimo[h] = ultimo[a] = j["fecha"]
            margenes.setdefault(h, []).append(pl - pv)
            margenes.setdefault(a, []).append(pv - pl)
            vistos += 1
            tipico += (abs(pl - pv) - tipico) / vistos
    return filas

def sigmoide(z):
    return 1 / (1 + math.exp(-max(-30, min(30, z))))

def ajustar(datos, n):
    """Regresión logística con freno para no sobreajustar; usa solo los primeros n rasgos."""
    w = [0.0] * n
    if n > 1:
        w[1] = 1.0
    w = np.array(w)
    X, y = np.array([x[:n] for x, _ in datos], float), np.array([y for _, y in datos], float)
    freno = np.array([0.0 if i < 2 else 5.0 for i in range(n)])
    for _ in range(300):
        error = 1 / (1 + np.exp(-np.clip(X @ w, -30, 30))) - y
        w -= 1.5 * (X.T @ error + freno * w) / len(datos)
    return w.tolist()

def entrenar(liga, juegos, cfg):
    filas = rasgos(juegos, cfg)
    hist = [(x, y, p) for _, x, y, p in filas if y is not None]
    hist = hist[len(hist) // 5:]   # el inicio solo calienta el Elo
    if len(hist) < 250:
        return {}, f"<p>{liga}: pocos partidos para aprender pesos.</p>"
    a, b = int(len(hist) * .6), int(len(hist) * .8)
    brier = lambda datos, f: sum((f(x, p) - y) ** 2 for x, y, p in datos) / len(datos)
    metodos = {"Elo simple": (lambda x, p: p)}
    for nombre, n in (("Elo corregido", 2), ("Completo: fuerza, temporada, forma, duelos y descanso", 7)):
        w = ajustar([(x, y) for x, y, _ in hist[:a]], n)
        metodos[nombre] = lambda x, p, w=w: sigmoide(sum(wi * xi for wi, xi in zip(w, x)))
    elegido = min(metodos, key=lambda m: brier(hist[a:b], metodos[m]))   # se elige en un tramo
    final = {m: brier(hist[b:], f) for m, f in metodos.items()}          # y se mide en otro, más reciente
    ahora = datetime.now(timezone.utc)
    probs = {(liga, j["fecha"], f"{j['visita']} @ {j['local']}"): metodos[elegido](x, p)
             for j, x, y, p in filas if j["pre"] and ahora < j["fecha"] < ahora + timedelta(days=3)}
    texto = " · ".join(f"{m}: {v:.4f}" for m, v in final.items())
    return probs, (f"<ul><li><strong>{liga}: qué método acierta más</strong><small>Usado: {elegido}<br>"
                   f"Error en partidos recientes (menor es mejor): {texto}</small></li></ul>")

def futbol(juegos, muestras, proximos):
    """Lo mismo para fútbol, con tres resultados (local, empate, visitante).

    muestras: [(partido jugado, [p local, p empate, p visitante])] del modelo de goles.
    proximos: {id(partido): [p local, p empate, p visitante]}.
    """
    cfg = dict(k=20, local=60, empates=True)
    rasgos_por = {id(j): x for j, x, _, _ in rasgos(juegos, cfg)}
    logit = lambda p: math.log(max(.01, min(.99, p)) / (1 - max(.01, min(.99, p))))
    def vector(j, p, k):
        x = rasgos_por[id(j)]
        otros = x[2:]
        if k == 1:      # para el empate importa cuán parejos son
            otros = [abs(v) for v in otros]
        return [1.0, logit(p[k])] + otros
    datos = []
    for j, p in muestras:
        a, b = j["marc"]["home"][0], j["marc"]["away"][0]
        datos.append((j, p, 0 if a > b else 1 if a == b else 2))
    if len(datos) < 500:
        return {}, "<p>Fútbol: pocos partidos para aprender pesos.</p>"
    i, k2 = int(len(datos) * .6), int(len(datos) * .8)
    def hacer(n):
        pesos = [ajustar([(vector(j, p, k), int(r == k)) for j, p, r in datos[:i]], n) for k in range(3)]
        def predecir(j, p):
            q = [sigmoide(sum(w * v for w, v in zip(pesos[k], vector(j, p, k)))) for k in range(3)]
            return [v / sum(q) for v in q]
        return predecir
    metodos = {"Modelo de goles": lambda j, p: p, "Goles corregido": hacer(2),
               "Completo: fuerza, temporada, forma, duelos y descanso": hacer(7)}
    brier = lambda tramo, f: sum(sum((q - (r == k)) ** 2 for k, q in enumerate(f(j, p))) for j, p, r in tramo) / len(tramo)
    elegido = min(metodos, key=lambda m: brier(datos[i:k2], metodos[m]))
    texto = " · ".join(f"{m}: {brier(datos[k2:], f):.4f}" for m, f in metodos.items())
    probs = {id(j): metodos[elegido](j, proximos[id(j)]) for j in juegos if id(j) in proximos}
    return probs, (f"<ul><li><strong>Fútbol: qué método acierta más</strong><small>Usado: {elegido}<br>"
                   f"Error en partidos recientes (menor es mejor): {texto}</small></li></ul>")
