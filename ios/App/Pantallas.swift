import SwiftUI

// MARK: - Partidos

struct PantallaPartidos: View {
    @Environment(Almacen.self) private var almacen
    @Environment(Suscripcion.self) private var suscripcion
    @State private var liga = "Todos"
    @State private var busca = ""
    @State private var orden = "Más claros"
    @State private var soloFavoritos = false
    @State private var camino: [Partido] = []

    private var visibles: [Partido] {
        almacen.partidos.filter { p in
            (liga == "Todos" || p.liga == liga)
                && (busca.isEmpty || p.local.localizedStandardContains(busca) || p.visita.localizedStandardContains(busca))
                && (!soloFavoritos || almacen.esFavorito(p.local) || almacen.esFavorito(p.visita))
        }.sorted { orden == "Hora" ? $0.fecha < $1.fecha : $0.probabilidad > $1.probabilidad }
    }

    /// Sin suscripción se abren los próximos en empezar, los mismos para todos.
    private var abiertos: Set<String> {
        Set(almacen.partidos.sorted { ($0.fecha, $0.id) < ($1.fecha, $1.id) }.prefix(Suscripcion.gratis).map(\.id))
    }

    var body: some View {
        NavigationStack(path: $camino) {
            Lista(titulo: "Partidos") {
                FiltroLiga(liga: $liga)
                HStack {
                    Picker("Ordenar", selection: $orden) { ForEach(["Más claros", "Hora"], id: \.self) { Text($0) } }.pickerStyle(.segmented)
                    Toggle(isOn: $soloFavoritos) { Image(systemName: "star.fill") }.toggleStyle(.button).accessibilityLabel("Solo mis equipos")
                }
                if visibles.isEmpty, almacen.datos != nil {
                    ContentUnavailableView(soloFavoritos ? "Tus equipos no juegan en los próximos días" : "No hay partidos próximos", systemImage: "calendar",
                                           description: Text(soloFavoritos ? "Marca equipos con la estrella en la pestaña Equipos." : "Prueba con otro deporte."))
                }
                if !suscripcion.esPro, almacen.datos != nil {
                    Candado(texto: "Gratis ves los \(Suscripcion.gratis) próximos partidos")
                }
                let libres = abiertos
                Rejilla {
                    // sin suscripción, primero los que se pueden abrir
                    ForEach(suscripcion.esPro ? visibles : visibles.filter { libres.contains($0.id) } + visibles.filter { !libres.contains($0.id) }) { p in
                        if suscripcion.esPro || libres.contains(p.id) {
                            NavigationLink(value: p) { Fila(partido: p) }.buttonStyle(.plain)
                        } else {
                            Fila(partido: p, cerrado: true)
                        }
                    }
                }
            }
            .searchable(text: $busca, prompt: "Buscar equipo")
            .navigationDestination(for: Partido.self) { Detalle(partido: $0) }
            .onChange(of: almacen.datos == nil) {
                if Inicio.argumento("-detalle") != nil, let p = visibles.first { camino = [p] }
            }
        }
    }
}

struct Fila: View {
    let partido: Partido
    var cerrado = false
    var body: some View {
        Tarjeta {
            HStack(spacing: 14) {
                if cerrado {
                    Image(systemName: "lock.fill").foregroundStyle(.secondary).frame(width: 60).accessibilityLabel("Con suscripción")
                } else {
                    Porcentaje(valor: partido.probabilidad)
                }
                VStack(alignment: .leading, spacing: 4) {
                    Text(cerrado ? "\(partido.visita) en casa de \(partido.local)" : partido.titulo).font(.headline)
                    if !cerrado { Text("\(partido.visita) en casa de \(partido.local)").font(.subheadline).foregroundStyle(.secondary) }
                    Text("\(partido.torneo) · \(partido.fecha.corta)\(cerrado ? "" : " · \(partido.grado)")").font(.footnote).foregroundStyle(.secondary)
                }
            }
        }.accessibilityElement(children: .combine)
    }
}

