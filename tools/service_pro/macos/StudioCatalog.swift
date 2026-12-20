import SwiftUI

struct CatalogPoint: Identifiable, Decodable {
    let profile, name, key, group, unit: String
    let mapping: Mapping
    var id: String { "\(profile)/\(mapping.transport)/\(mapping.function)/\(mapping.address)/\(mapping.reference)" }

    static func load(_ resources: URL) throws -> [Self] {
        let data = try Data(contentsOf: resources.appendingPathComponent("Studio/catalog.json"))
        return try JSONDecoder().decode([Self].self, from: data)
    }

    func block() -> Block {
        Block(name: name, kind: .sensor, x: 0, y: 0, unit: unit, mapping: mapping, profile: profile)
    }
}

struct StudioCatalog: View {
    struct DeviceProfile: Identifiable {
        let name, transport, availability: String
        var id: String { name }
        var available: Bool { availability.isEmpty }
    }

    private let devices = [
        DeviceProfile(name: "EH-800", transport: "USB-huoltoliitäntä", availability: ""),
        DeviceProfile(name: "EH-800B", transport: "USB-huoltoliitäntä", availability: ""),
        DeviceProfile(name: "EH-201/V", transport: "USB / RS-232", availability: "EH-201/V:n omaa sarjaprotokollaa ei ole vielä toteutettu. Laite ei käytä Modbus-rekistereitä."),
        DeviceProfile(name: "EH-201/L", transport: "MODBUS-200", availability: "EH-201/L:lle ei ole vielä pistekarttaa. Osoitteet riippuvat MODBUS-200-yhdyskäytävästä."),
        DeviceProfile(name: "EH-203", transport: "MODBUS-200", availability: ""),
        DeviceProfile(name: "A203", transport: "Modbus TCP / RTU", availability: ""),
        DeviceProfile(name: "S203", transport: "Modbus TCP / RTU · USB", availability: ""),
        DeviceProfile(name: "C203", transport: "Modbus TCP / RTU · USB", availability: ""),
        DeviceProfile(name: "Ouflex", transport: "Modbus TCP 502 · ID 9 / RPC", availability: "")
    ]

    @ObservedObject var studio: StudioSession
    @Environment(\.openWindow) private var openWindow
    @State private var points = [CatalogPoint]()
    @State private var profile = ""
    @State private var device = ""
    @State private var query = ""
    @State private var selection: String?

    private var filtered: [CatalogPoint] {
        points.filter { p in
            p.profile == profile && (query.isEmpty ||
                [p.name, p.key, p.group, p.mapping.reference]
                .contains { $0.localizedCaseInsensitiveContains(query) })
        }
    }

    var body: some View {
        let currentDevice = devices.first { device.isEmpty ? $0.id == "C203" : $0.id == device } ?? devices[5]
        let rows = filtered
        let point = rows.first { $0.id == selection }
        let conflict = studio.diagram.blocks.contains { $0.profile != nil && $0.profile != profile }
        return VStack(alignment: .leading, spacing: 14) {
            HStack {
                Label("Pistekirjasto", systemImage: "books.vertical").font(.title2.bold())
                Spacer()
                Text(currentDevice.transport).font(.callout.monospaced()).foregroundStyle(.secondary)
            }
            Text("Valitse laitteen tarkka malli ensin. Osoitekartta tulee näkyviin vain tuetulle laiteversiolle.")
                .foregroundStyle(.secondary)
            HStack {
                Picker("Laite", selection: $device) {
                    ForEach(devices) { Text($0.name).tag($0.id) }
                }.frame(width: 190)
                Picker("Ohjelmistoversio", selection: $profile) {
                    ForEach(Array(Set(points.map(\.profile)).filter { $0.hasPrefix(currentDevice.name + " · ") }).sorted(), id: \.self) { Text($0).tag($0) }
                    if points.isEmpty { Text("Ei sisäistä karttaa").tag("") }
                }.frame(width: 235).disabled(!currentDevice.available)
                TextField("Hae nimellä, ryhmällä tai osoitteella", text: $query).textFieldStyle(.roundedBorder)
                Text("\(rows.count) pistettä").foregroundStyle(.secondary)
            }
            if !currentDevice.available {
                VStack(spacing: 10) {
                    ContentUnavailableView(currentDevice.name + " · laiteprofiili", systemImage: "info.circle",
                        description: Text(currentDevice.availability))
                    if currentDevice.name.hasPrefix("EH-800") {
                        Button("Avaa EH-800-huoltonäkymä") { openWindow(id: "service") }
                            .buttonStyle(.borderedProminent)
                    }
                }.frame(minHeight: 140)
            } else {
            Table(rows, selection: $selection) {
                TableColumn("Nimi", value: \.name).width(min: 155, ideal: 245)
                TableColumn("Ryhmä", value: \.group)
                TableColumn("Osoite") { Text($0.mapping.reference).monospacedDigit() }.width(min: 70, ideal: 90)
                TableColumn("Muoto") { Text($0.mapping.source == nil ? $0.mapping.format.uppercased() : "USB/RPC") }.width(65)
                TableColumn("Jakaja") { Text($0.mapping.divisor.formatted()) }.width(55)
                TableColumn("Yksikkö", value: \.unit).width(62)
            }
            }
            HStack {
                VStack(alignment: .leading, spacing: 4) {
                    Text(point?.name ?? "Valitse piste taulukosta").bold().lineLimit(1)
                    if let point { Text(point.key).font(.caption.monospaced()).lineLimit(1).textSelection(.enabled) }
                }
                Spacer()
                if ["EH-800", "EH-800B", "S203", "C203", "Ouflex"].contains(currentDevice.name) {
                    Button("Nimet ja kuvat…") { openWindow(id: "service") }
                        .help("Säätimen näyttönimet ja kuvat muutetaan Huolto-ikkunassa.")
                }
                Button("Lisää mittaus kaavioon") {
                    guard let point else { return }
                    if point.profile.hasPrefix("Ouflex") && point.mapping.source == nil && studio.unit == 1 {
                        studio.port = 502
                        studio.unit = 9 // Ouflex answers Modbus TCP only as unit 9
                    }
                    studio.appendBlock(point.block())
                }
                    .buttonStyle(.borderedProminent).disabled(point == nil || studio.mode != .idle || conflict)
            }
            if conflict {
                Label("Sovelluksessa on jo eri laiteprofiili. Luo uusi sovellus sivupalkista.", systemImage: "exclamationmark.triangle")
                    .foregroundStyle(.orange)
            } else {
                Text("Modbus-osoitteet ovat nollapohjaisia ja 32-bittisissä pisteissä ylempi sana luetaan ensin. USB-pisteet (olio/ominaisuus, M = mittaus) luetaan huoltoliitännästä. Tarkista piirien käyttötila säätimeltä.")
                    .font(.caption).foregroundStyle(.secondary)
            }
        }.padding(22)
            .onChange(of: device) { _, selected in
                profile = points.first(where: { $0.profile.hasPrefix(selected + " · ") })?.profile ?? ""
                selection = nil
            }
            .onAppear {
                studio.attempt {
                    points = try CatalogPoint.load(studio.worker.resources)
                    device = studio.diagram.blocks.compactMap(\.profile).first
                        .flatMap { selected in devices.first(where: { selected.hasPrefix($0.name + " · ") })?.id }
                        ?? "C203"
                    profile = studio.diagram.blocks.compactMap(\.profile).first
                        ?? points.first(where: { $0.profile.hasPrefix(device + " · ") })?.profile ?? ""
                }
            }
    }
}
