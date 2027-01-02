"""Pestaña En vivo: el iPad consulta ESPN directamente cada 30 segundos."""
import json

SECCION = ('<section id="vivo"><h2>Partidos en vivo</h2><p id="vivoestado">Cargando…</p><ul id="vivolista"></ul>'
           '<p>Marcador y estadísticas de ESPN; pueden llevar algo de retraso. El porcentaje de la app es el de ANTES '
           'del partido y no cambia durante el juego. Para el precio en vivo mira Kalshi.</p></section>')

GUION = """<script>
(()=>{const LIGAS=__LIGAS__, PREVIO=__PREVIO__;
const caja=document.getElementById('vivolista'), estado=document.getElementById('vivoestado'), sec=document.getElementById('vivo');
const esc=t=>String(t??'').replace(/[&<>"']/g,c=>'&#'+c.charCodeAt(0)+';');
const DATOS={possessionPct:'Posesión %',totalShots:'Tiros',shotsOnTarget:'Tiros a puerta',wonCorners:'Córners',foulsCommitted:'Faltas',
 fieldGoalPct:'Tiros de campo %',threePointFieldGoalPct:'Triples %',rebounds:'Rebotes',assists:'Asistencias',hits:'Hits',errors:'Errores'};
let ocupado=false, ultima=0; const memo={};   // por liga: cuándo toca volver a pedirla y qué hay en vivo
function tarjeta(liga,ev){
 const c=ev.competitions[0], L={}; c.competitors.forEach(x=>L[x.homeAway]=x);
 const a=L.away, h=L.home, st=ev.status||c.status, s=c.situation||{};
 const nombre=x=>x.team?.displayName||'?';
 const fila=x=>(x.team?.logo?`<img src="${esc(x.team.logo)}" alt="">`:'')+`${esc(nombre(x))} <b>${esc(x.score)}</b>`;
 let extra='';
 const per=x=>(x.linescores||[]).map(l=>l.displayValue??l.value).join(' · ');
 if(per(h)) extra+=`<br>Por período — ${esc(nombre(a))}: ${esc(per(a))} | ${esc(nombre(h))}: ${esc(per(h))}`;
 for(const [k,t] of Object.entries(DATOS)){
  const v=x=>(x.statistics||[]).find(y=>y.name===k)?.displayValue;
  if(v(a)!==undefined&&v(h)!==undefined) extra+=`<br>${t}: ${esc(v(a))} – ${esc(v(h))}`;}
 if(s.downDistanceText) extra+=`<br>${esc(s.downDistanceText)}`;
 if(s.outs!==undefined) extra+=`<br>Outs: ${esc(s.outs)} · bases: ${[s.onFirst&&'1ª',s.onSecond&&'2ª',s.onThird&&'3ª'].filter(Boolean).join(', ')||'vacías'}`;
 if(s.lastPlay?.text) extra+=`<br>Última jugada: ${esc(s.lastPlay.text)}`;
 const p=PREVIO[nombre(a)+' @ '+nombre(h)];
 if(p) extra+=`<br><strong>Antes del partido:</strong> ${esc(p)}`;
 return `<li>${fila(a)}<br>${fila(h)}<small>${esc(liga)} · ${esc(st.type?.shortDetail)}${extra}</small></li>`;
}
async function actualizar(){
 if(ocupado||sec.hidden||document.hidden||Date.now()-ultima<30000) return;
 ocupado=true;
 const res=await Promise.allSettled(LIGAS.map(async ([nombre,ruta])=>{
  const m=memo[ruta]; if(m&&Date.now()<m.toca) return m.vivos;
  const r=await fetch(`https://site.api.espn.com/apis/site/v2/sports/${ruta}/scoreboard`,{cache:'no-store'});
  if(!r.ok) throw new Error(r.status);
  const evs=(await r.json()).events||[], vivos=evs.filter(e=>e.status?.type?.state==='in').map(e=>tarjeta(nombre,e));
  // sin partidos en juego ni a punto de empezar, basta con mirar esa liga cada 5 minutos
  const cerca=vivos.length||evs.some(e=>e.status?.type?.state==='pre'&&new Date(e.date)-Date.now()<360000);
  memo[ruta]={vivos,toca:Date.now()+(cerca?0:300000)}; return vivos;}));
 const buenas=res.filter(x=>x.status==='fulfilled'), lista=buenas.flatMap(x=>x.value);
 ultima=Date.now(); ocupado=false;
 if(!buenas.length){estado.textContent='No se pudo conectar con ESPN. Reintentando…';return}
 caja.innerHTML=lista.join('')||'<li>No hay partidos en vivo ahora.</li>';
 estado.textContent=`${lista.length} en vivo · actualizado ${new Date().toLocaleTimeString('es-US',{timeZone:'America/Chicago'})} (Fargo)`
  +(buenas.length<res.length?` · ${res.length-buenas.length} ligas sin respuesta`:'');
}
setInterval(actualizar,5000); document.addEventListener('visibilitychange',actualizar);
document.querySelector('button[data-s="vivo"]').addEventListener('click',actualizar); actualizar();
})();
</script>"""

def guion(ligas, previo):
    """ligas: [(nombre, ruta de ESPN)]. previo: {"visita @ local": texto}."""
    seguro = lambda x: json.dumps(x, ensure_ascii=False).replace("<", "\\u003c")
    return GUION.replace("__LIGAS__", seguro(ligas)).replace("__PREVIO__", seguro(previo))
