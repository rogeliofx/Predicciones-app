#!/usr/bin/env python3
"""Versión pública de Pro Edge AI: solo probabilidades y datos deportivos. Nada de dinero.

Uso:  python -m publica.generar            escribe publica/salida/index.html
      PUBLICA_PROVEEDOR=archivo ...        cambia de proveedor de datos (ver proveedor.py)
"""
import base64, html, os, re
from datetime import datetime, timedelta, timezone
import analista
import equipos
import futbol
from publica import datos, ganancia, modelo, pestanas, proveedor
from publica.pestanas import UNIDAD, bajas, cuando, promedio

AQUI = os.path.dirname(os.path.abspath(__file__))
SALIDA = os.path.join(AQUI, "salida", "index.html")   # al lado se escribe datos.json, para la app de iPhone y iPad
DIAS = 3
e = html.escape

# Si algo de esto aparece en la página, no se escribe. Solo se libran las dos pestañas de ganancia.py.
PROHIBIDO = re.compile(r"\b(kalshi|polymarket|precios?|cuotas?|apuestas?|apostar|operar|operaci[oó]n(es)?|dinero|d[oó]lares|"
                       r"ganancias?|rentab\w+|comisi[oó]n(es)?|invertir|inversi[oó]n|roi|(?-i:traders?|trading))\b|[$¢€]\s?\d|\d\s?[$¢€]", re.I)

MERCADOS = re.compile("kalshi|polymarket", re.I)

def revisar(pagina):
    """Devuelve la página, o el archivo de datos de la app, si no habla de dinero."""
    texto = html.unescape(re.sub(r"<(script|style)\b.*?</\1>|<[^>]+>", " ", pagina, flags=re.S | re.I))
    malo = PROHIBIDO.search(texto) or MERCADOS.search(pagina)
    if malo:
        raise ValueError(f"La página pública no puede incluir: {malo.group(0)!r}")
    return pagina

def grado(p, liga):
    if liga == "Fútbol":   # con tres resultados posibles, 50% ya es mucho
        return "Muy favorito" if p >= .7 else "Favorito" if p >= .5 else "Muy parejo"
    return "Muy favorito" if p >= .8 else "Favorito" if p >= .65 else "Ligero favorito" if p >= .55 else "Muy parejo"

def barra(nombre, p, clase=""):
    return f'<div class="fila {clase}"><span>{e(nombre)}</span><b>{p:.0%}</b><i><u style="width:{100 * p:.0f}%"></u></i></div>'

def preparar(liga, juegos, lesiones, ahora):
    """Partidos próximos y en juego con su porcentaje, y la prueba con partidos pasados."""
    if liga == "Fútbol":
        (probs, prueba), (goles, _) = modelo.tres_resultados(juegos), modelo.tres_goles(juegos)
        marcas = {}
    else:
        (probs, prueba), goles = modelo.dos_resultados(liga, juegos), {}
        # en MLB el marcador esperado no acierta más que la media de la liga: no se enseña
        marcas = {} if liga == "MLB" else modelo.marcador(liga, juegos)
    salida, vivos = [], []
    for j in juegos:
        if pestanas.en_juego(j, ahora):
            p = probs.get(id(j))
            nombres = [j["local"], "Empate", j["visita"]] if p and len(p) == 3 else [j["local"], j["visita"]]
            vivos.append(dict(juego=j, liga=liga, antes=" · ".join(f"{n} {x:.0%}" for n, x in zip(nombres, p)) if p else ""))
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
        faltan = "" if lesiones is None else "<br>".join(f"{e(t)}: {e(bajas(lesiones.get(t, [])))}" for t in (h, a))
        if faltan:
            cuerpo += f"<h4>Lesiones (no cuentan en el porcentaje)</h4><p>{faltan}</p>"
        mejor = orden[0]
        titulo = "Empate" if nombres[mejor] == "Empate" else "Gana " + nombres[mejor]
        salida.append(dict(p=p[mejor], fecha=j["fecha"], liga=liga, juego=j, titulo=titulo, equipo=eq, duelos=duelos,
                           resultados=[(nombres[i], p[i]) for i in orden], goles=goles.get(id(j)), marcador=marcas.get(id(j)), favor=favor, contra=contra,
                           grado=grado(p[mejor], liga), lesiones=faltan, html=(
            f'<details class="partido" data-p="{p[mejor]:.4f}" data-t="{j["fecha"].isoformat()}"><summary>'
            f'<b class="num">{p[mejor]:.0%}</b><span class="quien">{e(titulo)}'
            f'<small>{e(a)} en casa de {e(h)}<br>{e(j["torneo"])} · {cuando(j["fecha"])} · {grado(p[mejor], liga)}</small></span></summary>'
            f"<div>{cuerpo}</div></details>")))
    return salida, vivos, prueba

