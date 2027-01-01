import SwiftUI

struct CatalogPoint: Identifiable, Decodable {
    let profile, name, key, group, unit: String
    let mapping: Mapping
    var id: String { "\(profile)/\(mapping.transport)/\(mapping.function)/\(mapping.address)/\(mapping.reference)" }

    static func load(_ resources: URL) throws -> [Self] {
        let data = try Data(contentsOf: resources.appendingPathComponent("Studio/catalog.json"))
        return try JSONDecoder().decode([Self].self, from: data)
    }

    func matches(_ terms: [Substring]) -> Bool {
        terms.allSatisfy { term in
            [name, key, group, mapping.reference, unit].contains { $0.localizedStandardContains(String(term)) }
        }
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
        DeviceProfile(name: "EH-800", transport: "USB service port", availability: ""),
        DeviceProfile(name: "EH-800B", transport: "USB service port", availability: ""),
        DeviceProfile(name: "EH-201/V", transport: "USB / RS-232", availability: "The EH-201/V native serial protocol is not implemented yet. The device does not use Modbus registers."),
        DeviceProfile(name: "EH-201/L", transport: "MODBUS-200", availability: "There is no point map for the EH-201/L yet. Addresses depend on the MODBUS-200 gateway."),
        DeviceProfile(name: "EH-203", transport: "MODBUS-200 · RS-232", availability: ""),
        DeviceProfile(name: "A203", transport: "Modbus TCP / RTU", availability: ""),
        DeviceProfile(name: "S203", transport: "Modbus TCP / RTU · USB", availability: ""),
        DeviceProfile(name: "C203", transport: "Modbus TCP / RTU · USB", availability: ""),
        DeviceProfile(name: "Ouflex", transport: "Modbus TCP 502 / RPC", availability: "")
    ]

    @ObservedObject var studio: StudioSession
    @Environment(\.openWindow) private var openWindow
    @State private var points = [CatalogPoint]()
    @State private var profile = ""
    @State private var device = "C203"
    @FocusState private var searching: Bool
    @State private var query = ""
    @State private var selection: String?

    private var profiles: [String] {
        Set(points.map(\.profile).filter { $0.hasPrefix(device + " · ") }).sorted()
    }

    private var filtered: [CatalogPoint] {
        let terms = query.split(whereSeparator: \.isWhitespace)
        return points.filter { $0.profile == profile && $0.matches(terms) }
    }

