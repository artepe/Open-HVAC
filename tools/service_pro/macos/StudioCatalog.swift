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
        DeviceProfile(name: "EH-800", transport: "USB service port", availability: ""),
        DeviceProfile(name: "EH-800B", transport: "USB service port", availability: ""),
        DeviceProfile(name: "EH-201/V", transport: "USB / RS-232", availability: "The EH-201/V native serial protocol is not implemented yet. The device does not use Modbus registers."),
        DeviceProfile(name: "EH-201/L", transport: "MODBUS-200", availability: "There is no point map for the EH-201/L yet. Addresses depend on the MODBUS-200 gateway."),
        DeviceProfile(name: "EH-203", transport: "MODBUS-200", availability: ""),
        DeviceProfile(name: "A203", transport: "Modbus TCP / RTU", availability: ""),
        DeviceProfile(name: "S203", transport: "Modbus TCP / RTU · USB", availability: ""),
        DeviceProfile(name: "C203", transport: "Modbus TCP / RTU · USB", availability: ""),
        DeviceProfile(name: "Ouflex", transport: "Modbus TCP 502 / RPC", availability: "")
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
                Label("Point library", systemImage: "books.vertical").font(.title2.bold())
                Spacer()
                Text(currentDevice.transport).font(.callout.monospaced()).foregroundStyle(.secondary)
            }
            Text("Choose the exact device model first. The address map appears only for a supported version.")
                .foregroundStyle(.secondary)
            HStack {
                Picker("Device", selection: $device) {
                    ForEach(devices) { Text($0.name).tag($0.id) }
                }.frame(width: 190)
                Picker("Software version", selection: $profile) {
                    ForEach(Array(Set(points.map(\.profile)).filter { $0.hasPrefix(currentDevice.name + " · ") }).sorted(), id: \.self) { Text($0).tag($0) }
                    if points.isEmpty { Text("No built-in map").tag("") }
                }.frame(width: 235).disabled(!currentDevice.available)
                TextField("Search by name, group or address", text: $query).textFieldStyle(.roundedBorder)
                Text("\(rows.count) points").foregroundStyle(.secondary)
            }
            if !currentDevice.available {
                VStack(spacing: 10) {
                    ContentUnavailableView(currentDevice.name + " · device profile", systemImage: "info.circle",
                        description: Text(currentDevice.availability))
                    if currentDevice.name.hasPrefix("EH-800") {
                        Button("Open the EH-800 service view") { openWindow(id: "service") }
                            .buttonStyle(.borderedProminent)
                    }
                }.frame(minHeight: 140)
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
                if ["EH-800", "EH-800B", "S203", "C203", "Ouflex"].contains(currentDevice.name) {
                    Button("Names and images…") { openWindow(id: "service") }
                        .help("Controller display names and images are changed in the Service window.")
                }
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