def pagina(partidos, vivos, pruebas, equipos_html, errores, privada):
    with open(os.path.join(AQUI, "plantilla.html"), encoding="utf-8") as fh:
        plantilla = fh.read()
    with open(os.path.join(AQUI, "..", "docs", "icono.png"), "rb") as fh:
        icono = "data:image/png;base64," + base64.b64encode(fh.read()).decode()
    juntar = lambda v: "".join(x["html"] for x in v)
    top = sorted(partidos, key=lambda x: -x["p"])[:12]
    medidas = {liga: modelo.medir(prueba) for liga, prueba in pruebas.items()}
    secciones = [("conclusion", "🧠 Conclusión", pestanas.conclusion(partidos, medidas)), ("vivo", "🔴 En vivo", pestanas.en_vivo(vivos))]
    for liga in proveedor.LIGAS:
        v = sorted((x for x in partidos if x["liga"] == liga), key=lambda x: x["fecha"])
        orden = '<p class="orden">Ordenar por <button data-o="t" class="on">hora</button><button data-o="p">probabilidad</button></p>' if len(v) > 1 else ""
        secciones.append((futbol.limpio(liga), liga, orden + (f'<div class="lista">{juntar(v)}</div>' if v else
                         "<p>No hay partidos en los próximos tres días. Puede estar fuera de temporada.</p>")))
    secciones += [("top", "Más probables", "<p>Los 12 resultados con el porcentaje más alto de los próximos tres días.</p>"
                   + (juntar(top) or "<p>No hay partidos próximos.</p>")),
                  ("combos", "Combos", pestanas.combos(partidos, pruebas)),
                  ("equipos", "Equipos", "<p>Equipos que juegan en los próximos tres días, del más fuerte al más débil de cada deporte. "
                   "En fútbol, la comparación entre ligas es aproximada.</p>" + equipos_html),
                  ("aciertos", "Aciertos", pestanas.aciertos(pruebas)), ("calidad", "Calidad", pestanas.calidad(medidas))]
    cambios = {
        "ICONO": icono, "AVISO": '<p class="privada">Vista previa privada. No la compartas: los partidos son reales, pero su fuente de datos no permite publicarlos.</p>' if privada else "",
        "HORA": datetime.now(timezone.utc).isoformat(), "ERRORES": f"<p>{e(' · '.join(errores))}</p>" if errores else ""}
    def montar(secciones):
        return re.sub("__([A-Z]+)__", lambda m: dict(cambios,
            BOTONES="".join(f'<button data-s="{i}">{t}</button>' for i, t, _ in secciones),
            SECCIONES="".join(f'<section id="{i}" hidden><h2>{t}</h2>{c}</section>' for i, t, c in secciones))[m.group(1)], plantilla)
    revisar(montar(secciones))
    final = montar(secciones[:7] + ganancia.secciones(partidos) + secciones[7:])
    if MERCADOS.search(final):
        raise ValueError("La página pública no puede nombrar mercados")
    return final

def main():
    fuente, ahora = proveedor.elegido(), datetime.now(timezone.utc)
    partidos, vivos, pruebas, equipos_html, fichas, errores = [], [], {}, "", [], []
    for liga in getattr(fuente, "ligas", proveedor.LIGAS):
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
        nuevos, ahora_mismo, pruebas[liga] = preparar(liga, juegos, lesiones, ahora)
        partidos += nuevos
        vivos += ahora_mismo
        try:
            plantilla = fuente.plantillas(liga, {eq for x in nuevos for eq in (x["juego"]["local"], x["juego"]["visita"])})
        except Exception:
            plantilla = {}
            errores.append(f"{liga}: sin plantillas")
        fichas += datos.fichas(liga, juegos, nuevos, lesiones, plantilla)
        equipos_html += pestanas.fichas(liga, juegos, nuevos, lesiones, plantilla)
        print(f"{liga}: {len(nuevos)} partidos próximos, {len(ahora_mismo)} en juego")
    if not pruebas:
        raise SystemExit("Sin datos: se conserva la página anterior")
    texto = pagina(partidos, vivos, pruebas, equipos_html, errores, not fuente.publicable)
    os.makedirs(os.path.dirname(SALIDA), exist_ok=True)
    with open(SALIDA, "w", encoding="utf-8") as fh:
        fh.write(texto)
    with open(os.path.join(os.path.dirname(SALIDA), "datos.json"), "w", encoding="utf-8") as fh:
        fh.write(revisar(datos.exportar(partidos, vivos, pruebas, fichas, ahora)))
    print(f"Escrita {SALIDA} ({len(texto) // 1024} KB)")

if __name__ == "__main__":
    main()