struct Detalle: View {
    let partido: Partido
    var body: some View {
        Lista(titulo: partido.torneo) {
            Tarjeta {
                Text("\(partido.visita) en casa de \(partido.local)").font(.title3.bold())
                Text(partido.fecha.corta).foregroundStyle(.secondary)
                Text("\(partido.titulo) es el resultado más probable: \(partido.grado.lowercased()).")
                if let s = partido.parecidos {
                    Text("Cuando la app dio un porcentaje parecido, ocurrió el \(s.ocurrio.porciento) de las veces (\(s.partidos) partidos).")
                        .font(.subheadline).foregroundStyle(.secondary)
                }
            }
            Rejilla {
                Tarjeta {
                    Text("Probabilidad de cada resultado").font(.headline)
                    ForEach(partido.resultados, id: \.self) { Barra(nombre: $0.nombre, valor: $0.probabilidad, destacada: $0 == partido.resultados.first) }
                    if let g = partido.tresGoles { Barra(nombre: "3 goles o más en el partido", valor: g) }
                }
                if let m = partido.marcador {
                    Lineas(titulo: "Marcador esperado", lineas: ["\(partido.local): \(m.local)", "\(partido.visita): \(m.visita)"])
                }
                Lineas(titulo: "A favor de \(partido.equipo)", lineas: partido.favor)
                Lineas(titulo: "En contra", lineas: partido.contra)
                ForEach(partido.equipos, id: \.self) { eq in
                    Tarjeta {
                        HStack { Text(eq.nombre).font(.headline); Spacer(); Estrella(equipo: eq.nombre) }
                        Text(eq.forma)
                        if let l = eq.lesiones { Text("Lesiones (no cuentan en el porcentaje): \(l)").font(.subheadline).foregroundStyle(.secondary) }
                    }
                }
                Lineas(titulo: "Últimos partidos entre ellos",
                       lineas: partido.duelos.map { "\($0.fecha.dia): \($0.local) \($0.puntosLocal)–\($0.puntosVisita) \($0.visita)" },
                       vacio: "No hay partidos entre ellos en los datos.")
            }
            Text("Es una estimación y puede fallar.").font(.footnote).foregroundStyle(.secondary)
        }.navigationBarTitleDisplayMode(.inline)
    }
}

// MARK: - En vivo

struct PantallaVivo: View {
    @Environment(Almacen.self) private var almacen
    var body: some View {
        NavigationStack {
            Lista(titulo: "En vivo") {
                if let d = almacen.datos {
                    Text("Actualizado \(d.generado.corta). El porcentaje es el de antes del partido.").font(.subheadline).foregroundStyle(.secondary)
                    if d.vivos.isEmpty { ContentUnavailableView("No hay partidos en juego", systemImage: "sportscourt") }
                    Rejilla {
                        ForEach(d.vivos) { v in
                            Tarjeta {
                                Text("\(v.liga) · empezó \(v.fecha.corta)").font(.footnote).foregroundStyle(.secondary)
                                equipo(v.visita, v.puntosVisita, v.periodosVisita)
                                equipo(v.local, v.puntosLocal, v.periodosLocal)
                                if !v.antes.isEmpty { Text("Antes del partido: \(v.antes)").font(.subheadline).foregroundStyle(.secondary) }
                            }
                        }
                    }
                }
            }
        }
    }

    private func equipo(_ nombre: String, _ puntos: Int, _ periodos: [Double]) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            HStack { Text(nombre).font(.headline); Spacer(); Text("\(puntos)").font(.title2.bold().monospacedDigit()) }
            if periodos.count > 1 {
                Text("Por período: " + periodos.map { String(Int($0)) }.joined(separator: " · ")).font(.footnote).foregroundStyle(.secondary)
            }
        }
    }
}

// MARK: - Varios resultados a la vez

struct PantallaJuntos: View {
    @Environment(Almacen.self) private var almacen
    @Environment(Suscripcion.self) private var suscripcion
    @State private var elegidos: Set<String> = []

