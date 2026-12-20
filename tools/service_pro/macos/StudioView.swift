import SwiftUI

struct StudioView: View {
    @ObservedObject var studio: StudioSession
    @StateObject private var launcher = ToolSession()
    @Environment(\.openWindow) private var openWindow
    @State private var appName = ""
    @State private var help = false
    @State private var naming = false
    @State private var removing = false
    @State private var newProject = false
    private let icons: [StudioPage: String] = [
        .graph: "square.3.layers.3d", .debug: "play.square.stack", .catalog: "books.vertical", .monitor: "waveform.path.ecg",
        .alarms: "bell", .project: "clock.arrow.circlepath", .tool: "macwindow"
    ]

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 15) {
                Image(systemName: "point.3.connected.trianglepath.dotted")
                    .font(.system(size: 21, weight: .semibold)).foregroundStyle(.white)
                    .frame(width: 39, height: 39).background(LinearGradient(colors: [.teal, .blue], startPoint: .topLeading, endPoint: .bottomTrailing), in: RoundedRectangle(cornerRadius: 10))
                VStack(alignment: .leading, spacing: 2) {
                    Text("Service Pro Studio").font(.title3.bold())
                    Text(studio.project.name + (studio.dirty ? "  •" : "")).foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer()
                if studio.mode == .idle {
                    Button { studio.coding = true } label: { Label("Ohjelma", systemImage: "chevron.left.forwardslash.chevron.right") }
                        .keyboardShortcut("e", modifiers: [.command, .shift]).help("Muokkaa tekstinä")
                    Button { studio.checking = true } label: { Label("Tarkista", systemImage: "checkmark.circle") }
                        .keyboardShortcut("b")
                    Button { studio.start(.simulation) } label: { Label("Simuloi", systemImage: "play.fill") }
                        .keyboardShortcut("r").tint(.teal).help("Paikallinen simulaatio")
                } else {
                    if studio.mode == .simulation {
                        Button { studio.pause() } label: { Label("Tauko", systemImage: "pause.fill") }
                    } else if studio.mode == .paused {
                        Button { studio.step() } label: { Label("Askel", systemImage: "forward.frame") }
                        Button { studio.start(.simulation) } label: { Label("Jatka", systemImage: "play.fill") }
                    }
                    Button { studio.stop() } label: { Label("Pysäytä", systemImage: "stop.fill") }.tint(.orange)
                }
                Button { studio.attempt { try studio.save() } } label: {
                    Label("Tallenna", systemImage: "square.and.arrow.down")
                }.keyboardShortcut("s").buttonStyle(.borderedProminent)
                Button { openWindow(id: "service") } label: { Label("Huolto", systemImage: "rectangle.on.rectangle") }
            }.controlSize(.large).padding(.horizontal, 18).padding(.vertical, 13)
            Divider()
            HStack(spacing: 0) {
                sidebar
                Divider()
                Group {
                    switch studio.page {
                    case .graph: StudioGraph(studio: studio)
                    case .debug: StudioDebug(studio: studio)
                    case .catalog: StudioCatalog(studio: studio)
                    case .monitor: StudioMonitor(studio: studio)
                    case .alarms: StudioAlarms(studio: studio)
                    case .project: StudioVersions(studio: studio)
                    case .tool: StudioTool(launcher: launcher)
                    }
                }.frame(maxWidth: .infinity, maxHeight: .infinity)
            }
            Divider()
            HStack(spacing: 10) {
                Circle().fill(studio.mode == .idle ? Color.secondary : studio.mode == .live ? .orange : .teal)
                    .frame(width: 8, height: 8)
                Text(studio.mode.rawValue).bold()
                if studio.mode == .idle && studio.latest != nil { Text("Viimeinen näyte · " + studio.source) }
                if studio.mode == .simulation || studio.mode == .paused {
                    Text("Askel \(studio.tick)  ·  Ei laiteyhteyttä").monospacedDigit()
                }
                if !studio.overrides.isEmpty {
                    Text("Testiarvoja \(studio.overrides.count)").bold().foregroundStyle(.orange)
                }
                if !studio.failures.isEmpty { Text("\(studio.failures.count) lukuvirhettä").foregroundStyle(.orange) }
                Spacer()
                Text(studio.dirty ? "Tallentamattomia muutoksia" : studio.notice)
                Text("·  Paikallinen  /  0.9.0").foregroundStyle(.secondary)
            }.font(.caption).padding(.horizontal, 16).padding(.vertical, 9)
        }
        .sheet(isPresented: $help) { StudioHelp() }
        .sheet(isPresented: $studio.coding) { StudioCode(studio: studio) }
        .sheet(isPresented: $studio.checking) { StudioDiagnostics(studio: studio) }
        .disabled(studio.importing)
        .overlay { if studio.importing { ProgressView("Tuodaan…").padding().background(.regularMaterial, in: RoundedRectangle(cornerRadius: 12)) } }
        .alert("Studio", isPresented: Binding(get: { studio.error != nil }, set: { if !$0 { studio.error = nil } })) {
            Button("OK") { studio.error = nil }
        } message: { Text(studio.error ?? "") }
        .alert(newProject ? "Uusi projekti" : "Uusi sovellus", isPresented: $naming) {
            TextField("Nimi", text: $appName)
            Button("Peruuta", role: .cancel) {}
            Button("Luo") {
                let name = appName.trimmingCharacters(in: .whitespacesAndNewlines)
                guard !name.isEmpty else { return }
                if newProject {
                    studio.attempt { try studio.switchProject(StudioProject(name: name, diagrams: [Diagram(name: "Sovellus 1")]), saved: false) }
                } else if studio.project.diagrams.count >= 1500 {
                    studio.error = "Projektiin mahtuu 1 500 sovellusta."
                } else {
                    studio.project.diagrams.append(Diagram(name: name))
                    studio.chooseDiagram(studio.project.diagrams.count - 1)
                }
            }
        }
        .confirmationDialog("Poistetaanko \(studio.diagram.name) tästä luonnoksesta?", isPresented: $removing, titleVisibility: .visible) {
            Button("Tallenna versio ja poista sovellus", role: .destructive) {
                studio.attempt {
                    try studio.save()
                    let index = studio.diagramIndex
                    var revised = studio.project
                    revised.diagrams.remove(at: index)
                    studio.diagramIndex = 0
                    studio.project = revised
                    studio.chooseDiagram(0)
                }
            }
        }
        .onDisappear { studio.stop() }
    }

    private func addExample(_ name: String, _ source: String) {
        studio.attempt {
            let example = try Logic.compile(source, into: Diagram(name: name))
            try studio.install(example, asNew: true)
        }
    }

    private var sidebar: some View {
        VStack(alignment: .leading, spacing: 5) {
            Menu {
                Button("Uusi projekti…") { appName = ""; newProject = true; naming = true }
                Button("Lämmitysesimerkki") {
                    studio.attempt { try studio.switchProject(.demo(), saved: false) }
                }
                Divider()
                Button("Lisää PI-säätö ja lämpökäyrä") { addExample("Lämpökäyrä ja PI", Logic.heating) }
                Button("Lisää pumpun kesäpysäytys") { addExample("Kesäpysäytys", Logic.pump) }
                Divider()
                Button("Tuo kytkentä-CSV…") { studio.importFile("connections") }
                Button("Avaa varmuuskopio…") { studio.importFile("project") }
                Divider()
                ForEach(studio.projects) { project in
                    Button(project.name + " · " + project.time.formatted(date: .numeric, time: .shortened)) {
                        studio.attempt { try studio.open(project.id) }
                    }.disabled(studio.revisions.first?.id == project.id)
                }
            } label: { Label("Projektit", systemImage: "folder") }
                .controlSize(.large).disabled(studio.mode != .idle).padding(.bottom, 12)
            Text("TYÖTILA").font(.caption.bold()).foregroundStyle(.secondary).padding(.leading, 8)
            ForEach(StudioPage.allCases, id: \.self) { page in
                Button { studio.page = page } label: {
                    HStack {
                        Image(systemName: icons[page] ?? "circle").frame(width: 20)
                        Text(page.rawValue)
                        Spacer()
                    }.padding(8).contentShape(Rectangle())
                        .background(studio.page == page ? Color.accentColor.opacity(0.16) : .clear,
                                    in: RoundedRectangle(cornerRadius: 7))
                }.buttonStyle(.plain).foregroundStyle(studio.page == page ? Color.accentColor : .primary)
            }
            Divider().padding(.vertical, 10)
            HStack {
                Text("SOVELLUKSET").font(.caption.bold()).foregroundStyle(.secondary)
                Spacer()
                Button { appName = ""; newProject = false; naming = true } label: { Image(systemName: "plus") }
                    .help("Lisää sovellus")
                Button { removing = true } label: { Image(systemName: "minus") }
                    .disabled(studio.project.diagrams.count == 1).help("Poista valittu sovellus")
            }.buttonStyle(.borderless).padding(.horizontal, 7).disabled(studio.mode != .idle)
            ScrollView {
                LazyVStack(spacing: 4) {
                    ForEach(Array(studio.project.diagrams.enumerated()), id: \.element.id) { index, app in
                        Button { studio.chooseDiagram(index) } label: {
                            HStack {
                                Image(systemName: index == studio.diagramIndex ? "square.fill" : "square")
                                    .foregroundStyle(.teal).font(.caption)
                                Text(app.name).lineLimit(2)
                                Spacer()
                                Text("\(app.blocks.count)").foregroundStyle(.secondary).monospacedDigit()
                            }.padding(8).contentShape(Rectangle())
                        }.buttonStyle(.plain).help(app.name)
                    }
                }
            }.disabled(studio.mode != .idle)
            Button { help = true } label: { Label("Pikaohje", systemImage: "questionmark.circle") }
                .buttonStyle(.borderless).padding(5)
            Button { studio.importFile("connections") } label: { Label("Tuo kytkentä-CSV…", systemImage: "square.and.arrow.down") }
                .buttonStyle(.borderless).disabled(studio.mode != .idle).padding(5)
        }.padding(12).frame(width: 190).background(.bar)
    }
}

