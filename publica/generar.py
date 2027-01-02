#!/usr/bin/env python3
"""Versión pública de Pro Edge AI: solo probabilidades y datos deportivos. Nada de dinero.

Uso:  python -m publica.generar            escribe publica/salida/index.html
      PUBLICA_PROVEEDOR=archivo ...        cambia de proveedor de datos (ver proveedor.py)
"""
import base64, html, os, re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import analista
import equipos
import futbol
from publica import modelo, proveedor

AQUI = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(AQUI, "salida", "index.html")
DIAS = 3
UNIDAD = {"NFL": "puntos", "NBA": "puntos", "MLB": "carreras", "Fútbol": "goles"}
e = html.escape

# Si algo de esto aparece en la página, no se escribe.
PROHIBIDO = re.compile(r"\b(kalshi|polymarket|precios?|cuotas?|apuestas?|apostar|operar|operaci[oó]n(es)?|dinero|d[oó]lares|"
                       r"ganancias?|rentab\w+|comisi[oó]n(es)?|invertir|inversi[oó]n|combos?|roi|trad(er|ers|ing))\b|[$¢€]\s?\d|\d\s?[$¢€]", re.I)

def revisar(pagina):
    texto = html.unescape(re.sub(r"<(script|style)\b.*?</\1>|<[^>]+>", " ", pagina, flags=re.S | re.I))
    malo = PROHIBIDO.search(texto) or re.search("kalshi|polymarket", pagina, re.I)
    if malo:
        raise ValueError(f"La página pública no puede incluir: {malo.group(0)!r}")
    return pagina

def grado(p, liga):
    if liga == "Fútbol":   # con tres resultados posibles, 50% ya es mucho
        return "Muy favorito" if p >= .7 else "Favorito" if p >= .5 else "Muy parejo"
    return "Muy favorito" if p >= .8 else "Favorito" if p >= .65 else "Ligero favorito" if p >= .55 else "Muy parejo"

def barra(nombre, p, clase=""):
    return f'<div class="fila {clase}"><span>{e(nombre)}</span><b>{p:.0%}</b><i><u style="width:{100 * p:.0f}%"></u></i></div>'

ESTADOS = {"out": "baja", "doubtful": "dudoso", "questionable": "en duda", "day-to-day": "día a día",
           "injured reserve": "lesión larga", "suspension": "sancionado"}

def bajas(nombres):
    """Jugadores con estado de lesión en español, sin los que ya están disponibles."""
    salida = []
    for x in nombres:
        jugador, _, estado = x.rstrip(")").rpartition(" (")
        if estado.lower() not in ("active", "probable"):
            salida.append(f"{jugador} ({ESTADOS.get(estado.lower(), estado)})")
    return ", ".join(salida[:10]) + (f" y {len(salida) - 10} más" if len(salida) > 10 else "") or "sin bajas en la lista"

def promedio(juegos, eq, unidad):
    """Lo que marca y recibe un equipo en sus últimos 10 partidos."""
    v = [j["marc"]["home"][0:1] + j["marc"]["away"][0:1] if j["local"] == eq else j["marc"]["away"][0:1] + j["marc"]["home"][0:1]
         for j in juegos if j["fin"] and eq in (j["local"], j["visita"])][-10:]
    return (f"marca {sum(x for x, _ in v) / len(v):.1f} y recibe {sum(y for _, y in v) / len(v):.1f} {unidad} "
            f"por partido (últimos {len(v)})") if v else "sin datos"

