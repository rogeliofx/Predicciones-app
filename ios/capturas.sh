#!/bin/bash
# Compila la app, pasa las pruebas y hace una captura de cada pantalla. Solo funciona en un Mac con Xcode.
set -uo pipefail
cd "$(dirname "$0")"
mkdir -p capturas; rm -f capturas/*
registro=capturas/resultado.txt
xcodebuild test -project ProEdge.xcodeproj -scheme ProEdge -destination 'platform=iOS Simulator,name=iPhone 17' \
  -derivedDataPath /tmp/dd CODE_SIGNING_ALLOWED=NO > /tmp/registro.txt 2>&1
estado=$?
{ echo "xcodebuild test: $estado"; grep -E "error:|warning: .*swift|Test Case.*(passed|failed)|BUILD|TEST (SUCC|FAIL)" /tmp/registro.txt | sort -u | head -80; } > $registro
cat $registro
app=$(find /tmp/dd/Build/Products -name 'ProEdge.app' -maxdepth 3 | head -1)
[ -n "$app" ] || { tail -40 /tmp/registro.txt >> $registro; exit 1; }
foto() {   # aparato, nombre, argumentos
  xcrun simctl terminate "$1" com.proedgeai.app 2>/dev/null
  xcrun simctl launch "$1" com.proedgeai.app "${@:3}" > /dev/null && sleep 6
  xcrun simctl io "$1" screenshot --type=jpeg "capturas/$2.jpg" 2>/dev/null
}
for par in "iPhone 17|iphone" "iPad Air 11-inch (M4)|ipad"; do
  aparato="${par%|*}"; n="${par#*|}"
  xcrun simctl bootstatus "$aparato" -b > /dev/null
  xcrun simctl install "$aparato" "$app"
  foto "$aparato" "$n-partidos" -pro
  foto "$aparato" "$n-detalle" -pro -detalle si
  foto "$aparato" "$n-juntos" -pro -seccion juntos
  foto "$aparato" "$n-equipos" -pro -seccion equipos
  if [ "$n" = iphone ]; then
    foto "$aparato" "$n-vivo" -pro -seccion vivo
    foto "$aparato" "$n-mas" -seccion mas
    foto "$aparato" "$n-gratis"
    foto "$aparato" "$n-suscripcion" -seccion pro
  fi
done
sips -Z 1400 capturas/*.jpg > /dev/null
exit $estado
