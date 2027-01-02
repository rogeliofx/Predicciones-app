"""Pestañas Valor y Mayor ganancia, sin precios de ningún mercado. Para quitarlas: ACTIVAS = False."""
import html
from publica.pestanas import cuando, ficha

ACTIVAS = True
MENOS, MAS = .15, .45   # probabilidad de los resultados de Mayor ganancia
e = html.escape

AVISO = ("<p class=\"privada\">La app no ha demostrado que acierte más que los precios de otros sitios. "
         "Puedes perder todo lo que pongas. No es una recomendación.</p>")

def resultados(partidos):
    """Todos los resultados posibles de cada partido: (partido, nombre, probabilidad)."""
    return [(x, n if n == "Empate" else "Gana " + n, p) for x in partidos for n, p in x["resultados"]]

def valor(partidos):
    opciones = ""
    for x in sorted(partidos, key=lambda x: x["fecha"]):
        j = x["juego"]
        opciones += f'<optgroup label="{e(j["visita"])} en casa de {e(j["local"])} · {x["liga"]}" data-t="{j["fecha"].isoformat()}">' + "".join(
            f'<option value="{p:.4f}">{e(n)}</option>' for _, n, p in resultados([x])) + "</optgroup>"
    if not opciones:
        return "<p>No hay partidos próximos.</p>"
    return ("<p>Escribe el precio que ves en otro sitio y compáralo con el porcentaje de la app. La app no busca ni conoce precios.</p>" + AVISO
            + f'<label class="campo">Resultado<select id="v-res"><option value="">Elige un resultado</option>{opciones}</select></label>'
            '<label class="campo">Precio, en centavos por cada $1 que se cobra si ocurre<input id="v-precio" type="number" inputmode="decimal" '
            'min="1" max="99" step="0.1" placeholder="Por ejemplo, 54"></label><div id="v-sale" role="status"></div>')

def mayor(partidos):
    v = sorted((r for r in resultados(partidos) if MENOS <= r[2] <= MAS), key=lambda r: r[2])[:20]
    salida = ""
    for x, n, p in v:
        j = x["juego"]
        cuerpo = (f"<p>Si el porcentaje es correcto, falla unas <strong>{round(100 * (1 - p))} de cada 100 veces</strong>, y entonces pierdes los $100.</p>"
                  f"<p>Un pago justo sería recibir ${100 / p:.0f} por cada $100: tus $100 más ${100 * (1 / p - 1):.0f}. Con ese pago, a la larga "
                  "ni ganas ni pierdes. Si te ofrecen menos, a la larga pierdes.</p>")
        salida += ficha(f"${100 * (1 / p - 1):.0f}", e(n), f"<strong class=\"riesgo\">Falla el {1 - p:.0%} de las veces</strong><br>"
                        f"{e(j['visita'])} en casa de {e(j['local'])}<br>{x['liga']} · {cuando(j['fecha'])}", cuerpo, "caduca", f'data-t="{j["fecha"].isoformat()}"')
    return ("<p>Resultados poco probables. El número grande es la ganancia que sería justa por cada $100, calculada solo con el porcentaje "
            "de la app. No es un precio real: lo que te ofrezcan en otro sitio puede ser menos.</p><p><strong>Más ganancia significa más riesgo.</strong></p>"
            + AVISO + (salida or "<p>No hay partidos próximos.</p>"))

def secciones(partidos):
    return [("valor", "Valor", valor(partidos)), ("ganancia", "Mayor ganancia", mayor(partidos))] if ACTIVAS else []