def preparar(liga, juegos, lesiones, ahora):
    """Partidos de los próximos días con su porcentaje, y la prueba con partidos pasados."""
    if liga == "Fútbol":
        (probs, prueba), (goles, _) = modelo.tres_resultados(juegos), modelo.tres_goles(juegos)
        marcas = {}
    else:
        (probs, prueba), goles = modelo.dos_resultados(liga, juegos), {}
        # en MLB el marcador esperado no acierta más que la media de la liga: no se enseña
        marcas = {} if liga == "MLB" else modelo.marcador(liga, juegos)
    salida = []
    for j in juegos:
        if not (j["pre"] and ahora < j["fecha"] < ahora + timedelta(days=DIAS) and id(j) in probs):
            continue
        p, h, a = probs[id(j)], j["local"], j["visita"]
        nombres = [h, "Empate", a] if len(p) == 3 else [h, a]
        orden = sorted(range(len(p)), key=lambda i: -p[i])
        eq = h if p[0] >= p[-1] else a
        rival = a if eq == h else h
        cuerpo = "<h4>Probabilidad de cada resultado</h4>" + "".join(
            barra(nombres[i] if nombres[i] == "Empate" else "Gana " + nombres[i], p[i], "alta" if i == orden[0] else "") for i in orden)
        if id(j) in goles:
            cuerpo += "<h4>Goles</h4>" + barra("3 goles o más en el partido", goles[id(j)])
        if id(j) in marcas:
            x, y = marcas[id(j)]
            cuerpo += f"<h4>Marcador esperado</h4><p>{e(h)} {x:.0f} – {y:.0f} {e(a)} · {x + y:.0f} puntos en total</p>"
        favor, contra = analista.factores(juegos, eq, rival, j)
        lista = lambda v: "<ul>" + "".join(f"<li>{e(t)}</li>" for t in v) + "</ul>" if v else "<p>Nada destacado.</p>"
        cuerpo += f"<h4>A favor de {e(eq)}</h4>{lista(favor)}<h4>En contra</h4>{lista(contra)}"
        duelos = [x for x in juegos if x["fin"] and {x["local"], x["visita"]} == {h, a}][-5:]
        cuerpo += f"<h4>Cómo llegan</h4>" + "".join(
            f"<p><strong>{e(t)}</strong>: {equipos.racha(juegos, t)}; {promedio(juegos, t, UNIDAD[liga])}</p>" for t in (h, a))
        if duelos:
            cuerpo += "<h4>Últimos partidos entre ellos</h4><p>" + "<br>".join(
                f"{x['fecha']:%d/%m/%y} · {e(x['local'])} {x['marc']['home'][0]} – {x['marc']['away'][0]} {e(x['visita'])}"
                for x in reversed(duelos)) + "</p>"
        if lesiones is not None:
            cuerpo += "<h4>Lesiones (no cuentan en el porcentaje)</h4><p>" + "<br>".join(
                f"{e(t)}: {e(bajas(lesiones.get(t, [])))}" for t in (h, a)) + "</p>"
        mejor = orden[0]
        salida.append(dict(p=p[mejor], fecha=j["fecha"], liga=liga, html=(
            f'<details class="partido" data-p="{p[mejor]:.4f}" data-t="{j["fecha"].isoformat()}"><summary>'
            f'<b class="num">{p[mejor]:.0%}</b><span class="quien">{"Empate" if nombres[mejor] == "Empate" else "Gana " + e(nombres[mejor])}'
            f'<small>{e(a)} en casa de {e(h)}<br>{e(j["torneo"])} · <time datetime="{j["fecha"].isoformat()}">'
            f'{j["fecha"].astimezone(ZoneInfo("America/Chicago")):%d/%m %H:%M}</time> · {grado(p[mejor], liga)}</small></span></summary>'
            f"<div>{cuerpo}</div></details>")))
    return salida, modelo.medir(prueba)

def tabla_aciertos(liga, m):
    if not m:
        return f"<h3>{liga}</h3><p>Todavía no hay partidos suficientes para comprobarlo.</p>"
    filas = "".join(f"<tr><td>{dicho:.0%}</td><td>{real:.0%}</td><td>{n}</td></tr>" for _, n, dicho, real in m["franjas"] if n >= 20)
    nota = " En fútbol hay tres resultados posibles, así que acertar es más difícil." if liga == "Fútbol" else ""
    return (f"<h3>{liga}</h3><p>Acertó el resultado en <strong>{m['acierto']:.0%}</strong> de {m['n']:,} partidos desde "
            f"{m['desde']:%d/%m/%Y}.{nota}</p><table><tr><th>La app decía</th><th>Ocurrió</th><th>Partidos</th></tr>{filas}</table>").replace(",", ".")

