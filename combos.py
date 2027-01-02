"""Calculadora: dónde paga mejor un resultado o un combo (Kalshi, Polymarket EE. UU. o FanDuel) y si vale lo que cuesta.

El precio de un combo solo se ve al pedirlo desde la cuenta, y FanDuel no publica los suyos: la persona escribe lo que
cobraría en cada sitio. Lo que deje vacío en Kalshi y Polymarket se estima con sus precios. Todo se calcula en su navegador y no se envía a ningún sitio."""
import json
from combos_dia import RECARGO
from datetime import timezone
from zoneinfo import ZoneInfo

FARGO = ZoneInfo("America/Chicago")
MAXIMO = 3   # partidos por combo

def opciones(filas, final):
    """[(partido, [[resultado, prob. de la app, prob. de Kalshi, precio en Kalshi, precio en Polymarket, su comisión]])] de quién gana o empata, del partido más probable al menos."""
    juegos = {}
    for f in filas:
        if f["tipo"] in ("Partido · GAME", "GAME", "Empate") and "→ SÍ:" in f["pick"]:
            nombre = "Empate" if f["tipo"] == "Empate" else "Gana " + f["pick"].split("SÍ: ")[-1]
            juegos.setdefault((f["fecha"], f["partido"], f["liga"]), {})[nombre] = [
                round(final(f), 4), round(f["mid"], 4), f["precio"], *([f["poly"]["precio"], f["poly"]["tasa"]] if f.get("poly") else [None, None])]
    salida = []
    for (fecha, partido, liga), res in sorted(juegos.items(), key=lambda kv: (-max(p[0] for p in kv[1].values()), kv[0][0].astimezone(timezone.utc), kv[0][1])):
        titulo = f"{partido} · {liga} · {fecha.astimezone(FARGO).strftime('%d/%m %H:%M')}"
        salida.append((titulo, [[n, *p] for n, p in sorted(res.items(), key=lambda kv: -kv[1][0])]))
    return salida

ESTILO = ("<style>#calc select{box-sizing:border-box;width:100%;font-size:17px;padding:12px;margin:6px 0;border-radius:14px;"
          "border:1px solid #1f4a2c;background:#0e1611;color:#eef6f0}#calc label{display:block;margin:12px 0}</style>")

def calculadora(filas, final):
    juegos = opciones(filas, final)
    if not juegos:
        return ""
    datos = json.dumps(juegos, ensure_ascii=False).replace("<", "\\u003c")
    campo = lambda sitio: (f'<label>{sitio}: total que cobras si aciertas ($)<input id="calc{sitio.lower()}" type="number" '
                           'inputmode="decimal" min="0" step="any"></label>')
    return (ESTILO + '<details id="calc"><summary>Compara Kalshi, Polymarket y FanDuel</summary>'
            f"<p>Elige un resultado, o un combo de 2 o {MAXIMO} partidos. Prepara lo mismo en cada sitio, sin comprarlo, y copia lo que cobrarías.</p>"
            '<div id="calcpartidos"></div>'
            '<label>Total que pagas en cada sitio, con comisión ($)<input id="calcpaga" type="number" inputmode="decimal" min="0" step="any" value="100"></label>'
            + "".join(map(campo, SITIOS)) +
            '<div id="calcres" aria-live="polite"></div>'
            "<p><small>Solo quién gana o empata, antes del partido. Lo que escribes no sale de tu dispositivo. Si dejas vacío Kalshi o Polymarket, se estima "
            f"con los precios de la última actualización (en combos, con un {RECARGO:.0%} de recargo). FanDuel no publica sus precios: escríbelo tú. "
            "El cálculo supone que un partido no influye en otro.</small></p></details>"
            + GUION.replace("__DATOS__", datos).replace("__MAXIMO__", str(MAXIMO)).replace("__RECARGO__", str(RECARGO)))

SITIOS = ("Kalshi", "Polymarket", "FanDuel")

