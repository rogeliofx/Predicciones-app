import Observation
import StoreKit
import SwiftUI

/// Suscripción mensual con el pago de Apple. La app no ve ni guarda datos de pago.
@MainActor @Observable
final class Suscripcion {
    static let producto = "com.proedgeai.app.pro.mensual"
    /// Partidos que se abren sin suscripción.
    static let gratis = 3

    private(set) var esPro = false
    private(set) var oferta: Product?
    private(set) var ocupado = false
    var mensaje: String?
    private var escucha: Task<Void, Never>?

    init() {
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("-pro") { esPro = true; return }
        #endif
        escucha = Task { [weak self] in
            for await cambio in Transaction.updates {
                if case .verified(let compra) = cambio { await compra.finish() }
                await self?.comprobar()
            }
        }
    }

    func preparar() async {
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("-pro") { return }
        #endif
        await comprobar()
        if oferta == nil { oferta = try? await Product.products(for: [Self.producto]).first }
    }

    func comprobar() async {
        var activa = false
        for await caso in Transaction.currentEntitlements {
            if case .verified(let compra) = caso, compra.productID == Self.producto, compra.revocationDate == nil { activa = true }
        }
        esPro = activa
    }

    func comprar(_ accion: PurchaseAction) async {
        guard let oferta, !ocupado else { return }
        ocupado = true
        defer { ocupado = false }
        mensaje = nil
        do {
            switch try await accion(oferta) {
            case .success(.verified(let compra)):
                await compra.finish()
                await comprobar()
            case .success(.unverified): mensaje = "Apple no pudo confirmar la compra. Toca «Restaurar compras»."
            case .pending: mensaje = "La compra está pendiente de aprobación."
            case .userCancelled: break
            @unknown default: break
            }
        } catch { mensaje = "No se pudo completar. No se ha cobrado nada; inténtalo otra vez." }
    }

    func restaurar() async {
        ocupado = true
        defer { ocupado = false }
        do {
            try await AppStore.sync()
            await comprobar()
            mensaje = esPro ? nil : "No hay ninguna suscripción activa con esta cuenta de Apple."
        } catch { mensaje = nil }   // la persona cerró la ventana de Apple
    }
}

struct PantallaSuscripcion: View {
    @Environment(Suscripcion.self) private var suscripcion
    @Environment(\.purchase) private var comprar
    @Environment(\.dismiss) private var cerrar

    var body: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    Text("Pro Edge AI, suscripción mensual").font(.largeTitle.bold())
                    Text("Todos los partidos, con sus datos completos.").font(.title3).foregroundStyle(.secondary)
                    VStack(alignment: .leading, spacing: 14) {
                        Label("El porcentaje y la conclusión de cada partido", systemImage: "chart.bar.fill")
                        Label("Probabilidad de varios resultados a la vez", systemImage: "square.stack.3d.up.fill")
                        Label("Fuerza, forma y plantilla de los equipos", systemImage: "person.3.fill")
                    }
                    Text("Son estimaciones y pueden fallar. La suscripción no garantiza aciertos.").font(.subheadline).foregroundStyle(.secondary)
                    if suscripcion.esPro {
                        Label("Tu suscripción está activa", systemImage: "checkmark.seal.fill").foregroundStyle(Color.accentColor).font(.headline)
                    } else {
                        Button {
                            Task { await suscripcion.comprar(comprar) }
                        } label: {
                            Text(suscripcion.oferta.map { "Suscribirme por \($0.displayPrice) al mes" } ?? "Suscripción no disponible ahora")
                                .font(.headline).frame(maxWidth: .infinity).padding(.vertical, 8)
                        }
                        .buttonStyle(.borderedProminent).foregroundStyle(.black).disabled(suscripcion.oferta == nil || suscripcion.ocupado)
                        Text("Suscripción mensual. Se cobra a tu cuenta de Apple y se renueva sola cada mes hasta que la canceles, al menos 24 horas antes de la renovación. Se cancela en Ajustes, en tu cuenta de Apple.")
                            .font(.footnote).foregroundStyle(.secondary)
                        Button("Restaurar compras") { Task { await suscripcion.restaurar() } }.disabled(suscripcion.ocupado)
                    }
                    if let m = suscripcion.mensaje { Text(m).font(.subheadline) }
                    EnlacesLegales().font(.footnote)
                }
                .padding(20).frame(maxWidth: 560, alignment: .leading).frame(maxWidth: .infinity)
            }
            .background(Color.fondo)
            .toolbar { Button("Cerrar") { cerrar() } }
            .task { await suscripcion.preparar() }
        }
    }
}

struct EnlacesLegales: View {
    var body: some View {
        HStack(spacing: 20) {
            Link("Términos de uso", destination: URL(string: "https://www.apple.com/legal/internet-services/itunes/dev/stdeula/")!)
            if let texto = Bundle.main.object(forInfoDictionaryKey: "PrivacidadURL") as? String, !texto.isEmpty, let url = URL(string: texto) {
                Link("Privacidad", destination: url)
            } else {
                NavigationLink("Privacidad") { PantallaPrivacidad() }
            }
        }
    }
}

struct PantallaPrivacidad: View {
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                Text("La app no pide que crees una cuenta y no recoge datos personales.")
                Text("Tus equipos favoritos y los avisos se guardan solo en tu aparato.")
                Text("El pago lo gestiona Apple. La app solo sabe si la suscripción está activa.")
                Text("Para descargar los partidos, la app se conecta a nuestro servidor, que recibe tu dirección de internet como cualquier página.")
            }.padding(20).frame(maxWidth: 700, alignment: .leading).frame(maxWidth: .infinity)
        }.background(Color.fondo).navigationTitle("Privacidad")
    }
}
