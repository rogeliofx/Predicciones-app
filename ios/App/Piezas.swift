import SwiftUI

extension Color {
    static let fondo = Color(red: 5 / 255, green: 8 / 255, blue: 5 / 255)
    static let tarjeta = Color(red: 14 / 255, green: 22 / 255, blue: 17 / 255)
    static let borde = Color(red: 27 / 255, green: 45 / 255, blue: 33 / 255)
}

extension Double { var porciento: String { "\(Int((self * 100).rounded())) %" } }

extension Date {
    var corta: String { formatted(.dateTime.weekday(.abbreviated).day().month(.abbreviated).hour().minute().locale(Locale(identifier: "es_US"))) }
    var dia: String { formatted(.dateTime.day().month(.abbreviated).locale(Locale(identifier: "es_US"))) }
}

let ligas = ["NFL", "NBA", "MLB", "Fútbol"]

struct Tarjeta<Contenido: View>: View {
    @ViewBuilder let contenido: Contenido
    var body: some View {
        VStack(alignment: .leading, spacing: 10) { contenido }
            .padding(14).frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.tarjeta, in: .rect(cornerRadius: 16))
            .overlay { RoundedRectangle(cornerRadius: 16).stroke(Color.borde) }
    }
}

struct Porcentaje: View {
    let valor: Double
    var body: some View {
        Text(valor.porciento).font(.title2.bold().monospacedDigit()).foregroundStyle(Color.accentColor)
            .lineLimit(1).fixedSize().padding(.horizontal, 10).padding(.vertical, 6)
            .background(Color.accentColor.opacity(0.18), in: .rect(cornerRadius: 12))
    }
}

struct Barra: View {
    let nombre: String
    let valor: Double
    var destacada = false
    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack { Text(nombre); Spacer(); Text(valor.porciento).bold().monospacedDigit() }
            ProgressView(value: min(max(valor, 0), 1)).tint(destacada ? Color.accentColor : Color.accentColor.opacity(0.5)).accessibilityHidden(true)
        }.accessibilityElement(children: .combine)
    }
}

/// Pantalla con desplazamiento, actualización al deslizar y avisos comunes.
struct Lista<Contenido: View>: View {
    @Environment(Almacen.self) private var almacen
    let titulo: String
    @ViewBuilder let contenido: Contenido

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                if almacen.esEjemplo {
                    Label("Datos de ejemplo: equipos y resultados inventados.", systemImage: "info.circle")
                        .font(.footnote).foregroundStyle(.yellow)
                }
                if let aviso = almacen.aviso { Label(aviso, systemImage: "wifi.slash").font(.footnote).foregroundStyle(.yellow) }
                if almacen.datos == nil && almacen.cargando { ProgressView().frame(maxWidth: .infinity).padding(40) }
                contenido
            }
            .padding(16).frame(maxWidth: 1100).frame(maxWidth: .infinity)
        }
        .background(Color.fondo).navigationTitle(titulo).refreshable { await almacen.cargar() }
    }
}

/// Una columna en el iPhone y varias en el iPad.
struct Rejilla<Contenido: View>: View {
    @ViewBuilder let contenido: Contenido
    var body: some View { LazyVGrid(columns: [GridItem(.adaptive(minimum: 320), spacing: 12, alignment: .top)], spacing: 12) { contenido } }
}

struct FiltroLiga: View {
    @Environment(Almacen.self) private var almacen
    @Binding var liga: String
    /// Solo los deportes que trae el archivo de datos.
    private var opciones: [String] { ligas.filter { l in almacen.datos?.calidad.contains { $0.liga == l } ?? false } }
    var body: some View {
        if opciones.count > 1 { ScrollView(.horizontal, showsIndicators: false) {
            HStack {
                ForEach(["Todos"] + opciones, id: \.self) { l in
                    Button(l) { liga = l }.font(.subheadline.bold()).padding(.horizontal, 14).padding(.vertical, 10)
                        .background(liga == l ? Color.accentColor : Color.tarjeta, in: .capsule)
                        .foregroundStyle(liga == l ? .black : Color.accentColor).buttonStyle(.plain)
                        .accessibilityAddTraits(liga == l ? .isSelected : [])
                }
            }
        } }
    }
}

struct Estrella: View {
    @Environment(Almacen.self) private var almacen
    let equipo: String
    var body: some View {
        let si = almacen.esFavorito(equipo)
        Button { almacen.cambiarFavorito(equipo) } label: { Image(systemName: si ? "star.fill" : "star").frame(width: 44, height: 44) }
            .buttonStyle(.plain).foregroundStyle(si ? .yellow : .secondary)
            .accessibilityLabel(si ? "Quitar \(equipo) de favoritos" : "Añadir \(equipo) a favoritos")
    }
}

/// Lo que se ve en lugar de una parte de pago.
struct Candado: View {
    let texto: String
    @State private var abierta = false
    var body: some View {
        Tarjeta {
            Label(texto, systemImage: "lock.fill").font(.headline)
            Button("Ver la suscripción") { abierta = true }.buttonStyle(.borderedProminent).foregroundStyle(.black)
        }.sheet(isPresented: $abierta) { PantallaSuscripcion() }
    }
}

struct Lineas: View {
    let titulo: String
    let lineas: [String]
    var vacio = "Nada destacado."
    var body: some View {
        Tarjeta {
            Text(titulo).font(.headline)
            if lineas.isEmpty { Text(vacio).foregroundStyle(.secondary) }
            ForEach(lineas, id: \.self) { Text($0).frame(maxWidth: .infinity, alignment: .leading) }
        }
    }
}