    var body: some View {
        let lista = almacen.partidos.sorted { $0.probabilidad > $1.probabilidad }
        let marcados = lista.filter { elegidos.contains($0.id) }
        NavigationStack {
            Lista(titulo: "A la vez") {
                Text("Probabilidad de que se cumplan dos o tres resultados a la vez. Cada partido que añades la baja.").foregroundStyle(.secondary)
                if !suscripcion.esPro {
                    Candado(texto: "Disponible con la suscripción")
                } else {
                    ForEach(Juntos.delDia(almacen.partidos), id: \.dia) { dia, grupos in
                        Text(dia.formatted(.dateTime.weekday(.wide).day().month(.wide).locale(Locale(identifier: "es_US")))).font(.title3.bold())
                        Rejilla {
                            ForEach(grupos, id: \.self) { g in
                                Tarjeta {
                                    HStack(spacing: 14) {
                                        Porcentaje(valor: Juntos.probabilidad(g))
                                        Text("Los \(g.count) más probables").font(.headline)
                                    }
                                    ForEach(g) { Text("\($0.titulo) · \($0.probabilidad.porciento)").font(.subheadline).foregroundStyle(.secondary) }
                                }
                            }
                        }
                    }
                    if let pasados = almacen.datos?.combos, !pasados.isEmpty {
                        Lineas(titulo: "¿Se cumplen?", lineas: pasados.map {
                            "Los \($0.partidos) más probables de cada día: la app decía \($0.dicho.porciento) y ocurrió el \($0.ocurrio.porciento), en \($0.dias) días."
                        })
                    }
                    Text("Elige los tuyos").font(.title3.bold())
                    Rejilla {
                        ForEach(lista) { p in
                            let si = elegidos.contains(p.id)
                            Button {
                                if si { elegidos.remove(p.id) } else { elegidos.insert(p.id) }
                            } label: {
                                Tarjeta {
                                    HStack {
                                        Image(systemName: si ? "checkmark.circle.fill" : "circle").foregroundStyle(Color.accentColor).font(.title2)
                                        VStack(alignment: .leading) {
                                            Text("\(p.titulo) · \(p.probabilidad.porciento)").font(.headline)
                                            Text("\(p.torneo) · \(p.fecha.corta)").font(.footnote).foregroundStyle(.secondary)
                                        }
                                    }
                                }
                            }
                            .buttonStyle(.plain).disabled(!si && marcados.count >= Juntos.maximo).accessibilityAddTraits(si ? .isSelected : [])
                        }
                    }
                }
            }
            .safeAreaInset(edge: .bottom) {
                if suscripcion.esPro, !marcados.isEmpty {
                    Text(marcados.count < 2 ? "Elige uno o dos más" : "Se cumplen los \(marcados.count): \(Juntos.probabilidad(marcados).porciento)")
                        .font(.headline).foregroundStyle(.black).padding().frame(maxWidth: .infinity)
                        .background(Color.accentColor, in: .rect(cornerRadius: 16)).padding(.horizontal)
                }
            }
        }
    }
}

// MARK: - Sorpresas posibles y Compara tu pronóstico

struct PantallaSorpresas: View {
    @Environment(Almacen.self) private var almacen
    @Environment(Suscripcion.self) private var suscripcion
    var body: some View {
        Lista(titulo: "Sorpresas posibles") {
            Text("Resultados poco probables que aun así pueden ocurrir. Lo normal es que fallen.").foregroundStyle(.secondary)
            if !suscripcion.esPro {
                Candado(texto: "Disponible con la suscripción")
            } else {
                Rejilla {
                    ForEach(Sorpresa.buscar(almacen.partidos)) { s in
                        Tarjeta {
                            HStack(spacing: 14) {
                                Porcentaje(valor: s.opcion.probabilidad)
                                VStack(alignment: .leading, spacing: 4) {
                                    Text(s.opcion.nombre).font(.headline)
                                    Text("No ocurre \(Int((100 * (1 - s.opcion.probabilidad)).rounded())) de cada 100 veces").font(.subheadline).foregroundStyle(.orange)
                                    Text("\(s.partido.visita) en casa de \(s.partido.local) · \(s.partido.fecha.corta)").font(.footnote).foregroundStyle(.secondary)
                                }
                            }
                        }.accessibilityElement(children: .combine)
                    }
                }
            }
        }
    }
}

struct PantallaCompara: View {
    @Environment(Almacen.self) private var almacen
    @Environment(Suscripcion.self) private var suscripcion
    @State private var elegido = ""
    @State private var mio = 50.0

    var body: some View {
        let lista = almacen.partidos.sorted { $0.fecha < $1.fecha }
        Lista(titulo: "Compara tu pronóstico") {
            Text("Elige un partido, di cuánto crees tú y mira en qué te separas de la app.").foregroundStyle(.secondary)
            if !suscripcion.esPro {
                Candado(texto: "Disponible con la suscripción")
            } else {
                Picker("Partido", selection: $elegido) {
                    Text("Elige un partido").tag("")
                    ForEach(lista) { Text("\($0.visita) en casa de \($0.local)").tag($0.id) }
                }
                if let p = lista.first(where: { $0.id == elegido }) {
                    Tarjeta {
                        Text("¿Cuánto crees tú? \(p.titulo)").font(.headline)
                        Slider(value: $mio, in: 0...100, step: 1) { Text("Tu porcentaje") }.accessibilityValue("\(Int(mio)) %")
                        Barra(nombre: "Tú", valor: mio / 100)
                        Barra(nombre: "La app", valor: p.probabilidad, destacada: true)
                        Text(comentario(p)).foregroundStyle(.secondary)
                    }
                    Rejilla {
                        Lineas(titulo: "A favor de \(p.equipo)", lineas: p.favor)
                        Lineas(titulo: "En contra", lineas: p.contra)
                    }
                }
            }
        }
    }

