"""Pestañas de la versión pública que resumen todos los partidos: conclusión, en vivo, combos, equipos, aciertos y calidad."""
import html, math
from collections import defaultdict
from datetime import timedelta
from zoneinfo import ZoneInfo
import equipos

FARGO = ZoneInfo("America/Chicago")
UNIDAD = {"NFL": "puntos", "NBA": "puntos", "MLB": "carreras", "Fútbol": "goles"}
MAXIMO = 3   # partidos por combo
e = html.escape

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

def cuando(fecha):
    return f'<time datetime="{fecha.isoformat()}">{fecha.astimezone(FARGO):%d/%m %H:%M}</time>'

def ficha(p, titulo, detalle, cuerpo, clase="", datos=""):
    return (f'<details class="{clase}" {datos}><summary><b class="num">{p}</b><span class="quien">{titulo}<small>{detalle}</small></span>'
            f"</summary><div>{cuerpo}</div></details>")

def conclusion(partidos, medidas):
    """Un resumen en palabras de cada partido, del más claro al más parejo."""
    salida = ""
    for x in sorted(partidos, key=lambda x: -x["p"]):
        j, m = x["juego"], medidas[x["liga"]]
        pasado = next((f for f in (m or {}).get("franjas", []) if f[0] == min(int(x["p"] * 10), 9) and f[1] >= 20), None)
        texto = f"<p><strong>{e(x['titulo'])}</strong> es el resultado más probable, con {x['p']:.0%}: {x['grado'].lower()}.</p>"
        if pasado:
            texto += f"<p>Cuando la app dio un porcentaje parecido en {x['liga']}, ocurrió el {pasado[3]:.0%} de las veces ({pasado[1]} partidos).</p>"
        lista = lambda v: "<ul>" + "".join(f"<li>{e(t)}</li>" for t in v) + "</ul>" if v else "<p>Nada destacado.</p>"
        texto += f"<h4>A favor de {e(x['equipo'])}</h4>{lista(x['favor'])}<h4>En contra</h4>{lista(x['contra'])}"
        if x["lesiones"]:
            texto += f"<h4>Lesiones que el porcentaje no tiene en cuenta</h4><p>{x['lesiones']}</p>"
        salida += ficha(f"{x['p']:.0%}", e(x["titulo"]), f"{e(j['visita'])} en casa de {e(j['local'])}<br>{x['liga']} · {cuando(j['fecha'])} · {x['grado']}",
                        texto, "caduca", f'data-t="{j["fecha"].isoformat()}"')
    return ("<p>Lo que concluye la app de cada partido y por qué, del más claro al más parejo.</p>"
            + (salida or "<p>No hay partidos próximos.</p>"))

def en_vivo(vivos):
    """Marcador de los partidos en juego cuando se actualizó la página."""
    filas = ""
    for x in sorted(vivos, key=lambda x: x["juego"]["fecha"]):
        j = x["juego"]
        linea = lambda lado, eq: (f"<tr><td>{e(eq)}</td><td><strong>{j['marc'][lado][0]}</strong></td>"
                                  f"<td>{' · '.join(f'{v:g}' for v in j['marc'][lado][1])}</td></tr>")
        antes = f"<p>Antes del partido: {e(x['antes'])}</p>" if x["antes"] else ""
        filas += (f'<article><small>{x["liga"]} · empezó {cuando(j["fecha"])}</small><table><tr><th>Equipo</th><th>Marcador</th>'
                  f"<th>Por período</th></tr>{linea('away', j['visita'])}{linea('home', j['local'])}</table>{antes}</article>")
    return ("<p>Marcador en el momento de la última actualización. El porcentaje es el de antes del partido y no cambia durante el juego.</p>"
            + (filas or "<p>No había partidos en juego en la última actualización.</p>"))

def dia(fecha):
    return fecha.astimezone(FARGO).date()

