"""Los mismos datos de la página, en un archivo que lee la app de iPhone y iPad (ver ios/)."""
import json
from datetime import timezone
import equipos
from publica import modelo, pestanas
from publica.pestanas import UNIDAD, bajas, promedio

VERSION = 1   # súbelo si cambia la forma del archivo de manera que una app antigua no lo entienda

def hora(f):
    return f.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

def resultado(j):
    return dict(fecha=hora(j["fecha"]), local=j["local"], visita=j["visita"],
                puntosLocal=j["marc"]["home"][0], puntosVisita=j["marc"]["away"][0])

def clave(liga, j):
    return f"{liga}|{hora(j['fecha'])}|{j['visita']}|{j['local']}"

def _partido(x, medida, lesiones_de):
    j = x["juego"]
    parecido = next((f for f in (medida or {}).get("franjas", []) if f[0] == min(int(x["p"] * 10), 9) and f[1] >= 20), None)
    return dict(
        id=clave(x["liga"], j), liga=x["liga"], torneo=j["torneo"], fecha=hora(j["fecha"]), local=j["local"], visita=j["visita"],
        titulo=x["titulo"], probabilidad=round(x["p"], 4), grado=x["grado"], equipo=x["equipo"],
        resultados=[dict(nombre=n if n == "Empate" else "Gana " + n, probabilidad=round(p, 4)) for n, p in x["resultados"]],
        tresGoles=None if x["goles"] is None else round(x["goles"], 4),
        marcador=None if not x["marcador"] else dict(local=round(x["marcador"][0]), visita=round(x["marcador"][1])),
        favor=x["favor"], contra=x["contra"], duelos=[resultado(d) for d in reversed(x["duelos"])],
        equipos=[lesiones_de[(x["liga"], eq)] for eq in (j["local"], j["visita"])],
        parecidos=None if not parecido else dict(ocurrio=round(parecido[3], 4), partidos=parecido[1]))

def fichas(liga, juegos, partidos, lesiones, plantilla):
    fuerza, proximo, salida = equipos.fuerza(juegos), {}, []
    orden = sorted(fuerza, key=fuerza.get, reverse=True)
    for x in partidos:
        for eq in (x["juego"]["local"], x["juego"]["visita"]):
            proximo.setdefault(eq, x["juego"])
    for eq, sig in proximo.items():
        v = [j for j in juegos if j["fin"] and eq in (j["local"], j["visita"])][-10:]
        salida.append(dict(
            id=f"{liga}|{eq}", nombre=eq, liga=liga, puesto=orden.index(eq) + 1 if eq in fuerza else None,
            fuerza=round(fuerza[eq], 1) if eq in fuerza else None, unidad=UNIDAD[liga], proximo=clave(liga, sig),
            forma=f"{equipos.racha(juegos, eq)}; {promedio(juegos, eq, UNIDAD[liga])}",
            ultimos=[dict(resultado(j), signo=equipos.resultado(j, eq)) for j in reversed(v)],
            lesiones=None if lesiones is None else bajas(lesiones.get(eq, [])), plantilla=plantilla.get(eq, [])))
    return sorted(salida, key=lambda x: x["puesto"] or 999)

def exportar(partidos, vivos, pruebas, equipos_, ahora):
    medidas = {liga: modelo.medir(prueba) for liga, prueba in pruebas.items()}
    resumen = {(x["liga"], x["nombre"]): dict(nombre=x["nombre"], forma=x["forma"], lesiones=x["lesiones"]) for x in equipos_}
    def anterior(j, p, real):
        k = max(range(len(p)), key=p.__getitem__)
        nombres = [j["local"], "Empate", j["visita"]] if len(p) == 3 else [j["local"], j["visita"]]
        return dict(resultado(j), acerto=k == real, titulo=nombres[k] if nombres[k] == "Empate" else "Gana " + nombres[k],
                    probabilidad=round(p[k], 4))
    return json.dumps(dict(
        version=VERSION, generado=hora(ahora),
        partidos=[_partido(x, medidas[x["liga"]], resumen) for x in sorted(partidos, key=lambda x: x["fecha"])],
        vivos=[dict(resultado(x["juego"]), id=clave(x["liga"], x["juego"]), liga=x["liga"], antes=x["antes"],
                    periodosLocal=x["juego"]["marc"]["home"][1], periodosVisita=x["juego"]["marc"]["away"][1]) for x in vivos],
        equipos=equipos_,
        aciertos=[dict(liga=liga, partidos=[anterior(*x) for x in reversed(prueba[-20:])]) for liga, prueba in pruebas.items() if prueba],
        calidad=[dict(liga=liga, acierto=round(m["acierto"], 4), partidos=m["n"], desde=hora(m["desde"]),
                      franjas=[dict(dicho=round(d, 4), ocurrio=round(r, 4), partidos=n) for _, n, d, r in m["franjas"] if n >= 20])
                 for liga, m in medidas.items() if m],
        combos=[dict(partidos=n, dias=dias, dicho=round(d, 4), ocurrio=round(r, 4))
                for n, (dias, d, r) in pestanas.prueba_combos(pruebas).items()]), ensure_ascii=False, separators=(",", ":"))
