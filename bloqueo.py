"""Bloqueo opcional con Face ID (WebAuthn), apagado de fábrica y distinto en cada dispositivo.

Tapa la app en ese iPhone o iPad, pero no protege los datos: la página es pública para quien tenga el enlace.
iOS no deja usar «Requerir Face ID» con webs añadidas a la pantalla de inicio. Si la clave guardada se borra, se crea
otra desde la misma pantalla, y eso también pide Face ID o el código del dispositivo."""

# va en la cabecera, para que no se vea el contenido ni un instante
CABECERA = """<style>html.cerrada body>*{visibility:hidden!important}html.cerrada body>#cerradura{visibility:visible!important}
#cerradura{display:none;position:fixed;inset:0;z-index:9;background:#050805;text-align:center;padding:25vh 24px 0;box-sizing:border-box}
html.cerrada{overflow:hidden}html.cerrada #cerradura{display:block}#cerradura img{width:84px;height:84px;border-radius:20px;padding:0;margin:0;background:none}</style>
<script>try{if(localStorage.getItem('proedge-faceid')&&window.PublicKeyCredential){const a=sessionStorage.getItem('proedge-abierto');
if(a===null||(a!=='0'&&Date.now()-a>60000))document.documentElement.classList.add('cerrada')}}catch(e){}</script>"""

# escrito en la propia página, encima del menú: así se ve aunque algo falle después
BOTON = ('<div id="face"><button id="botonface">🔓 Abrir con Face ID · Activar</button><p id="avisoface" role="status" hidden></p>'
         '<small id="notaface">Solo oculta la app en este dispositivo. La página sigue siendo pública para quien tenga el enlace.</small></div>')

GUION = """<script>
(()=>{const CLAVE='proedge-faceid', ABIERTO='proedge-abierto', raiz=document.documentElement;
const [boton,aviso,nota]=['botonface','avisoface','notaface'].map(i=>document.getElementById(i));
if(!window.PublicKeyCredential||!navigator.credentials){
 boton.onclick=()=>{aviso.textContent='Este navegador no permite usar Face ID en páginas web. Abre la página con Safari, o actualiza iOS.';aviso.hidden=false};return}
const azar=n=>crypto.getRandomValues(new Uint8Array(n)), texto=b=>btoa(String.fromCharCode(...new Uint8Array(b))), bytes=t=>Uint8Array.from(atob(t),c=>c.charCodeAt(0));
const poner=(id,html)=>{const d=document.createElement('div');d.id=id;d.innerHTML=html;return d};
const puerta=poner('cerradura','<img src="icono.png" alt=""><p><strong>Pro Edge AI está bloqueada</strong></p><button id="abrirface">Abrir con Face ID</button><div id="ayudaface" hidden><p>No se pudo abrir. Inténtalo otra vez.</p><button id="nuevaface">Volver a configurar Face ID</button></div>');
document.body.append(puerta); const ayuda=puerta.querySelector('#ayudaface');
let ocupado=false;
async function crear(){
 const c=await navigator.credentials.create({publicKey:{challenge:azar(32),rp:{name:'Pro Edge AI'},user:{id:azar(16),name:'Pro Edge AI',displayName:'Pro Edge AI'},
  pubKeyCredParams:[{type:'public-key',alg:-7},{type:'public-key',alg:-257}],timeout:60000,
  authenticatorSelection:{authenticatorAttachment:'platform',userVerification:'required',residentKey:'discouraged'}}});
 localStorage.setItem(CLAVE,texto(c.rawId));
}
const pedir=()=>navigator.credentials.get({publicKey:{challenge:azar(32),timeout:60000,userVerification:'required',
 allowCredentials:[{type:'public-key',id:bytes(localStorage.getItem(CLAVE)),transports:['internal']}]}});
const abierta=()=>{sessionStorage.setItem(ABIERTO,'0');raiz.classList.remove('cerrada');ayuda.hidden=true;window.revisarVersion?.(true)};
// sola: intento automático; si iOS no lo permite sin tocar, queda el botón sin mostrar un error
async function intentar(accion,sola){if(ocupado)return;ocupado=true;
 try{await accion();abierta()}catch(e){if(!sola)ayuda.hidden=false}finally{ocupado=false}}
puerta.querySelector('#abrirface').onclick=()=>intentar(pedir);
puerta.querySelector('#nuevaface').onclick=()=>intentar(crear);
const cerrada=()=>raiz.classList.contains('cerrada'), activo=()=>!!localStorage.getItem(CLAVE);
document.addEventListener('visibilitychange',()=>{if(!activo())return;
 if(document.hidden){if(!cerrada())sessionStorage.setItem(ABIERTO,String(Date.now()));return}
 const t=sessionStorage.getItem(ABIERTO);
 if(!cerrada()&&t!=='0'&&Date.now()-t>60000)raiz.classList.add('cerrada');
 if(cerrada())intentar(pedir,true);else sessionStorage.setItem(ABIERTO,'0')});
if(cerrada())intentar(pedir,true);else if(activo())sessionStorage.setItem(ABIERTO,'0');
const pintar=()=>{boton.textContent=activo()?'🔒 Face ID activado · Quitar':'🔓 Abrir con Face ID · Activar';nota.hidden=activo()};
// el botón se ve siempre; si algo lo impide, dice qué es
const motivo=e=>({NotAllowedError:'Se canceló o el dispositivo no lo permitió. Comprueba en Ajustes que Face ID y las contraseñas de iCloud estén activados, e inténtalo otra vez.',
 SecurityError:'Este navegador no lo permite en esta página. Ábrela con Safari.',NotSupportedError:'Este dispositivo no admite Face ID en páginas web.'}[e.name]||'Algo falló al activarlo.')+` La app sigue abriéndose como siempre. (Código: ${e.name||'desconocido'})`;
boton.onclick=async()=>{aviso.hidden=true;
 if(activo()){localStorage.removeItem(CLAVE);pintar();return}
 if(ocupado)return;ocupado=true;
 try{await crear();sessionStorage.setItem(ABIERTO,'0')}catch(e){aviso.textContent=motivo(e);aviso.hidden=false}finally{ocupado=false}
 pintar()};
pintar();
})();
</script>"""
