"""Calculadora de combos: compara lo que Kalshi ofrece por un combo con lo que vale según sus partidos.

Kalshi calcula el precio de un combo en el momento en que alguien lo pide desde su cuenta, así que la app no puede
leerlo: la persona escribe lo que paga y lo que cobraría. Todo se calcula en su navegador y no se envía a ningún sitio."""
import json
from datetime import timezone
from zoneinfo import ZoneInfo

FARGO = ZoneInfo("America/Chicago")
MAXIMO = 3   # partidos por combo

def opciones(filas, final):
    """[(partido, [[resultado, prob. de la app, prob. de Kalshi]])] de quién gana o empata, del partido más probable al menos."""
    juegos = {}
    for f in filas:
        if f["tipo"] in ("Partido · GAME", "GAME", "Empate") and "→ SÍ:" in f["pick"]:
            nombre = "Empate" if f["tipo"] == "Empate" else "Gana " + f["pick"].split("SÍ: ")[-1]
            juegos.setdefault((f["fecha"], f["partido"], f["liga"]), {})[nombre] = [round(final(f), 4), round(f["mid"], 4)]
    salida = []
    for (fecha, partido, liga), res in sorted(juegos.items(), key=lambda kv: (-max(p[0] for p in kv[1].values()), kv[0][0].astimezone(timezone.utc), kv[0][1])):
        titulo = f"{partido} · {liga} · {fecha.astimezone(FARGO).strftime('%d/%m %H:%M')}"
        salida.append((titulo, [[n, *p] for n, p in sorted(res.items(), key=lambda kv: -kv[1][0])]))
    return salida

ESTILO = ("<style>#calc select{box-sizing:border-box;width:100%;font-size:17px;padding:12px;margin:6px 0;border-radius:14px;"
          "border:1px solid #1f4a2c;background:#0e1611;color:#eef6f0}#calc label{display:block;margin:12px 0}</style>")

def calculadora(filas, final):
    juegos = opciones(filas, final)
    if len(juegos) < 2:
        return ""
    datos = json.dumps(juegos, ensure_ascii=False).replace("<", "\\u003c")
    return (ESTILO + '<details id="calc"><summary>Compara tu combo con el precio de Kalshi</summary>'
            f"<p>Elige 2 o {MAXIMO} partidos. Prepara el mismo combo en Kalshi, sin comprarlo, y copia aquí lo que pagarías y lo que cobrarías.</p>"
            '<div id="calcpartidos"></div>'
            '<label>Total que pagas, con comisión ($)<input id="calcpaga" type="number" inputmode="decimal" min="0" step="any"></label>'
            '<label>Total que cobras si aciertas ($)<input id="calccobra" type="number" inputmode="decimal" min="0" step="any"></label>'
            '<div id="calcres" aria-live="polite"></div>'
            "<p><small>Solo quién gana o empata, antes del partido. Lo que escribes no sale de tu dispositivo. Los precios de los partidos son los de la última "
            "actualización. El cálculo supone que un partido no influye en otro.</small></p></details>"
            + GUION.replace("__DATOS__", datos).replace("__MAXIMO__", str(MAXIMO)))

GUION = """<script>
(()=>{const JUEGOS=__DATOS__, MAXIMO=__MAXIMO__, $=id=>document.getElementById(id), caja=$('calcpartidos'), res=$('calcres');
const pct=x=>(100*x).toFixed(x<.1?1:0)+'%', usd=x=>'$'+x.toFixed(2);
const base=document.createElement('select'); base.add(new Option('Elige un resultado',''));
JUEGOS.forEach(([titulo,lista],i)=>{const g=document.createElement('optgroup'); g.label=titulo;
 lista.forEach(([n,app],k)=>g.append(new Option(`${n} (${pct(app)})`,i+'-'+k))); base.append(g)});
function otro(){const s=base.cloneNode(true); s.setAttribute('aria-label','Partido '+(caja.children.length+1)); s.onchange=calcular; caja.append(s)}
const linea=(quien,p,paga,cobra)=>{const d=100*(p*cobra/paga-1);
 return `<br>Según ${quien} pasa el ${pct(p)}: por cada $100, de media ${d<0?'pierdes':'ganas'} ${usd(Math.abs(d))}`};
function calcular(){
 const sel=[...caja.children];
 if(sel.every(s=>s.value)&&sel.length<MAXIMO) otro();
 const el=sel.filter(s=>s.value).map(s=>s.value.split('-').map(Number));
 if(el.length<2){res.innerHTML='';return}
 if(new Set(el.map(e=>e[0])).size<el.length){res.innerHTML='<p>Hay dos resultados del mismo partido. Elige partidos distintos.</p>';return}
 const prod=k=>el.reduce((a,[i,j])=>a*JUEGOS[i][1][j][k],1), app=prod(1), kal=prod(2);
 const paga=parseFloat($('calcpaga').value), cobra=parseFloat($('calccobra').value);
 let t=`<li><b>${pct(app)}</b>Pasan los ${el.length}<small>App ${pct(app)} · precios de Kalshi ${pct(kal)}`;
 if(!(paga>0&&cobra>0)) t+=`<br>Para que salga a cuenta, por cada $100 deberías cobrar al menos ${usd(100/Math.min(app,kal))}`;
 else if(cobra<=paga) t+='<br>Lo que cobras debe ser más que lo que pagas. Revisa los números.';
 else{const hace=paga/cobra;
  t+=`<br>Tendría que pasar el ${pct(hace)} para no perder dinero`+linea('la app',app,paga,cobra)+linea('los precios de Kalshi',kal,paga,cobra)
   +'<br><strong>'+(hace>Math.max(app,kal)?'Caro: pagas más de lo que vale.':hace>Math.min(app,kal)?'Dudoso: la app y Kalshi no coinciden.'
   :'Parece barato, pero la app no ha demostrado ventaja. Revisa que sea el mismo combo y que nada haya cambiado.')+'</strong>'}
 res.innerHTML=`<ul>${t}</small></li></ul>`}
otro(); otro(); $('calcpaga').oninput=$('calccobra').oninput=calcular;
})();
</script>"""
