import StoreKitTest
import XCTest
@testable import ProEdge

@MainActor
final class Pruebas: XCTestCase {
    private func ejemplo() throws -> Datos {
        try Datos.leer(Data(contentsOf: XCTUnwrap(Bundle.main.url(forResource: "ejemplo", withExtension: "json"))))
    }

    /// El archivo que escribe publica/datos.py se puede leer entero.
    func testLeeLosDatos() throws {
        let d = try ejemplo()
        XCTAssertFalse(d.partidos.isEmpty)
        XCTAssertEqual(Set(d.calidad.map(\.liga)), Set(ligas))
        for p in d.partidos { XCTAssertEqual(p.resultados.reduce(0) { $0 + $1.probabilidad }, 1, accuracy: 0.001) }
    }

    func testEjemploSeMueveAHoy() throws {
        let ahora = Date(), d = try ejemplo().movido(a: ahora)
        XCTAssertTrue(d.partidos.allSatisfy { $0.fecha > ahora })
        XCTAssertTrue(d.vivos.allSatisfy { $0.fecha < ahora })
    }

    func testVariosALaVez() throws {
        let d = try ejemplo()
        for (_, grupos) in Juntos.delDia(d.partidos) {
            for g in grupos {
                XCTAssertLessThanOrEqual(g.count, 3)
                XCTAssertEqual(Juntos.probabilidad(g), g.map(\.probabilidad).reduce(1, *), accuracy: 1e-9)
            }
        }
    }

    func testSorpresasSonPocoProbables() throws {
        let d = try ejemplo(), v = Sorpresa.buscar(d.partidos)
        XCTAssertFalse(v.isEmpty)
        XCTAssertTrue(v.allSatisfy { $0.opcion.nombre != $0.partido.titulo && $0.opcion.probabilidad <= 0.45 })
    }

    func testAvisosSoloDeFavoritos() throws {
        let d = try ejemplo(), p = d.partidos[0]
        let antes = p.fecha.addingTimeInterval(-7200)
        let v = Avisos.elegidos(d.partidos, favoritos: [p.local], ahora: antes)
        XCTAssertTrue(v.contains(p))
        XCTAssertTrue(v.allSatisfy { $0.local == p.local || $0.visita == p.local })
        XCTAssertFalse(Avisos.elegidos(d.partidos, favoritos: [p.local], ahora: p.fecha).contains(p))
    }

    /// La tienda de pruebas tarda un poco en avisar de los cambios.
    private func esperar(_ s: Suscripcion, pro: Bool) async {
        for _ in 0..<40 where s.esPro != pro {
            try? await Task.sleep(for: .milliseconds(500))
            await s.comprobar()
        }
    }

    /// Comprar activa la suscripción y, al caducar, se cierra. Usa la tienda de pruebas de Xcode, sin dinero.
    func testSuscripcion() async throws {
        let tienda = try SKTestSession(configurationFileNamed: "Suscripcion")
        tienda.resetToDefaultState()
        tienda.clearTransactions()
        tienda.disableDialogs = true
        let s = Suscripcion()
        await s.preparar()
        XCTAssertNotNil(s.oferta)
        XCTAssertFalse(s.esPro)
        try await tienda.buyProduct(identifier: Suscripcion.producto)
        await esperar(s, pro: true)
        XCTAssertTrue(s.esPro)
        try tienda.expireSubscription(productIdentifier: Suscripcion.producto)
        await esperar(s, pro: false)
        XCTAssertFalse(s.esPro)
    }
}
