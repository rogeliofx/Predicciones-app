"""Combos del día: elige hasta 3 por día, de 2 o 3 partidos distintos, y los guarda para compararlos con el resultado real.

Kalshi no publica el precio de un combo hasta que alguien lo pide, así que aquí el precio es una estimación:
comprar cada partido por separado, más un recargo, más la comisión."""
import html, itertools, math
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import poly
import red
from analista import costo

RUTA = "docs/combos.json"
API = "https://api.elections.kalshi.com/trade-api/v2/"
COLECCION = "KXMVESPORTSMULTIGAMEEXTENDED-R"   # mercados que Kalshi deja unir en un combo
FARGO = ZoneInfo("America/Chicago")
RECARGO = .03        # mediana en 13 combos públicos de 2 y 3 partidos (2 de enero de 2027): muestra pequeña
DIFERENCIA = .04     # máximo entre compra y venta en cada partido
MINIMO = 100         # combos cerrados para empezar a juzgar
# partidos por combo, probabilidad mínima de cada partido, precio máximo de cada partido, probabilidad del combo y qué se busca
PERFILES = {
    "Tres de 80% o más": dict(partidos=(3,), cada=.80, precio=.92, junto=(0, 1), orden="media"),
    "Más probable": dict(partidos=(2, 3), cada=0, precio=.85, junto=(0, 1), orden="app"),
    "Mayor ganancia": dict(partidos=(2, 3), cada=0, precio=.85, junto=(.20, .40), orden="media"),
}

def texto(f):
    """El mercado en palabras sencillas."""
    sub, tipo = f["pick"].split("SÍ: ")[-1], f["tipo"].split(" · ")[-1]
    if tipo == "GAME":
        return "Gana " + sub
    if tipo == "SPREAD":
        return sub.replace(" wins by over ", " gana por más de ").replace(" points", " puntos").replace(" runs", " carreras")
    if tipo in ("TOTAL", "TEAMTOTAL"):
        sub = sub.replace("Over ", "Más de ").replace(" over ", ": más de ").replace(" points", " puntos").replace(" runs", " carreras")
        return sub.replace(" scored", "") + (" entre los dos" if tipo == "TOTAL" else "")
    if tipo == "Total de goles":
        return sub.replace("Over ", "Más de ").replace(" goals scored", " goles entre los dos")
    if tipo == "Córners":
        return sub.replace("+ corners", " córners o más")
    return {"Empate": "Empate", "Ambos anotan": "Los dos equipos marcan"}.get(tipo, sub)

def candidatas(filas, final, permitidos):
    """Mercados del partido completo, con precio firme y que la app sabe calcular."""
    salida = []
    for f in filas:
        if (f["modelo"] and f.get("ticker") and "→ SÍ:" in f["pick"]
                and (f["liga"] == "Fútbol" and not f["tipo"].startswith(("1ª", "2ª")) or f["tipo"] == "GAME" or f["tipo"].startswith("Partido · "))
                and .2 <= f["precio"] <= .92 and 2 * (f["precio"] - f["mid"]) <= DIFERENCIA + 1e-9
                and f.get("estado") != "no pasa" and abs(f["equipos"] - f["mid"]) <= .08
                and (permitidos is None or f["ticker"].rsplit("-", 1)[0] in permitidos)):
            salida.append(pierna(f, final))
    return salida

def pierna(f, final):
    return dict(t=f["ticker"], n=texto(f), g=f["partido"], l=f["liga"], f=f["fecha"].isoformat(), app=round(final(f), 4),
                kalshi=round(f["mid"], 4), precio=round(f["precio"], 4), probado=f.get("estado") == "mejora a Kalshi",
                poly=[f["poly"]["precio"], f["poly"]["tasa"]] if (f.get("poly") or {}).get("combo") else None)

def medir(piernas):
    """Probabilidad, precio estimado y resultado medio por cada $100."""
    app, kalshi, suma = (math.prod(p[k] for p in piernas) for k in ("app", "kalshi", "precio"))
    precio = min(suma * (1 + RECARGO), .99)
    return dict(app=app, kalshi=kalshi, precio=precio, costo=costo(precio), media=100 * (app / costo(precio) - 1))

def cobros(piernas, m):
    """[(sitio, cobro estimado por cada $100)], del mejor al peor. El recargo de Polymarket no se conoce: se usa el mismo."""
    v = [("Kalshi", 100 / m["costo"])]
    if all(p.get("poly") for p in piernas):
        precio = min(math.prod(p["poly"][0] for p in piernas) * (1 + RECARGO), .99)
        v.append(("Polymarket", 100 / poly.combo_poly(precio, max(p["poly"][1] for p in piernas))))
    return sorted(v, key=lambda x: -x[1])

def en_el_mejor(piernas):
    """Las cuentas del combo con el precio del sitio que mejor paga."""
    m = medir(piernas)
    return dict(m, media=m["app"] * cobros(piernas, m)[0][1] - 100)

