import SwiftUI
import Charts
import UniformTypeIdentifiers

struct StudioMonitor: View {
    @ObservedObject var studio: StudioSession
    @State private var confirm = false
    @State private var filter = ""

    private func exportTrend(_ series: [Sample]) {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = "Studio-trendi.csv"
        panel.allowedContentTypes = [.commaSeparatedText]
        guard panel.runModal() == .OK, let url = panel.url else { return }
        let iso = ISO8601DateFormatter()
        iso.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        let origin = studio.source == "Simulaatio" ? "simulation" : "device"
        let id = studio.block?.id.uuidString ?? ""
        let rows = series.map { "\(iso.string(from: $0.time)),\(origin),\(id),\($0.segment),\($0.value)" }
        studio.attempt {
            let text = (["time_utc,source,block_id,segment,value"] + rows).joined(separator: "\n") + "\n"
            try text.write(to: url, atomically: true, encoding: .utf8)
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 15) {
            let used = studio.liveTransports
            let network = (used["modbus"] ?? 0) + (used["ouflex"] ?? 0) > 0
            GroupBox {
                HStack {
                    Label("Laiteyhteys", systemImage: "cable.connector").bold()
                    TextField("IP-osoite", text: $studio.host).frame(maxWidth: 200)
                    if (used["modbus"] ?? 0) > 0 || used.isEmpty {
                        Text("Portti")
                        TextField("Portti", value: $studio.port, format: .number.grouping(.never)).frame(width: 65)
                        Text("ID")
                        TextField("ID", value: $studio.unit, format: .number).frame(width: 45)
                    }
                    Spacer()
                    Button("Aloita luku…") { confirm = true }
                        .disabled(used.isEmpty || (network && studio.host.isEmpty))
                }.textFieldStyle(.roundedBorder).padding(6).disabled(studio.mode != .idle)
                Text(used.isEmpty ? "Valitse seurattavat pisteet kaaviossa tai lisää ne Pistekirjastosta."
                     : Mapping.transports.compactMap { t in used[t.id].map { "\(t.name): \($0)" } }.joined(separator: " · ")
                        + ". Vain lukupyyntöjä, noin 3 s välein. USB-säätimet tunnistetaan automaattisesti; sulje Huolto-ikkunan USB-yhteys ensin.")
                    .font(.caption).foregroundStyle(.secondary).frame(maxWidth: .infinity, alignment: .leading).padding(6)
            }
            .confirmationDialog("Aloita seuranta: \(studio.liveSource(studio.diagram.blocks.compactMap(LivePoint.init)))?",
                                isPresented: $confirm, titleVisibility: .visible) {
                Button("Lue \(studio.diagram.blocks.compactMap(\.mapping).count) pistettä") { studio.start(.live) }
                Button("Peruuta", role: .cancel) {}
            } message: { Text("Tarkista kohde ja pistekartta. Studio lähettää vain lukupyyntöjä.") }
            HStack {
                Text(studio.block?.name ?? "Valitse piste").font(.title2.bold())
                if let b = studio.block { Text(studio.number(b)).font(.title2.monospacedDigit()).foregroundStyle(.teal) }
                Spacer()
                Text(studio.source).foregroundStyle(.secondary)
                if let time = studio.latest { Text(time, style: .time).monospacedDigit() }
            }
            if let b = studio.block, let series = studio.samples[b.id], !series.isEmpty {
                Chart(series) { point in
                    LineMark(x: .value("Aika", point.time), y: .value(b.unit, point.value),
                             series: .value("Jakso", point.segment)).foregroundStyle(.teal)
                    PointMark(x: .value("Aika", point.time), y: .value(b.unit, point.value))
                        .symbolSize(9).foregroundStyle(.teal)
                }.chartYScale(domain: .automatic(includesZero: false)).frame(minHeight: 140, maxHeight: 250)
            } else {
                Text("Aloita simulaatio tai luku. Valitse piste taulukosta nähdäksesi sen trendin.")
                    .foregroundStyle(.secondary).frame(maxWidth: .infinity, minHeight: 145)
                    .background(.quaternary.opacity(0.35), in: RoundedRectangle(cornerRadius: 10))
            }
            if let b = studio.block, let series = studio.samples[b.id], !series.isEmpty {
                let values = series.map(\.value)
                let mean = values.reduce(0) { $0 + $1 / Double(values.count) }
                HStack(spacing: 16) {
                    Text("Min \((values.min() ?? 0).formatted(.number.precision(.fractionLength(0...2))))")
                    Text("Keskiarvo \(mean.formatted(.number.precision(.fractionLength(0...2))))")
                    Text("Max \((values.max() ?? 0).formatted(.number.precision(.fractionLength(0...2))))")
                    Spacer()
                    Text("\(series.count) näytettä")
                    Button("Vie trendi…") { exportTrend(series) }
                }.monospacedDigit().foregroundStyle(.secondary)
            }
            HStack {
                TextField("Suodata nimellä", text: $filter).textFieldStyle(.roundedBorder).frame(width: 200)
                Spacer()
                Text("Viimeiset 300 näytettä / piste").font(.caption).foregroundStyle(.secondary)
            }
            Table(studio.diagram.blocks.filter { filter.isEmpty || $0.name.localizedCaseInsensitiveContains(filter) },
                  selection: $studio.selected) {
                TableColumn("Piste", value: \.name)
                TableColumn("Tyyppi") { b in Text(b.kind.rawValue) }
                TableColumn("I/O · 0-pohjainen") { b in Text(b.mapping?.label ?? "—") }
                TableColumn("Arvo") { b in Text(studio.number(b)).monospacedDigit() }
                TableColumn("Laatu") { b in
                    if let reason = studio.failures[b.id.uuidString] {
                        Text(reason).foregroundStyle(.orange).help(reason)
                    } else if studio.samples[b.id]?.last != nil {
                        Text(studio.mode == .idle ? "Pysäytetty" : studio.mode == .live ? "Luettu" : "Simuloitu")
                    } else { Text("Ei näytettä").foregroundStyle(.secondary) }
                }
            }.frame(minHeight: 150)
        }.padding(20)
    }
}