def pagina(partidos, medidas, errores, privada):
    with open(os.path.join(AQUI, "plantilla.html"), encoding="utf-8") as fh:
        plantilla = fh.read()
    with open(os.path.join(AQUI, "..", "docs", "icono.png"), "rb") as fh:
        icono = "data:image/png;base64," + base64.b64encode(fh.read()).decode()
    juntar = lambda v: "".join(x["html"] for x in v)
    top = sorted(partidos, key=lambda x: -x["p"])[:12]
    secciones, botones = [("top", "Más probables", "<p>Los 12 resultados con el porcentaje más alto de los próximos tres días.</p>"
                           + (juntar(top) or "<p>No hay partidos próximos.</p>"))], ""
    for liga in proveedor.LIGAS:
        v = sorted((x for x in partidos if x["liga"] == liga), key=lambda x: x["fecha"])
        orden = '<p class="orden">Ordenar por <button data-o="t" class="on">hora</button><button data-o="p">probabilidad</button></p>' if len(v) > 1 else ""
        secciones.append((futbol.limpio(liga), liga, orden + (f'<div class="lista">{juntar(v)}</div>' if v else
                         "<p>No hay partidos en los próximos tres días. Puede estar fuera de temporada.</p>")))
    secciones.append(("aciertos", "Aciertos", "<p>Comprobado con partidos ya jugados. Cada mes se calculó usando solo los partidos "
                      "anteriores, como si no se supiera el resultado. Si las dos columnas se parecen, el porcentaje es de fiar.</p>"
                      + "".join(tabla_aciertos(k, m) for k, m in medidas.items())))
    cambios = {
        "ICONO": icono, "AVISO": '<p class="privada">Vista previa privada. No la compartas: los partidos son reales, pero su fuente de datos no permite publicarlos.</p>' if privada else "",
        "HORA": datetime.now(timezone.utc).isoformat(), "ERRORES": f"<p>{e(' · '.join(errores))}</p>" if errores else "",
        "BOTONES": "".join(f'<button data-s="{i}">{t}</button>' for i, t, _ in secciones),
        "SECCIONES": "".join(f'<section id="{i}" hidden><h2>{t}</h2>{c}</section>' for i, t, c in secciones)}
    return revisar(re.sub("__([A-Z]+)__", lambda m: cambios[m.group(1)], plantilla))

def main():
    fuente, ahora = proveedor.elegido(), datetime.now(timezone.utc)
    partidos, medidas, errores = [], {}, []
    for liga in proveedor.LIGAS:
        try:
            juegos = fuente.partidos(liga)
        except Exception as error:
            print(f"{liga}: {type(error).__name__}: {error}")
            errores.append(f"{liga}: datos no disponibles ahora")
            continue
        try:
            lesiones = fuente.lesiones(liga)
        except Exception:
            lesiones = None
            errores.append(f"{liga}: sin lista de lesiones")
        nuevos, medidas[liga] = preparar(liga, juegos, lesiones, ahora)
        partidos += nuevos
        print(f"{liga}: {len(nuevos)} partidos próximos")
    if not medidas:
        raise SystemExit("Sin datos: se conserva la página anterior")
    texto = pagina(partidos, medidas, errores, not fuente.publicable)
    os.makedirs(os.path.dirname(SALIDA), exist_ok=True)
    with open(SALIDA, "w", encoding="utf-8") as fh:
        fh.write(texto)
    print(f"Escrita {SALIDA} ({len(texto) // 1024} KB)")

if __name__ == "__main__":
    main()