GUION = """<script>
(()=>{const JUEGOS=__DATOS__, MAXIMO=__MAXIMO__, RECARGO=__RECARGO__, $=id=>document.getElementById(id), caja=$('calcpartidos'), res=$('calcres');
const SITIOS=['Kalshi','Polymarket','FanDuel'];
const pct=x=>(100*x).toFixed(x<.1?1:0)+'%', usd=x=>'$'+x.toFixed(2);
const base=document.createElement('select'); base.add(new Option('Elige un resultado',''));
JUEGOS.forEach(([titulo,lista],i)=>{const g=document.createElement('optgroup'); g.label=titulo;
 lista.forEach(([n,app],k)=>g.append(new Option(`${n} (${pct(app)})`,i+'-'+k))); base.append(g)});
function otro(){const s=base.cloneNode(true); s.setAttribute('aria-label','Partido '+(caja.children.length+1)); s.onchange=calcular; caja.append(s)}
const linea=(quien,p,paga,cobra)=>{const d=100*(p*cobra/paga-1);
 return `<br>Según ${quien} pasa el ${pct(p)}: por cada $100, de media ${d<0?'pierdes':'ganas'} ${usd(Math.abs(d))}`};
// costo estimado de cobrar $1, con las mismas comisiones que usa la app
const costo={Kalshi:(p,t)=>p+.07*p*(1-p), Polymarket:(p,t,solo)=>solo?p+t*p*(1-p):p+p*(t*(1-p)+.06*(1-p)**4)+.6*p**9*(1-p)};
function estimar(sitio,filas){
 const c={Kalshi:3,Polymarket:4}[sitio], solo=filas.length===1;
 if(!c||filas.some(f=>f[c]===null)) return null;
 const p=Math.min(filas.reduce((a,f)=>a*f[c],1)*(solo?1:1+RECARGO),.99);
 return costo[sitio](p,Math.max(...filas.map(f=>f[5]??0)),solo)}
function calcular(){
 const sel=[...caja.children];
 if(sel.every(s=>s.value)&&sel.length<MAXIMO) otro();
 const el=sel.filter(s=>s.value).map(s=>s.value.split('-').map(Number));
 if(!el.length){res.innerHTML='';return}
 if(new Set(el.map(e=>e[0])).size<el.length){res.innerHTML='<p>Hay dos resultados del mismo partido. Elige partidos distintos.</p>';return}
 const filas=el.map(([i,j])=>JUEGOS[i][1][j]), prod=k=>filas.reduce((a,f)=>a*f[k],1), app=prod(1), kal=prod(2), paga=parseFloat($('calcpaga').value);
 let t=`<li><b>${pct(app)}</b>${el.length>1?'Pasan los '+el.length:'Pasa'}<small>App ${pct(app)} · precios de Kalshi ${pct(kal)}`;
 if(!(paga>0)) t+='<br>Escribe cuánto pagas.';
 else{
  const v=SITIOS.map(s=>{const x=parseFloat($('calc'+s.toLowerCase()).value), c=estimar(s,filas);
   return x>0?{s,cobra:x,real:true}:c?{s,cobra:paga/c}:{s}});
  const con=v.filter(x=>x.cobra).sort((a,b)=>b.cobra-a.cobra), mejor=con[0];
  t+=`<br>Por ${usd(paga)} cobrarías, si aciertas:`+con.map((x,i)=>`<br>${i?'':'<strong>'}${x.s} ${usd(x.cobra)}${i?'':' ← el mejor</strong>'}${x.real?'':' (estimado)'}`).join('');
  v.filter(x=>!x.cobra).forEach(x=>t+=x.s==='FanDuel'?`<br>FanDuel: solo es mejor si te da más de ${usd(mejor.cobra)}`:`<br>${x.s}: sin precio`);
  const cobra=mejor.cobra;
  if(cobra<=paga) t+='<br>Lo que cobras debe ser más que lo que pagas. Revisa los números.';
  else{const hace=paga/cobra;
   t+=`<br><br>En ${mejor.s} tendría que pasar el ${pct(hace)} para no perder dinero`+linea('la app',app,paga,cobra)+linea('los precios de Kalshi',kal,paga,cobra)
    +'<br><strong>'+(hace>Math.max(app,kal)?'Caro: aun en el mejor sitio pagas más de lo que vale.':hace>Math.min(app,kal)?'Dudoso: la app y Kalshi no coinciden.'
    :'Parece barato, pero la app no ha demostrado ventaja. Revisa que sea lo mismo y que nada haya cambiado.')+'</strong>'}}
 res.innerHTML=`<ul>${t}</small></li></ul>`}
otro(); ['paga',...SITIOS].forEach(s=>$('calc'+s.toLowerCase()).oninput=calcular);
})();
</script>"""