def prueba_combos(pruebas):
    """Cada día pasado, el combo con los partidos más probables: {partidos: (días, probabilidad media, cuántos salieron)}."""
    dias = defaultdict(list)
    for prueba in pruebas.values():
        for j, p, real in prueba:
            k = max(range(len(p)), key=p.__getitem__)
            dias[dia(j["fecha"])].append((p[k], k == real))
    salida = {}
    for n in range(2, MAXIMO + 1):
        v = [sorted(x, key=lambda y: -y[0])[:n] for x in dias.values() if len(x) >= n]
        if v:
            salida[n] = (len(v), sum(math.prod(p for p, _ in x) for x in v) / len(v), sum(all(ok for _, ok in x) for x in v) / len(v))
    return salida

def combos(partidos, pruebas):
    dias = defaultdict(list)
    for x in partidos:
        dias[dia(x["juego"]["fecha"])].append(x)
    texto = ("<p>Probabilidad de que se cumplan todos los resultados a la vez, con un máximo de tres partidos. "
             "Cada partido que añades baja el porcentaje.</p>")
    for d in sorted(dias):
        v, bloque = sorted(dias[d], key=lambda x: -x["p"]), ""
        for n in range(2, MAXIMO + 1):
            if len(v) < n:
                continue
            elegidos = v[:n]
            inicio = min(x["juego"]["fecha"] for x in elegidos)
            bloque += ficha(f"{math.prod(x['p'] for x in elegidos):.0%}", f"Los {n} más probables",
                            "<br>".join(f"{e(x['titulo'])} · {x['p']:.0%}" for x in elegidos),
                            "".join(f"<p><strong>{e(x['titulo'])}</strong><br>{e(x['juego']['visita'])} en casa de {e(x['juego']['local'])} · "
                                    f"{x['liga']} · {cuando(x['juego']['fecha'])}</p>" for x in elegidos), "caduca", f'data-t="{inicio.isoformat()}"')
        if bloque:
            texto += f"<h3>{d:%d/%m}</h3>{bloque}"
    hechos = prueba_combos(pruebas)
    if hechos:
        texto += ("<h3>¿Se cumplen?</h3><p>Lo que habría pasado cada día con los partidos más probables:</p>"
                  "<table><tr><th>Combo</th><th>La app decía</th><th>Ocurrió</th><th>Días</th></tr>" + "".join(
                      f"<tr><td>{n} partidos</td><td>{dicho:.0%}</td><td>{real:.0%}</td><td>{total}</td></tr>"
                      for n, (total, dicho, real) in hechos.items()) + "</table>")
    opciones = "".join(
        f'<label class="opcion caduca" data-t="{x["juego"]["fecha"].isoformat()}"><input type="checkbox" data-p="{x["p"]:.4f}">'
        f'<span>{e(x["titulo"])} · {x["p"]:.0%}<small>{e(x["juego"]["visita"])} en casa de {e(x["juego"]["local"])} · {cuando(x["juego"]["fecha"])}</small></span></label>'
        for x in sorted(partidos, key=lambda x: -x["p"]))
    if opciones:
        texto += f'<h3>Haz tu combo</h3><div><div id="opciones">{opciones}</div><p id="suma" role="status">Elige dos o tres partidos.</p></div>'
    return texto