struct StudioAlarms: View {
    @ObservedObject var studio: StudioSession
    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Text("Hälytyshistoria").font(.title2.bold())
                Spacer()
                Button("Tuo EK1-viestiloki…") { studio.importFile("messages") }
            }
            Text("Tilanvaihdot · 500 uusinta projektissa · simulaatio ja seuranta merkitään lähteellä.")
                .foregroundStyle(.secondary)
            Table(studio.events) {
                TableColumn("Aika") { e in Text(e.time.formatted(date: .numeric, time: .standard)) }
                TableColumn("Lähde", value: \.source)
                TableColumn("Piste", value: \.name)
                TableColumn("Tila") { e in
                    Text(e.state).foregroundStyle(e.state.hasPrefix("Aktiivinen") ? Color.orange : Color.secondary)
                }
            }.overlay { if studio.events.isEmpty { Text("Ei havaittuja tilanvaihtoja.").foregroundStyle(.secondary) } }
            Text("EK1 · msgdata.dat").font(.headline)
            Text("Paikallinen esikatselu paikkajärjestyksessä. Aikajärjestystä ei tunneta.").foregroundStyle(.secondary)
            List(studio.messages, id: \.slot) { slot in
                HStack {
                    Text("#\(slot.slot) · \(String(slot.object_id))").font(.body.monospaced())
                    Text(slot.text).textSelection(.enabled)
                }
            }.frame(minHeight: 120, maxHeight: 210)
        }.padding(20)
    }
}

struct StudioVersions: View {
    @ObservedObject var studio: StudioSession
    @State private var version: URL?
    @State private var confirm = false
    @State private var differences: [String] = []
    @State private var readable = false

