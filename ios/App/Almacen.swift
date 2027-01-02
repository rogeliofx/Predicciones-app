import Foundation
import Observation
import UserNotifications

/// Datos de la app: los descarga, los guarda para verlos sin conexión y recuerda los equipos favoritos.
@MainActor @Observable
final class Almacen {
    private(set) var datos: Datos?
    private(set) var aviso: String?
    private(set) var cargando = false
    private(set) var favoritos: Set<String>
    var ahora = Date()

    private let url: URL?
    private let copia = URL.cachesDirectory.appending(path: "datos.json")
    var esEjemplo: Bool { url == nil }

    init() {
        let texto = Bundle.main.object(forInfoDictionaryKey: "DatosURL") as? String ?? ""
        url = texto.isEmpty ? nil : URL(string: texto)
        favoritos = Set(UserDefaults.standard.stringArray(forKey: "favoritos") ?? [])
    }

    /// Partidos que todavía no han empezado.
    var partidos: [Partido] { datos?.partidos.filter { $0.fecha > ahora } ?? [] }

    func cargar() async {
        guard !cargando else { return }
        cargando = true
        defer { cargando = false; ahora = Date() }
        guard let url else {
            if datos == nil, let ruta = Bundle.main.url(forResource: "ejemplo", withExtension: "json"),
               let ejemplo = try? Datos.leer(Data(contentsOf: ruta)) {
                datos = ejemplo.movido(a: Date())
            }
            return
        }
        if datos == nil, let guardado = try? Data(contentsOf: copia) { datos = try? Datos.leer(guardado) }
        do {
            var peticion = URLRequest(url: url)
            peticion.cachePolicy = .reloadRevalidatingCacheData
            let (nuevo, respuesta) = try await URLSession.shared.data(for: peticion)
            guard (respuesta as? HTTPURLResponse)?.statusCode == 200 else { throw Fallo.respuesta }
            datos = try Datos.leer(nuevo)
            try? nuevo.write(to: copia, options: .atomic)
            aviso = nil
        } catch Fallo.versionNueva {
            aviso = "Hay una versión nueva de la app. Actualízala para ver los datos de hoy."
        } catch is CancellationError {
        } catch let error as URLError where error.code == .cancelled {
        } catch {
            aviso = datos == nil ? "No se pudieron cargar los partidos. Revisa tu conexión y desliza hacia abajo para reintentar."
                                 : "Sin conexión: ves los últimos datos guardados."
        }
        await Avisos.programar(partidos, favoritos: favoritos)
    }

    func esFavorito(_ equipo: String) -> Bool { favoritos.contains(equipo) }

    func cambiarFavorito(_ equipo: String) {
        if favoritos.remove(equipo) == nil { favoritos.insert(equipo) }
        UserDefaults.standard.set(favoritos.sorted(), forKey: "favoritos")
        Task { await Avisos.programar(partidos, favoritos: favoritos) }
    }
}

/// Avisos en el propio aparato, una hora antes del partido de un equipo favorito. No usan ningún servidor.
enum Avisos {
    static let clave = "avisos"
    static var activos: Bool { UserDefaults.standard.bool(forKey: clave) }

    /// Pide permiso al activarlos. Devuelve si quedan activos.
    static func activar(_ si: Bool) async -> Bool {
        let permiso = si ? (try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound])) ?? false : false
        UserDefaults.standard.set(permiso, forKey: clave)
        return permiso
    }

    static func programar(_ partidos: [Partido], favoritos: Set<String>) async {
        let centro = UNUserNotificationCenter.current()
        centro.removeAllPendingNotificationRequests()
        guard activos else { return }
        for p in elegidos(partidos, favoritos: favoritos, ahora: Date()) {
            let texto = UNMutableNotificationContent()
            texto.title = "\(p.visita) en casa de \(p.local)"
            texto.body = "Empieza en una hora. Toca para ver los porcentajes."
            texto.sound = .default
            let espera = p.fecha.addingTimeInterval(-3600).timeIntervalSinceNow
            guard espera > 0 else { continue }
            try? await centro.add(UNNotificationRequest(identifier: p.id, content: texto,
                                                        trigger: UNTimeIntervalNotificationTrigger(timeInterval: espera, repeats: false)))
        }
    }

    /// iOS guarda 64 avisos como máximo: van primero los más cercanos.
    static func elegidos(_ partidos: [Partido], favoritos: Set<String>, ahora: Date) -> [Partido] {
        Array(partidos.filter { (favoritos.contains($0.local) || favoritos.contains($0.visita)) && $0.fecha.addingTimeInterval(-3600) > ahora }
            .sorted { $0.fecha < $1.fecha }.prefix(60))
    }
}
