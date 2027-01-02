#!/bin/bash
# Compila la app, pasa las pruebas y hace una captura de cada pantalla. Solo funciona en un Mac con Xcode.
# Uso: capturas.sh <carpeta> [orden que se ejecuta tras cada etapa, para no perder lo hecho si algo se cuelga]
set -uo pipefail
cd "$(dirname "$0")"
destino="capturas/$1"; guardar="${2:-true}"
rm -rf "$destino"; mkdir -p "$destino"
registro="$destino/resultado.txt"

# limite <segundos> <orden...>: la corta si tarda demasiado (macOS no trae «timeout»)
limite() { perl -e 'my $s=shift; my $p=fork; if(!$p){setpgrp; exec @ARGV or exit 127} $SIG{ALRM}=sub{kill "-TERM",$p; sleep 3; kill "-KILL",$p; exit 124}; alarm $s; waitpid $p,0; exit($?>>8)' "$@"; }
anotar() { echo "$(date -u +%H:%M:%S) $*" | tee -a "$registro"; }
resumen() { grep -E "error:|warning: .*swift|Test Case.*(passed|failed)|BUILD|TEST (SUCC|FAIL|EXEC)" "$1" | sort -u | head -80 >> "$registro"; }

# el último iPhone normal y el último iPad Air que traiga este Xcode
aparato() { xcrun simctl list devices available -j | python3 -c "
import json,sys,re
v=[d for l in json.load(sys.stdin)['devices'].values() for d in l if re.match(sys.argv[1],d['name'])]
print(v[-1]['udid'] if v else '')" "$1"; }
iphone=$(aparato 'iPhone \d+$'); ipad=$(aparato 'iPad Air 11')
anotar "$(xcodebuild -version | tr '\n' ' ') iPhone=$iphone iPad=$ipad"

comun=(-project ProEdge.xcodeproj -scheme ProEdge -destination "platform=iOS Simulator,id=$iphone" -derivedDataPath /tmp/dd)
limite 900 xcodebuild build-for-testing "${comun[@]}" CODE_SIGNING_ALLOWED=NO > /tmp/compila.txt 2>&1
estado=$?
anotar "compilar: $estado"; resumen /tmp/compila.txt
[ $estado = 0 ] || tail -15 /tmp/compila.txt >> "$registro"
eval "$guardar"
app=$(find /tmp/dd/Build/Products -name 'ProEdge.app' -maxdepth 3 | head -1)
[ $estado = 0 ] && [ -n "$app" ] || exit 1

foto() {   # aparato, nombre, argumentos
  limite 30 xcrun simctl terminate "$1" com.proedgeai.app 2>/dev/null
  limite 90 xcrun simctl launch "$1" com.proedgeai.app "${@:3}" > /dev/null || { anotar "no abre: $2"; return; }
  for _ in 1 2 3 4; do   # una pantalla negra pesa muy poco: aún no ha terminado de abrirse
    sleep 8
    limite 60 xcrun simctl io "$1" screenshot --type=jpeg "$destino/$2.jpg" 2>/dev/null
    [ "$(stat -f %z "$destino/$2.jpg" 2>/dev/null || echo 0)" -gt 200000 ] && return
  done
  anotar "captura dudosa: $2"
}
preparar() {
  limite 400 xcrun simctl bootstatus "$1" -b > /dev/null && limite 200 xcrun simctl install "$1" "$app" && anotar "listo: $2" || { anotar "no arranca: $2"; return 1; }
}
if preparar "$iphone" iphone; then
  foto "$iphone" iphone-calentar -pro; rm -f "$destino/iphone-calentar.jpg"   # la primera vez tarda más
  foto "$iphone" iphone-partidos -pro
  foto "$iphone" iphone-detalle -pro -detalle si
  foto "$iphone" iphone-juntos -pro -seccion juntos
  foto "$iphone" iphone-equipos -pro -seccion equipos
  foto "$iphone" iphone-vivo -pro -seccion vivo
  foto "$iphone" iphone-mas -seccion mas
  foto "$iphone" iphone-gratis
  foto "$iphone" iphone-suscripcion -seccion pro
  sips -Z 1400 "$destino"/*.jpg > /dev/null
  eval "$guardar"
fi
limite 600 xcodebuild test-without-building "${comun[@]}" > /tmp/prueba.txt 2>&1
estado=$?
anotar "pruebas: $estado"; resumen /tmp/prueba.txt
[ $estado = 0 ] || tail -15 /tmp/prueba.txt >> "$registro"
eval "$guardar"
limite 60 xcrun simctl shutdown "$iphone"
if preparar "$ipad" ipad; then
  foto "$ipad" ipad-calentar -pro; rm -f "$destino/ipad-calentar.jpg"
  foto "$ipad" ipad-partidos -pro
  foto "$ipad" ipad-detalle -pro -detalle si
  foto "$ipad" ipad-juntos -pro -seccion juntos
  sips -Z 1400 "$destino"/ipad*.jpg > /dev/null
fi
eval "$guardar"
exit $estado
