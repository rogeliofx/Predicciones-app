"""La página se pone al día sola, también añadida a la pantalla de inicio del iPhone o iPad.

Pregunta por docs/version.json (muy pequeño) al abrir, al volver a la app y cada minuto. Solo si hay datos nuevos
recarga, y deja todo como estaba: pestaña, búsqueda, partidos abiertos, calculadora y posición en la pantalla."""
import json

RUTA = "docs/version.json"

def guion(version):
    return GUION.replace("__VERSION__", json.dumps(version))

GUION = """<script>
(()=>{const VERSION=__VERSION__, CLAVE='proedge-estado', INTENTO='proedge-intento', CAMPOS=['paga','kalshi','polymarket','fanduel'], todos=(s,x=document)=>[...x.querySelectorAll(s)];
const leer=k=>{try{return JSON.parse(sessionStorage.getItem(k))}catch(e){return null}};
const escribir=(k,v)=>{try{sessionStorage.setItem(k,JSON.stringify(v));return true}catch(e){return false}};
// nombre fijo de cada desplegable, aunque cambien su orden o su porcentaje
const llave=d=>[d.closest('section')?.id,d.parentElement.closest('details')?llave(d.parentElement.closest('details')):'',
 d.dataset.k||(d.dataset.clave===undefined&&d.dataset.pieza)||d.querySelector('summary').textContent.replace(/\\d+/g,'').trim()].join('|');
const visible=d=>d.getClientRects().length>0;
const eleccion=s=>{const o=s.selectedOptions[0];return s.value?[o.parentElement.label,o.text.replace(/ \\([^(]*\\)$/,'')]:null};
function guardar(){
 const abiertos=todos('details[open]'), ancla=abiertos.filter(d=>visible(d)&&d.getBoundingClientRect().top<innerHeight).pop();
 return escribir(CLAVE,{pestana:location.hash.slice(1)||'estudio',q:q.value,y:scrollY,
  abiertos:abiertos.map(d=>[llave(d),d.querySelectorAll(':scope>div>ul>li').length]),
  ancla:ancla&&[llave(ancla),ancla.getBoundingClientRect().top],
  calc:todos('#calcpartidos select').map(eleccion).filter(Boolean),...Object.fromEntries(CAMPOS.map(k=>[k,document.getElementById('calc'+k)?.value]))});
}
async function restaurar(){
 const e=leer(CLAVE); if(!e)return; sessionStorage.removeItem(CLAVE);
 if(e.q){q.value=e.q;buscar()} else ver(e.pestana);
 for(const c of e.calc||[]){
  const s=todos('#calcpartidos select').find(x=>!x.value), o=s&&[...s.options].find(o=>o.value&&o.parentElement.label===c[0]&&o.text.replace(/ \\([^(]*\\)$/,'')===c[1]);
  if(o){s.value=o.value;s.onchange()}}
 for(const k of CAMPOS){const i=document.getElementById('calc'+k); if(i&&e[k]){i.value=e[k];i.oninput()}}
 if(e.q) todos('details[open]').forEach(d=>d.open=false);
 let tocado=false; const toca=()=>tocado=true; ['touchstart','wheel','keydown'].forEach(t=>addEventListener(t,toca,{once:true,passive:true}));
 const buscarLlave=k=>todos('details').find(d=>llave(d)===k);
 const colocar=()=>{if(tocado)return; const a=e.ancla&&buscarLlave(e.ancla[0]); scrollTo(0,a&&visible(a)?scrollY+a.getBoundingClientRect().top-e.ancla[1]:e.y)};
 colocar();
 for(const [k,n] of e.abiertos){
  const d=buscarLlave(k); if(!d)continue; d.open=true;
  if(d.dataset.pieza){await abrir(d); const mas=d.querySelector(':scope>div>.mas');
   while(mas&&!mas.hidden&&d.querySelectorAll(':scope>div>ul>li').length<n)mas.click()}}
 colocar();
}
let toque=0, tecla=0, mirando=false;
['touchstart','touchmove','scroll','wheel','click'].forEach(t=>addEventListener(t,()=>toque=Date.now(),{passive:true,capture:true}));
['input','keydown','change'].forEach(t=>addEventListener(t,()=>tecla=Date.now(),true));
// no interrumpe a quien está escribiendo, eligiendo o moviendo la pantalla: lo intenta un poco después
const quieto=()=>Date.now()-toque>5000&&Date.now()-tecla>20000&&document.activeElement?.tagName!=='SELECT';
async function revisar(alVolver){
 if(mirando||document.hidden||document.documentElement.classList.contains('cerrada'))return; mirando=true;
 try{const r=await fetch('version.json?t='+Date.now(),{cache:'no-store'}); if(!r.ok)return;
  const {v}=await r.json(), i=leer(INTENTO);
  if(!v||Number(v)<=Number(VERSION)||(i&&i.v===v&&Date.now()-i.t<120000))return;   // si aún llega la copia vieja, espera 2 minutos
  if(!(alVolver===true&&Date.now()-tecla>20000)&&!quieto()){setTimeout(revisar,6000);return}
  if(escribir(INTENTO,{v,t:Date.now()})&&guardar())location.replace(location.pathname+'?t='+v+location.hash);
 }catch(e){}finally{mirando=false}   // sin conexión se queda lo que ya se ve
}
window.revisarVersion=revisar;
const volver=()=>{if(!document.hidden)revisar(true)};
document.addEventListener('visibilitychange',volver); addEventListener('pageshow',volver); addEventListener('online',volver);
setInterval(revisar,60000); restaurar().finally(volver);
})();
</script>"""