    private func comentario(_ p: Partido) -> String {
        let d = Int((mio - 100 * p.probabilidad).rounded())
        if abs(d) <= 5 { return "Pensáis casi lo mismo." }
        return "Tú le das \(abs(d)) puntos \(d > 0 ? "más" : "menos"). Revisa los datos de abajo: la app no cuenta lesiones ni alineaciones."
    }
}

// MARK: - Equipos

struct PantallaEquipos: View {
    @Environment(Almacen.self) private var almacen
    @Environment(Suscripcion.self) private var suscripcion
    @State private var liga = "Todos"
    @State private var busca = ""

    private var visibles: [Equipo] {
        (almacen.datos?.equipos ?? []).filter {
            (liga == "Todos" || $0.liga == liga) && (busca.isEmpty || $0.nombre.localizedStandardContains(busca))
        }.sorted { a, b in
            let fa = almacen.esFavorito(a.nombre), fb = almacen.esFavorito(b.nombre)
            return fa != fb ? fa : (a.puesto ?? 999, a.nombre) < (b.puesto ?? 999, b.nombre)
        }
    }

    var body: some View {
        NavigationStack {
            Lista(titulo: "Equipos") {
                FiltroLiga(liga: $liga)
                Text("Toca la estrella para seguir a un equipo. El puesto es dentro de su deporte.").font(.subheadline).foregroundStyle(.secondary)
                if !suscripcion.esPro { Candado(texto: "Las fichas completas van con la suscripción") }
                Rejilla {
                    ForEach(visibles) { eq in
                        Tarjeta {
                            HStack {
                                if suscripcion.esPro {
                                    NavigationLink { FichaEquipo(equipo: eq) } label: { nombre(eq).contentShape(.rect) }.buttonStyle(.plain)
                                } else {
                                    nombre(eq)
                                }
                                Spacer()
                                Estrella(equipo: eq.nombre)
                            }
                        }
                    }
                }
            }.searchable(text: $busca, prompt: "Buscar equipo")
        }
    }

    private func nombre(_ eq: Equipo) -> some View {
        HStack(spacing: 14) {
            Text(eq.puesto.map { "\($0).º" } ?? "–").font(.title3.bold().monospacedDigit()).foregroundStyle(Color.accentColor).frame(minWidth: 44)
            VStack(alignment: .leading) { Text(eq.nombre).font(.headline); Text(eq.liga).font(.footnote).foregroundStyle(.secondary) }
        }
    }
}

struct FichaEquipo: View {
    @Environment(Almacen.self) private var almacen
    let equipo: Equipo
    var body: some View {
        Lista(titulo: equipo.nombre) {
            Rejilla {
                Tarjeta {
                    HStack { Text("Forma").font(.headline); Spacer(); Estrella(equipo: equipo.nombre) }
                    Text(equipo.forma)
                    if let f = equipo.fuerza {
                        Text("Fuerza: \(f.formatted(.number.precision(.fractionLength(1)).sign(strategy: .always()))) \(equipo.unidad) por partido frente a un equipo medio")
                    }
                }
                if let p = almacen.datos?.partidos.first(where: { $0.id == equipo.proximo }) {
                    Tarjeta {
                        Text("Próximo partido").font(.headline)
                        Text("\(p.visita) en casa de \(p.local)")
                        Text("\(p.titulo) · \(p.probabilidad.porciento) · \(p.fecha.corta)").font(.subheadline).foregroundStyle(.secondary)
                    }
                }
                if let l = equipo.lesiones { Lineas(titulo: "Lesiones", lineas: [l]) }
                Lineas(titulo: "Últimos partidos", lineas: equipo.ultimos.map {
                    let signo = ["G": "Ganó", "E": "Empató"][$0.signo] ?? "Perdió"
                    return "\($0.fecha.dia) · \(signo): \($0.local) \($0.puntosLocal)–\($0.puntosVisita) \($0.visita)"
                })
                if !equipo.plantilla.isEmpty {
                    Tarjeta { DisclosureGroup("Plantilla (\(equipo.plantilla.count))") { ForEach(equipo.plantilla, id: \.self) { Text($0).frame(maxWidth: .infinity, alignment: .leading) } } }
                }
            }
        }
    }
}

// MARK: - Más