    func compare() {
        readable = false
        differences = []
        guard let version else { return }
        studio.attempt {
            let previous = try studio.files.load(version)
            differences = ProjectFiles.compare(previous, studio.project)
            readable = true
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Text("Projektin versiot").font(.title2.bold())
                Spacer()
                Button("Avaa varmuuskopio…") { studio.importFile("project") }
                Button("Vie varmuuskopio…") { studio.export() }
            }
            HStack {
                Text("Projekti")
                TextField("Nimi", text: $studio.project.name)
                Text("Sovellus")
                TextField("Nimi", text: $studio.project.diagrams[studio.diagramIndex].name)
            }.textFieldStyle(.roundedBorder).disabled(studio.mode != .idle)
            Text("Varmuuskopio sisältää paikallisen kaavion, porttiviitteet ja I/O-määritykset. Lokit jäävät Macille.")
                .foregroundStyle(.secondary)
            HSplitView {
                List(studio.revisions, selection: $version) { item in
                    VStack(alignment: .leading, spacing: 4) {
                        Text(item.time.formatted(date: .numeric, time: .standard)).monospacedDigit()
                        Text(item.name).foregroundStyle(.secondary).font(.caption)
                    }.padding(.vertical, 4)
                }.frame(minWidth: 190, idealWidth: 225, maxWidth: 300)
                VStack(alignment: .leading, spacing: 12) {
                    Text("Valittu versio → nykyinen luonnos").font(.headline)
                    if readable {
                        if differences.isEmpty { Text("Ei muutoksia.") }
                        List(differences.indices, id: \.self) { i in Text(differences[i]).textSelection(.enabled) }
                    } else { Text("Tallenna versio ja valitse se vertailuun.").foregroundStyle(.secondary) }
                    Spacer()
                    Button("Palauta valittu versio…") { confirm = true }
                        .disabled(!readable || studio.mode != .idle)
                }.padding().frame(minWidth: 360, maxWidth: .infinity, alignment: .leading)
            }
            Button("Näytä projektikansio Finderissa") { NSWorkspace.shared.open(studio.files.root) }.buttonStyle(.link)
        }.padding(20)
        .onChange(of: version) { _, _ in compare() }
        .onChange(of: studio.project) { _, _ in compare() }
        .confirmationDialog("Palautetaanko paikallinen versio?", isPresented: $confirm, titleVisibility: .visible) {
            Button("Varmuuskopioi nykyinen ja palauta") {
                if let version { studio.attempt { try studio.restore(version) } }
            }
        } message: { Text("Palautus tekee uuden version. Säätimeen ei muodosteta yhteyttä.") }
    }
}

@MainActor
final class ToolSession: ObservableObject {
    @Published var tool: WineTool
    @Published var message = ""
    @Published var running = false
    private var child: Process?
    private let defaults = UserDefaults.standard

    init() {
        tool = WineTool.detect(prefix: defaults.string(forKey: "studio.prefix") ?? "",
                               wine: defaults.string(forKey: "studio.wine") ?? "",
                               manager: defaults.string(forKey: "studio.manager") ?? "")
    }

    func choose(_ type: String) {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = type == "prefix"
        panel.canChooseFiles = !panel.canChooseDirectories
        panel.showsHiddenFiles = true
        panel.treatsFilePackagesAsDirectories = true
        guard panel.runModal() == .OK, let url = panel.url else { return }
        switch type {
        case "wine": tool.wine = url.path
        case "prefix": tool = WineTool.detect(prefix: url.path, wine: tool.wine)
        default:
            var parent = url.deletingLastPathComponent()
            while parent.lastPathComponent != "drive_c", parent.path != "/" {
                parent = parent.deletingLastPathComponent()
            }
            let prefix = parent.deletingLastPathComponent().path
            guard WineTool.validManager(url.path, prefix: prefix) else {
                message = "Valitse ProjectManager.exe Wine-ympäristöön asennetun Ouflex Toolin kansiosta."
                return
            }
            tool.prefix = prefix
            tool.manager = url.path
        }
        remember()
    }

    func remember() {
        message = ""
        defaults.set(tool.wine, forKey: "studio.wine")
        defaults.set(tool.prefix, forKey: "studio.prefix")
        defaults.set(tool.manager, forKey: "studio.manager")
    }

    func launch(project: URL?) {
        do {
            let process = try tool.launch(project: project)
            child = process
            running = true
            message = "Käynnistyspyyntö lähetetty. Tarkista erillinen Wine-ikkuna."
            process.terminationHandler = { [weak self] result in
                let status = result.terminationStatus
                Task { @MainActor in
                    self?.message = "Wine-prosessi päättyi · koodi \(status)."
                    self?.running = false
                    self?.child = nil
                }
            }
        } catch { message = error.localizedDescription }
    }

    func stop() {
        if let child, child.isRunning { child.terminate() }
    }
}

struct StudioTool: View {
    @ObservedObject var launcher: ToolSession
    @State private var confirm = false
    @State private var confirmStop = false
    @State private var project: URL?