struct StudioHelp: View {
    @Environment(\.dismiss) private var dismiss
    var body: some View {
        VStack(alignment: .leading, spacing: 15) {
            HStack {
                Label("Studio 0.9  /  Pikaohje", systemImage: "questionmark.circle").font(.title2.bold())
                Spacer()
                Button("Sulje") { dismiss() }.keyboardShortcut(.defaultAction)
            }
            Divider()
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    Text("Kokeile pumpun kesäpysäytystä").font(.headline)
                    Text("Valitse Projektit → Lisää pumpun kesäpysäytys. Avaa Testaus ja aseta ulkolämpötilalle testiarvo 13. Paina Askel neljästi. Pumpun pyyntö vaihtuu arvoon 1 kolmen sekunnin kuluttua ensimmäisestä havainnosta. Aseta 17 ja paina Askel. Pyyntö palaa nollaan.")
                    Text("Piirrä tai kirjoita").font(.headline)
                    Text("Valitse Lisää lohko. Napsauta lähteen oikeaa porttia ja kohteen vasenta porttia. Voit valita tulon myös oikean reunan valikosta. Järjestä asettelee lohkot suoritusjärjestykseen.")
                    Text("Ohjelma avaa saman kaavion tekstinä. Jokainen rivi luo yhden lohkon. Esimerkki laskee säätövirheen ja rajaa lähtöpyynnön välille 0–100 %.")
                    Text("sp = CONST(36)\nt = SENSOR(34)\ne = SUB(sp, t)\np = GAIN(e, 24)\ny = OUT(p)")
                        .font(.body.monospaced()).textSelection(.enabled).padding(12)
                        .frame(maxWidth: .infinity, alignment: .leading).background(.quaternary, in: RoundedRectangle(cornerRadius: 8))
                    Text("Valitse Päivitä kaavio ja tarkista muutokset. Tunnus säilyttää olemassa olevan lohkon sidonnat. Koko projektin varmuuskopio tehdään Versiot-näkymässä.")
                    Text("Pikanäppäimet").font(.headline)
                    Text("⇧⌘E  Ohjelma      ⌘B  Tarkista      ⌘R  Simuloi      ⌘S  Tallenna versio\n⌘D  Monista      ⌥⌘Z  Kumoa kaaviossa      ⇧⌥⌘Z  Tee uudelleen")
                    Divider()
                    Text("Simulaatio suoritetaan Macilla. Pistekirjaston tiedot on tarkistettava kohteen sovellusversiosta. I/O ja trendit lukee valitut pisteet vahvistuksen jälkeen. Huolto avaa erillisen Service Pro -ikkunan, jossa voi olla myös kirjoitustoimintoja.")
                        .foregroundStyle(.secondary)
                }.fixedSize(horizontal: false, vertical: true).frame(maxWidth: .infinity, alignment: .leading)
            }
        }.padding(22).frame(width: 640, height: 525)
    }
}