def elegir(piernas):
    """Un combo por perfil. Nunca une dos mercados del mismo partido, porque uno influye en el otro."""
    partido = lambda p: (p["g"], p["f"])
    por_partido = {}
    for p in piernas:
        por_partido.setdefault(partido(p), []).append(p)
    combos = {}
    for nombre, x in PERFILES.items():
        (bajo, alto), orden = x["junto"], x["orden"]
        # solo las mejores de cada partido, para no probar millones de combinaciones
        valor = (lambda p: p["app"]) if orden == "app" else (lambda p: p["app"] / p["precio"])
        lista = [p for v in por_partido.values()
                 for p in sorted((p for p in v if p["app"] >= x["cada"] and p["precio"] <= x["precio"]), key=valor, reverse=True)[:4]]
        lista = sorted(lista, key=valor, reverse=True)[:45]
        mejor = None
        for n in x["partidos"]:
            for c in itertools.combinations(lista, n):
                if len({partido(p) for p in c}) == n and bajo <= math.prod(p["app"] for p in c) <= alto:
                    m = medir(c)
                    if mejor is None or m[orden] > mejor[0]:
                        mejor = (m[orden], c)
        if mejor:
            combos[nombre] = sorted(mejor[1], key=lambda p: p["f"])
    return combos

def permitidos(errores):
    try:
        for c in red.pedir(API + "multivariate_event_collections", {"status": "open", "limit": 100})["multivariate_contracts"]:
            if c["collection_ticker"] == COLECCION:
                return set(c["associated_event_tickers"])
    except Exception as e:
        errores.append(f"Combos: no se pudo comprobar qué partidos admite Kalshi ({type(e).__name__})")
    return None

def liquidar(h, ahora, errores):
    """Anota lo que pagó cada partido: 1 acertó, 0 falló, .5 empate en la NFL. El combo paga el producto."""
    limite = (ahora - timedelta(hours=2)).isoformat()
    abiertas = [p for x in h.values() for p in x["piernas"] if p.get("r") is None and p["f"] < limite]
    tickers, pagos = sorted({p["t"] for p in abiertas}), {}
    try:
        for i in range(0, len(tickers), 100):
            for m in red.pedir(API + "markets", {"tickers": ",".join(tickers[i:i + 100]), "limit": 200}).get("markets", []):
                if m.get("result") in ("yes", "no"):
                    pagos[m["ticker"]] = float(m["result"] == "yes")
                elif m.get("result") == "scalar" and m.get("settlement_value_dollars") not in (None, ""):
                    pagos[m["ticker"]] = float(m["settlement_value_dollars"])
    except Exception as e:
        errores.append(f"Combos sin resultados nuevos ({type(e).__name__})")
    for p in abiertas:
        p["r"] = pagos.get(p["t"])
    for x in h.values():
        if x["pago"] is None and all(p.get("r") is not None for p in x["piernas"]):
            x["pago"] = math.prod(p["r"] for p in x["piernas"])

def maximo(valor):
    """Precio por contrato que, con la comisión, cuesta justo ese valor."""
    return (1.07 - math.sqrt(1.07 ** 2 - .28 * valor)) / .14

def decision(piernas, m):
    if m["media"] <= 0:
        return "NO COMPENSA", "pagarías más de lo que vale"
    if m["media"] >= 3 and all(p["probado"] for p in piernas):
        return "CANDIDATO", "hay margen y la app ha mejorado a Kalshi en estos mercados"
    return "SOLO EN SIMULACIÓN", "la app ve margen, pero aún no ha demostrado que acierte más que Kalshi"

def tarjeta(nombre, piernas, ahora):
    e, m = html.escape, en_el_mejor(piernas)
    hora = lambda p: datetime.fromisoformat(p["f"]).astimezone(FARGO).strftime("%d/%m %H:%M")
    marca = lambda p: ("" if p.get("r") is None else " ✅ acertó" if p["r"] == 1 else " ❌ falló" if p["r"] == 0 else f" · pagó {p['r']:.0%}")
    lista = "".join(f"<br>• <strong>{e(p['n'])}</strong> ({p['app']:.0%}){marca(p)}<br>{e(p['g'])} · {e(p['l'])} · {hora(p)}" for p in piernas)
    cabeza = f"<li><b>{m['app']:.0%}</b>{nombre}: combo de {len(piernas)}<small>{lista}<br><br>"
    if any(datetime.fromisoformat(p["f"]) <= ahora for p in piernas):
        return cabeza + "<strong>Ya empezó.</strong> Queda guardado para comprobar si acierta.</small></li>"
    vale = min(m["app"], m["kalshi"])
    estado, razon = decision(piernas, m)
    return (cabeza + f"Pasan todos: app {m['app']:.0%} · Kalshi {m['kalshi']:.0%}<br>"
            f"Por cada $100 cobrarías, si aciertas todos (estimado):<br>{poly.frase(cobros(piernas, m))}<br>"
            f"Si falla uno, pierdes los $100<br>"
            f"Según la app, en el mejor sitio de media {'ganas' if m['media'] > 0 else 'pierdes'} ${abs(m['media']):.1f} por cada $100<br>"
            f"<strong>No pagues más de {100 * maximo(vale):.0f}¢ por contrato en Kalshi</strong>. En cualquier sitio, por cada $100 deberías cobrar al menos ${100 / vale:.0f}, comisión incluida"
            f"<br><strong>{estado}</strong>: {razon}.</small></li>")

