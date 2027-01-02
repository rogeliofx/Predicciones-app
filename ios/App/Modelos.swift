import Foundation

/// Lo que publica publica/datos.py. Si cambia la forma del archivo, sube la versión en los dos sitios.
struct Datos: Codable {
    static let version = 1
    let version: Int
    var generado: Date
    var partidos: [Partido]
    var vivos: [Vivo]
    var equipos: [Equipo]
    var aciertos: [Aciertos]
    var calidad: [Calidad]
    var combos: [ComboPasado]

    static func leer(_ datos: Data) throws -> Datos {
        let lector = JSONDecoder()
        lector.dateDecodingStrategy = .iso8601
        let leidos = try lector.decode(Datos.self, from: datos)
        guard leidos.version == version else { throw Fallo.versionNueva }
        return leidos
    }

    /// Los datos de ejemplo llevan fecha fija: se mueven para que parezcan de ahora.
    func movido(a ahora: Date) -> Datos {
        var d = self
        let salto = ahora.timeIntervalSince(generado)
        d.generado = ahora
        for i in d.partidos.indices { d.partidos[i].fecha += salto }
        for i in d.vivos.indices { d.vivos[i].fecha += salto }
        return d
    }
}

enum Fallo: Error { case versionNueva, respuesta }

struct Partido: Codable, Identifiable, Hashable {
    let id, liga, torneo: String
    var fecha: Date
    let local, visita, titulo: String
    let probabilidad: Double
    let grado, equipo: String
    let resultados: [Opcion]
    let tresGoles: Double?
    let marcador: Marcador?
    let favor, contra: [String]
    let duelos: [Resultado]
    let equipos: [Resumen]
    let parecidos: Parecidos?

    struct Opcion: Codable, Hashable { let nombre: String; let probabilidad: Double }
    struct Marcador: Codable, Hashable { let local, visita: Int }
    struct Resumen: Codable, Hashable { let nombre, forma: String; let lesiones: String? }
    struct Parecidos: Codable, Hashable { let ocurrio: Double; let partidos: Int }

    static func == (a: Partido, b: Partido) -> Bool { a.id == b.id }
    func hash(into h: inout Hasher) { h.combine(id) }
}

struct Resultado: Codable, Hashable {
    let fecha: Date
    let local, visita: String
    let puntosLocal, puntosVisita: Int
}

struct Vivo: Codable, Identifiable {
    let id, liga: String
    var fecha: Date
    let local, visita: String
    let puntosLocal, puntosVisita: Int
    let periodosLocal, periodosVisita: [Double]
    let antes: String
}

struct Equipo: Codable, Identifiable {
    let id, nombre, liga: String
    let puesto: Int?
    let fuerza: Double?
    let unidad, proximo, forma: String
    let ultimos: [Anterior]
    let lesiones: String?
    let plantilla: [String]

    struct Anterior: Codable, Hashable {
        let fecha: Date
        let local, visita: String
        let puntosLocal, puntosVisita: Int
        let signo: String
    }
}

struct Aciertos: Codable {
    let liga: String
    let partidos: [Comprobado]

    struct Comprobado: Codable, Hashable {
        let fecha: Date
        let local, visita: String
        let puntosLocal, puntosVisita: Int
        let acerto: Bool
        let titulo: String
        let probabilidad: Double
    }
}

struct Calidad: Codable {
    let liga: String
    let acierto: Double
    let partidos: Int
    let desde: Date
    let franjas: [Franja]

    struct Franja: Codable, Hashable { let dicho, ocurrio: Double; let partidos: Int }
}

struct ComboPasado: Codable, Hashable { let partidos, dias: Int; let dicho, ocurrio: Double }

/// Varios resultados a la vez: partidos distintos no se influyen, así que se multiplican.
enum Juntos {
    static let maximo = 3
    static func probabilidad(_ partidos: [Partido]) -> Double { partidos.reduce(1) { $0 * $1.probabilidad } }
    /// Los más probables de cada día, de dos y de tres partidos.
    static func delDia(_ partidos: [Partido], calendario: Calendar = .current) -> [(dia: Date, grupos: [[Partido]])] {
        Dictionary(grouping: partidos) { calendario.startOfDay(for: $0.fecha) }
            .sorted { $0.key < $1.key }
            .compactMap { dia, lista in
                let orden = lista.sorted { $0.probabilidad > $1.probabilidad }
                let grupos = (2...maximo).filter { orden.count >= $0 }.map { Array(orden.prefix($0)) }
                return grupos.isEmpty ? nil : (dia, grupos)
            }
    }
}

/// Un resultado poco probable, sin llegar a ser casi imposible.
struct Sorpresa: Identifiable {
    let partido: Partido
    let opcion: Partido.Opcion
    var id: String { partido.id + opcion.nombre }

    static func buscar(_ partidos: [Partido]) -> [Sorpresa] {
        partidos.flatMap { p in p.resultados.dropFirst().map { Sorpresa(partido: p, opcion: $0) } }
            .filter { (0.15...0.45).contains($0.opcion.probabilidad) }
            .sorted { ($0.opcion.probabilidad, $0.id) < ($1.opcion.probabilidad, $1.id) }
    }
}