def fichas(liga, juegos, partidos, lesiones, plantilla):
    """Ficha de cada equipo que juega en los próximos días: [(nombre, html)]."""
    fuerza, proximo, salida = equipos.fuerza(juegos), {}, []
    orden = sorted(fuerza, key=fuerza.get, reverse=True)
    for x in partidos:
        for eq in (x["juego"]["local"], x["juego"]["visita"]):
            proximo.setdefault(eq, x["juego"])
    for eq, sig in proximo.items():
        rival = sig["visita"] if sig["local"] == eq else sig["local"]
        cuerpo = f"<p>Próximo partido: {'recibe a' if sig['local'] == eq else 'visita a'} {e(rival)}, {cuando(sig['fecha'])}</p>"
        cuerpo += f"<h4>Forma</h4><p>{equipos.racha(juegos, eq)}; {promedio(juegos, eq, UNIDAD[liga])}</p><h4>Últimos 10 partidos</h4><p>"
        v = [j for j in juegos if j["fin"] and eq in (j["local"], j["visita"])][-10:]
        letra = {"G": "Ganó", "E": "Empató", "P": "Perdió"}
        for j in reversed(v):
            yo, otro = ("home", "away") if j["local"] == eq else ("away", "home")
            cuerpo += (f"{j['fecha']:%d/%m} · {letra[equipos.resultado(j, eq)]} {j['marc'][yo][0]}–{j['marc'][otro][0]} "
                       f"{'contra' if yo == 'home' else 'en casa de'} {e(j['visita'] if yo == 'home' else j['local'])}<br>")
        cuerpo += "</p>"
        if lesiones is not None:
            cuerpo += f"<h4>Lesiones</h4><p>{e(bajas(lesiones.get(eq, [])))}</p>"
        if plantilla.get(eq):
            cuerpo += f"<details class=\"dentro\"><summary>Plantilla ({len(plantilla[eq])})</summary><div><p>{'<br>'.join(map(e, plantilla[eq]))}</p></div></details>"
        puesto = f"{orden.index(eq) + 1}.º" if eq in fuerza else "–"
        nivel = f"{fuerza[eq]:+.1f} {UNIDAD[liga]} por partido frente a un equipo medio" if eq in fuerza else "sin datos suficientes"
        salida.append((orden.index(eq) if eq in fuerza else 999, ficha(puesto, e(eq), f"{liga} · {nivel}", cuerpo, "equipo")))
    return "".join(t for _, t in sorted(salida))

def aciertos(pruebas):
    """Últimos partidos jugados de cada deporte, con lo que decía la app y lo que pasó."""
    texto = ("<p>Los últimos partidos jugados. El porcentaje se calculó solo con partidos de meses anteriores "
             "y con lo que se sabía antes de cada uno; son cálculos hechos después, no avisos publicados ese día.</p>")
    for liga, prueba in pruebas.items():
        if not prueba:
            continue
        bien, filas = 0, ""
        for j, p, real in reversed(prueba[-20:]):
            k, nombres = max(range(len(p)), key=p.__getitem__), [j["local"], "Empate", j["visita"]] if len(p) == 3 else [j["local"], j["visita"]]
            bien += k == real
            filas += (f"<tr><td>{'✅' if k == real else '❌'}</td><td>{'' if nombres[k] == 'Empate' else 'Gana '}{e(nombres[k])} · {p[k]:.0%}"
                      f"<small>{j['fecha'].astimezone(FARGO):%d/%m/%y} · {e(j['local'])} {j['marc']['home'][0]} – {j['marc']['away'][0]} {e(j['visita'])}</small></td></tr>")
        n = len(prueba[-20:])
        texto += f"<h3>{liga}</h3><p><strong>{bien} de {n}</strong> en los últimos {n}.</p><details class=\"dentro\"><summary>Ver los {n} partidos</summary><div><table>{filas}</table></div></details>"
    return texto

def calidad(medidas):
    texto = ("<p>Comprueba si los porcentajes son de fiar. Cada mes se calculó usando solo los partidos anteriores. "
             "Cuanto más se parecen las dos primeras columnas, mejor.</p>")
    for liga, m in medidas.items():
        if not m:
            texto += f"<h3>{liga}</h3><p>Todavía no hay partidos suficientes para comprobarlo.</p>"
            continue
        filas = "".join(f"<tr><td>{dicho:.0%}</td><td>{real:.0%}</td><td>{n}</td></tr>" for _, n, dicho, real in m["franjas"] if n >= 20)
        nota = " En fútbol hay tres resultados posibles, así que acertar es más difícil." if liga == "Fútbol" else ""
        total = f"{m['n']:,}".replace(",", ".")
        texto += (f"<h3>{liga}</h3><p>Acertó el resultado en <strong>{m['acierto']:.0%}</strong> de {total} partidos desde "
                  f"{m['desde']:%d/%m/%Y}.{nota}</p><table><tr><th>La app decía</th><th>Ocurrió</th><th>Partidos</th></tr>{filas}</table>")
    return texto

def en_juego(j, ahora):
    return not j["fin"] and not j["pre"] and ahora - timedelta(hours=6) < j["fecha"] <= ahora