def resumen(h):
    """Resultado de los combos guardados, como si se hubieran puesto $100 en cada uno."""
    cerrados = [x for x in h.values() if x["pago"] is not None]
    titulo = "<h2>¿Aciertan los combos?</h2>"
    if not cerrados:
        return titulo + f"<ul><li>{len(h)} combos guardados, aún sin resultados.</li></ul>"
    lineas = ""
    for nombre in PERFILES:
        v = [x for x in cerrados if x["perfil"] == nombre]
        if v:
            dinero = sum(100 * (x["pago"] / x["costo"] - 1) for x in v)
            lineas += (f"<li><strong>{nombre}</strong><small>Acertados {sum(x['pago'] == 1 for x in v)} de {len(v)} · la app esperaba "
                       f"{sum(x['app'] for x in v):.1f} y Kalshi {sum(x['kalshi'] for x in v):.1f}<br>"
                       f"Con $100 simulados en cada uno, al precio estimado: {'+' if dinero >= 0 else '−'}${abs(dinero):.0f}</small></li>")
    return titulo + f"<p>Dinero simulado. Con menos de {MINIMO} combos, el resultado puede ser suerte.</p><ul>{lineas}</ul>"

def actualizar(filas, final, errores, ahora=None):
    """Fija los combos de hoy en la primera corrida del día, anota resultados y devuelve la parte de la página."""
    ahora = ahora or datetime.now(timezone.utc)
    h = red.leer_json(RUTA, {})
    liquidar(h, ahora, errores)
    dia = lambda f: datetime.fromisoformat(f).astimezone(FARGO).date()
    hoy = ahora.astimezone(FARGO).date()
    manana = hoy + timedelta(days=1)
    futuras = [p for p in candidatas(filas, final, permitidos(errores)) if datetime.fromisoformat(p["f"]) > ahora]
    for nombre, piernas in elegir([p for p in futuras if dia(p["f"]) == hoy]).items():
        if f"{hoy}|{nombre}" not in h:   # una vez fijado no cambia: así no se puede maquillar el resultado
            m = medir(piernas)
            h[f"{hoy}|{nombre}"] = dict(perfil=nombre, visto=ahora.isoformat(), pago=None, piernas=piernas,
                                        **{k: round(m[k], 4) for k in ("app", "kalshi", "precio", "costo")})
    red.guardar_json(RUTA, h)
    # los fijados se muestran con los números de ahora
    actual = {f["ticker"]: pierna(f, final) for f in filas if f["modelo"] and f.get("ticker") and "→ SÍ:" in f["pick"]}
    de_hoy = {n: [dict(p, **{k: v for k, v in actual.get(p["t"], {}).items() if k in ("app", "kalshi", "precio", "probado", "poly")})
                  for p in h[f"{hoy}|{n}"]["piernas"]] for n in PERFILES if f"{hoy}|{n}" in h}
    de_manana = elegir([p for p in futuras if dia(p["f"]) == manana])
    def orden(nc):   # del más probable al menos; los que ya empezaron, al final
        return any(datetime.fromisoformat(p["f"]) <= ahora for p in nc[1]), -medir(nc[1])["app"]
    def bloque(titulo, nota, combos):
        if not combos:
            return f"<h2>{titulo}</h2><p>No hay partidos suficientes que cumplan las condiciones.</p>"
        abiertos = [c for c in combos.values() if all(datetime.fromisoformat(p["f"]) > ahora for p in c)]
        aviso = ("<p><strong>Ninguno de estos combos compensa al precio estimado.</strong> Lo prudente es no comprar.</p>"
                 if abiertos and all(decision(c, en_el_mejor(c))[0] == "NO COMPENSA" for c in abiertos) else "")
        return f"<h2>{titulo}</h2><p>{nota}</p>{aviso}<ul>{''.join(tarjeta(n, c, ahora) for n, c in sorted(combos.items(), key=orden))}</ul>"
    return (bloque(f"Combos de hoy, {hoy:%d/%m}", "Del más probable al menos. Se eligen al empezar el día y ya no cambian; los números sí se actualizan.", de_hoy)
            + bloque(f"Avance de mañana, {manana:%d/%m}", "Pueden cambiar hasta que empiece el día.", de_manana)
            + "<p><small>Cuanto más paga un combo, menos veces acierta. El precio es una estimación: los partidos por separado, un "
            f"{RECARGO:.0%} de recargo (visto en solo 13 combos públicos) y la comisión. En Polymarket se supone el mismo recargo, sin comprobar. "
            "Mira el precio real en cada sitio antes de decidir. "
            "El cálculo supone que un partido no influye en otro.</small></p>" + resumen(h))