    var body: some View {
        let currentDevice = devices.first { $0.id == device } ?? devices[0]
        let versions = profiles
        let rows = filtered
        let point = rows.first { $0.id == selection }
        let conflict = studio.diagram.blocks.contains { $0.profile != nil && $0.profile != profile }
        return VStack(alignment: .leading, spacing: 14) {
            HStack {
                Label("Point library", systemImage: "books.vertical").font(.title2.bold())
                Spacer()
                Text(currentDevice.transport).font(.callout.monospaced()).foregroundStyle(.secondary)
            }
            Text("Choose the exact device model first. The address map appears only for a supported version.")
                .foregroundStyle(.secondary)
            HStack {
                Picker("Device", selection: Binding(get: { device }, set: { value in
                    device = value
                    profile = profiles.first ?? ""
                    query = ""
                    selection = nil
                })) {
                    ForEach(devices) { Text($0.name).tag($0.id) }
                }.frame(width: 190)
                Picker("Software version", selection: $profile) {
                    ForEach(versions, id: \.self) { Text($0).tag($0) }
                    if versions.isEmpty { Text("No built-in map").tag("") }
                }.frame(width: 235).disabled(versions.isEmpty)
                HStack(spacing: 5) {
                    Button { searching = true } label: { Image(systemName: "magnifyingglass") }
                        .keyboardShortcut("f").help("Search points")
                    TextField("Name, group, address or unit", text: $query).focused($searching).textFieldStyle(.plain)
                        .onExitCommand { query = "" }
                    if !query.isEmpty {
                        Button { query = ""; searching = true } label: { Image(systemName: "xmark.circle.fill") }.help("Clear search")
                    }
                }.buttonStyle(.borderless).padding(6).background(.quaternary, in: RoundedRectangle(cornerRadius: 7))
                Text("\(rows.count) points").foregroundStyle(.secondary).monospacedDigit()
            }
            if !currentDevice.available {
                VStack(spacing: 10) {
                    ContentUnavailableView(currentDevice.name + " · device profile", systemImage: "info.circle",
                        description: Text(currentDevice.availability))
                    #if !STUDIO_STANDALONE
                    if currentDevice.name.hasPrefix("EH-800") {
                        Button("Open the EH-800 service view") { openWindow(id: "service") }
                            .buttonStyle(.borderedProminent)
                    }
                    #endif
                }.frame(minHeight: 140)
            } else if versions.isEmpty {
                ContentUnavailableView("No point map", systemImage: "books.vertical",
                    description: Text("Build Studio with the point map for this controller."))
            } else if rows.isEmpty {
                ContentUnavailableView.search(text: query)
            } else {
            Table(rows, selection: $selection) {
                TableColumn("Name", value: \.name).width(min: 155, ideal: 245)
                TableColumn("Group", value: \.group)
                TableColumn("Address") { Text($0.mapping.reference).monospacedDigit() }.width(min: 70, ideal: 90)
                TableColumn("Format") { Text($0.mapping.source == nil ? $0.mapping.format.uppercased() : "USB/RPC") }.width(65)
                TableColumn("Divisor") { Text($0.mapping.divisor.formatted()) }.width(55)
                TableColumn("Unit", value: \.unit).width(62)
            }
            }
            HStack {
                VStack(alignment: .leading, spacing: 4) {
                    Text(point?.name ?? "Choose a point in the table").bold().lineLimit(1)
                    if let point { Text(point.key).font(.caption.monospaced()).lineLimit(1).textSelection(.enabled) }
                }
                Spacer()
                if currentDevice.name == "EH-203" {
                    Button("Avaa EH-203-emulaattori") { studio.page = .eh203 }
                }
                #if !STUDIO_STANDALONE
                if ["EH-800", "EH-800B", "S203", "C203", "Ouflex"].contains(currentDevice.name) {
                    Button("Names and images…") { openWindow(id: "service") }
                        .help("Controller display names and images are changed in the Service window.")
                }
                #endif
                Button("Add measurement to diagram") {
                    guard let point else { return }
                    if point.profile.hasPrefix("Ouflex · EK1") && point.mapping.source == nil && studio.unit == 1 {
                        studio.port = 502
                        studio.unit = 9 // The unit ID belongs to the application: 9 with EK1, 1 from the factory.
                    }
                    studio.appendBlock(point.block())
                }
                    .buttonStyle(.borderedProminent).disabled(point == nil || studio.mode != .idle || conflict)
            }
            if conflict {
                Label("The application already uses another device profile. Create a new application in the sidebar.", systemImage: "exclamationmark.triangle")
                    .foregroundStyle(.orange)
            } else {
                Text("Modbus addresses are zero-based, and 32-bit points read the upper word first. USB points (object/property, M = measurement) are read from the service port. Check the circuits' operating mode on the controller.")
                    .font(.caption).foregroundStyle(.secondary)
            }
        }.padding(22)
            .onChange(of: profile) { _, _ in selection = nil }
            .onAppear {
                studio.attempt {
                    points = try CatalogPoint.load(studio.worker.resources)
                    device = studio.diagram.blocks.compactMap(\.profile).first
                        .flatMap { selected in devices.first(where: { selected.hasPrefix($0.name + " · ") })?.id }
                        ?? "C203"
                    let previous = studio.diagram.blocks.compactMap(\.profile).first
                    profile = profiles.first(where: { $0 == previous }) ?? profiles.first ?? ""
                }
            }
    }
}