    private func path(_ label: String, _ path: String, key: String) -> some View {
        HStack {
            VStack(alignment: .leading, spacing: 6) {
                Text(label).font(.headline)
                Text(path.isEmpty ? "Ei löytynyt" : path).textSelection(.enabled).foregroundStyle(.secondary)
                    .lineLimit(3).truncationMode(.middle)
            }
            Spacer()
            Button("Valitse…") { launcher.choose(key) }
        }.padding(10)
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Label("OuflexTool · kokeellinen Wine-käynnistys", systemImage: "macwindow").font(.title2.bold())
                Text("Studio avaa alkuperäisen Project Managerin ilman komentorivivalintoja. Oumanin lisenssiehdot ja aktivointi säilyvät. Ohjelma toimii omassa ikkunassaan.")
                GroupBox {
                    path("Wine", launcher.tool.wine, key: "wine")
                    Divider()
                    path("Wine-ympäristö", launcher.tool.prefix, key: "prefix")
                    Divider()
                    path("Project Manager", launcher.tool.manager, key: "manager")
                }.disabled(launcher.running)
                HStack {
                    Button("Tunnista uudelleen") {
                        launcher.tool = WineTool.detect()
                        launcher.remember()
                    }.disabled(launcher.running)
                    if launcher.running {
                        Button("Pysäytä Wine-prosessi…") { confirmStop = true }
                    } else {
                        Button("Käynnistä OuflexTool…") { project = nil; confirm = true }.buttonStyle(.borderedProminent)
                            .disabled(launcher.tool.manager.isEmpty || launcher.tool.wine.isEmpty)
                    }
                    Button("Avaa .flprj…") {
                        let panel = NSOpenPanel()
                        panel.allowedContentTypes = [UTType(filenameExtension: "flprj") ?? .data]
                        panel.allowsMultipleSelection = false
                        guard panel.runModal() == .OK, let file = panel.url else { return }
                        project = file
                        confirm = true
                    }.disabled(launcher.running || launcher.tool.manager.isEmpty || launcher.tool.wine.isEmpty)
                }
                Text("Projektin avaus käyttää valitun Wine-ympäristön tiedostokytkentää. Avaa vain luotettavia .flprj-tiedostoja. Et voi muuntaa Studio-projektia OuflexToolin muotoon.")
                    .font(.caption).foregroundStyle(.secondary)
                if !launcher.message.isEmpty { Text(launcher.message).bold() }
                Divider()
                Label("Varmennettu paikallisesti", systemImage: "checkmark.circle").font(.headline)
                Text("Kaavion muokkaus, Open-HVACin kytkentä-CSV, projektiversiot ja paikallinen palautus.")
                Label("Kokeellinen", systemImage: "flask").font(.headline).foregroundStyle(.orange)
                Text("Laitesidonnat, EK1-tulkinta ja yksinkertaistettu simulaatio. M1-testissä OuflexTool 2.13.6:n asennus keskeytyi Wine 11.0:ssa ja 11.23:ssa. Tiedostojen löytyminen ei varmista käyttökelpoisuutta.")
                HStack {
                    Link("Oumanin tuotesivu", destination: URL(string: "https://ouman.fi/tuote/ouman-ouflex/ouflex-tool-ohjelmointityokalu/")!)
                    Link("Oumanin lataushakemisto", destination: URL(string: "https://ouflextool.ouman.net/downloads/Info/Old%20Ouflex%20Tool/")!)
                }
            }.frame(maxWidth: 760, alignment: .leading).padding(28)
        }.frame(maxWidth: .infinity)
        .confirmationDialog("Avaa ulkoinen OuflexTool?", isPresented: $confirm, titleVisibility: .visible) {
            Button("Käynnistä") { launcher.launch(project: project) }
        } message: {
            Text((project.map { "Wine avaa tiedoston " + $0.lastPathComponent + " rekisteröidyllä sovelluksella. " } ?? "") +
                 "Ulkoinen ohjelma voi muuttaa laitteita. Käytä sitä vain omilla käyttöoikeuksillasi.")
        }
        .confirmationDialog("Pysäytetäänkö käynnistetty prosessi?", isPresented: $confirmStop, titleVisibility: .visible) {
            Button("Pysäytä", role: .destructive) { launcher.stop() }
        } message: { Text("Tallentamattomat OuflexTool-muutokset voivat kadota.") }
    }
}