struct PantallaMas: View {
    @Environment(Suscripcion.self) private var suscripcion
    @Environment(Almacen.self) private var almacen
    @Environment(\.openURL) private var abrir
    @State private var avisos = Avisos.activos
    @State private var sinPermiso = false
    @State private var oferta = false

    var body: some View {
        NavigationStack {
            List {
                Section("Explora") {
                    NavigationLink("Sorpresas posibles") { PantallaSorpresas() }
                    NavigationLink("Compara tu pronóstico") { PantallaCompara() }
                }
                Section("¿Acierta?") {
                    NavigationLink("Aciertos recientes") { PantallaAciertos() }
                    NavigationLink("Calidad de los porcentajes") { PantallaCalidad() }
                }
                Section {
                    Toggle("Avisos de mis equipos", isOn: Binding(get: { avisos }, set: { si in
                        Task {
                            avisos = await Avisos.activar(si)
                            sinPermiso = si && !avisos
                            await Avisos.programar(almacen.partidos, favoritos: almacen.favoritos)
                        }
                    }))
                } footer: {
                    Text(sinPermiso ? "No hay permiso para enviarte avisos. Puedes darlo en Ajustes, en Notificaciones." : "Una hora antes del partido de un equipo marcado con la estrella.")
                }
                Section("Suscripción") {
                    Button(suscripcion.esPro ? "Suscripción activa" : "Ver la suscripción") { oferta = true }
                    Button("Gestionar o cancelar") { abrir(URL(string: "https://apps.apple.com/account/subscriptions")!) }
                }
                Section("Sobre la app") {
                    Text("Los porcentajes se calculan con resultados anteriores. Un 70 % quiere decir que, de cada 10 partidos parecidos, unos 3 acaban de otra manera. Las lesiones y alineaciones no cuentan. Es información general, sin garantía de acierto.")
                        .font(.footnote)
                    EnlacesLegales().buttonStyle(.borderless)
                }
            }
            .scrollContentBackground(.hidden).background(Color.fondo).navigationTitle("Más").sheet(isPresented: $oferta) { PantallaSuscripcion() }
        }
    }
}

struct PantallaAciertos: View {
    @Environment(Almacen.self) private var almacen
    var body: some View {
        Lista(titulo: "Aciertos") {
            Text("Los últimos partidos jugados. Son cálculos hechos después, usando solo lo que se sabía antes de cada partido.").foregroundStyle(.secondary)
            Rejilla {
                ForEach(almacen.datos?.aciertos ?? [], id: \.liga) { a in
                    Tarjeta {
                        Text("\(a.liga): \(a.partidos.filter(\.acerto).count) de \(a.partidos.count)").font(.headline)
                        DisclosureGroup("Ver los partidos") {
                            ForEach(a.partidos, id: \.self) { p in
                                HStack(alignment: .top) {
                                    Image(systemName: p.acerto ? "checkmark.circle.fill" : "xmark.circle.fill").foregroundStyle(p.acerto ? .green : .red)
                                        .accessibilityLabel(p.acerto ? "Acertó" : "Falló")
                                    VStack(alignment: .leading) {
                                        Text("\(p.titulo) · \(p.probabilidad.porciento)")
                                        Text("\(p.fecha.dia) · \(p.local) \(p.puntosLocal)–\(p.puntosVisita) \(p.visita)").font(.footnote).foregroundStyle(.secondary)
                                    }.frame(maxWidth: .infinity, alignment: .leading)
                                }.padding(.top, 8)
                            }
                        }
                    }
                }
            }
        }
    }
}

struct PantallaCalidad: View {
    @Environment(Almacen.self) private var almacen
    var body: some View {
        Lista(titulo: "Calidad") {
            Text("Si «decía» y «ocurrió» se parecen, el porcentaje es de fiar.").foregroundStyle(.secondary)
            Rejilla {
                ForEach(almacen.datos?.calidad ?? [], id: \.liga) { c in
                    Tarjeta {
                        Text("\(c.liga): acertó el \(c.acierto.porciento) de \(c.partidos) partidos").font(.headline)
                        Grid(alignment: .leading, horizontalSpacing: 24, verticalSpacing: 8) {
                            GridRow { Text("Decía"); Text("Ocurrió"); Text("Partidos") }.font(.footnote).foregroundStyle(.secondary)
                            ForEach(c.franjas, id: \.self) { f in
                                GridRow { Text(f.dicho.porciento); Text(f.ocurrio.porciento); Text("\(f.partidos)") }.monospacedDigit()
                            }
                        }
                    }
                }
            }
        }
    }
}
