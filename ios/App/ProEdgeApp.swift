import SwiftUI

@main
struct ProEdgeApp: App {
    @State private var almacen = Almacen()
    @State private var suscripcion = Suscripcion()

    var body: some Scene {
        WindowGroup {
            Inicio().environment(almacen).environment(suscripcion)
                .preferredColorScheme(.dark).tint(.accentColor).environment(\.locale, Locale(identifier: "es_US"))
        }
    }
}

enum Seccion: String { case partidos, vivo, juntos, equipos, mas }

struct Inicio: View {
    @Environment(Almacen.self) private var almacen
    @Environment(Suscripcion.self) private var suscripcion
    @Environment(\.scenePhase) private var fase
    @State private var seccion = Seccion(rawValue: Inicio.argumento("-seccion") ?? "") ?? .partidos
    @State private var oferta = Inicio.argumento("-seccion") == "pro"

    var body: some View {
        TabView(selection: $seccion) {
            Tab("Partidos", systemImage: "sportscourt.fill", value: Seccion.partidos) { PantallaPartidos() }
            Tab("En vivo", systemImage: "dot.radiowaves.left.and.right", value: Seccion.vivo) { PantallaVivo() }
            Tab("A la vez", systemImage: "square.stack.3d.up.fill", value: Seccion.juntos) { PantallaJuntos() }
            Tab("Equipos", systemImage: "person.3.fill", value: Seccion.equipos) { PantallaEquipos() }
            Tab("Más", systemImage: "ellipsis.circle.fill", value: Seccion.mas) { PantallaMas() }
        }
        .tabViewStyle(.sidebarAdaptable)
        .sheet(isPresented: $oferta) { PantallaSuscripcion() }
        .task { await suscripcion.preparar() }
        .task(id: fase) {   // con la app abierta, se actualiza cada cinco minutos
            while fase == .active, !Task.isCancelled {
                await almacen.cargar()
                try? await Task.sleep(for: .seconds(300))
            }
        }
    }

    /// Para abrir una pantalla concreta al hacer capturas. En la versión de la tienda no hace nada.
    static func argumento(_ nombre: String) -> String? {
        #if DEBUG
        let a = ProcessInfo.processInfo.arguments
        if let i = a.firstIndex(of: nombre), i + 1 < a.count { return a[i + 1] }
        #endif
        return nil
    }
}
