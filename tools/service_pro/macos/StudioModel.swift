import Foundation

struct StudioError: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}

struct Pin: Codable, Equatable {
    let application, period, block, port, type: String
    let object, property, index: UInt32
    let name: String
    var reference: String { "\(object)/\(property)/\(index)" }
}

struct Mapping: Codable, Equatable {
    var function = 3
    var address = 0
    var format = "u16"
    var divisor = 1.0
    /// nil = Modbus TCP, "ouflex" = Ouflex RPC (network), "ouflexc" = C203 / S203 USB,
    /// "eh800" = EH-800 / EH-800B USB (address = measurement, property = GET PROPERTY id).
    var source: String?
    var object: Int?
    var property: Int?

    static let transports: [(id: String, name: String)] = [
        ("modbus", "Modbus TCP"), ("ouflex", "Ouflex · network (RPC)"),
        ("ouflexc", "C203 / S203 · USB"), ("eh800", "EH-800 · USB")
    ]
    static let eh800Secret = [401, 402, 405]

    var transport: String { source ?? "modbus" }
    var networked: Bool { ["modbus", "ouflex"].contains(transport) }
    private var scale: String { divisor == 1 ? "" : " / \(divisor.formatted())" }
    var reference: String {
        switch transport {
        case "ouflex", "ouflexc": return "\(object ?? 0)/\(property ?? 85)"
        case "eh800": return property.map { "#\($0)" } ?? "M\(address + 1)"
        default: return String(address)
        }
    }
    var label: String {
        switch transport {
        case "ouflex": return "Ouflex RPC · \(reference)" + scale
        case "ouflexc": return "USB 203 · \(reference)" + scale
        case "eh800": return "EH-800 USB · " + (property.map { "parameter \($0)" } ?? "measurement \(address + 1)") + scale
        default: return "FC0\(function) · \(address) · \(format) / \(divisor.formatted())"
        }
    }

    init(function: Int = 3, address: Int = 0, format: String = "u16", divisor: Double = 1,
         source: String? = nil, object: Int? = nil, property: Int? = nil) {
        self.function = function
        self.address = address
        self.format = format
        self.divisor = divisor
        self.source = source == "modbus" ? nil : source
        self.object = object
        self.property = property
    }

    static func fresh(_ transport: String) -> Mapping {
        switch transport {
        case "ouflex": return Mapping(source: "ouflex", object: 0, property: 85)
        case "ouflexc": return Mapping(source: "ouflexc", object: 1, property: 85)
        case "eh800": return Mapping(source: "eh800")
        default: return Mapping()
        }
    }

    var valid: Bool {
        guard divisor > 0, divisor <= 1e9 else { return false }
        switch transport {
        case "modbus":
            return object == nil && property == nil && (1...4).contains(function) && (0...65535).contains(address)
                && ["u16", "i16", "i32", "u32", "ek1"].contains(format)
                && (!format.hasSuffix("32") || address < 65535)
                && (function >= 3 || (format == "u16" && divisor == 1))
                && (format != "ek1" || divisor == 1)
        case "ouflex":
            return format != "ek1" && (0...0xFFFF_FFFF).contains(object ?? -1) && (0...0xFFFF_FFFF).contains(property ?? 85)
        case "ouflexc":
            return format != "ek1" && (1...65535).contains(object ?? 0) && (1...65535).contains(property ?? 85)
        case "eh800":
            if let p = property { return format != "ek1" && (1...1023).contains(p) && !Self.eh800Secret.contains(p) }
            return format != "ek1" && (0...63).contains(address)
        default:
            return false
        }
    }
}

enum BlockType: String, Codable, CaseIterable {
    case seconds = "Seconds"
    case sensor = "Sensor", target = "Setpoint", difference = "Difference"
    case gain = "Gain", output = "Output", alarm = "High limit", imported = "CSV block"

    case sum = "Sum", product = "Product", divide = "Divide", minimum = "Minimum", maximum = "Maximum"
    case greater = "Greater than", and = "AND", or = "OR", not = "NOT", select = "Select"
    case clamp = "Limit", hysteresis = "Hysteresis", delay = "On delay", pi = "PI controller"

    /// Type names saved by Studio 0.9–0.11, whose interface was Finnish. Older projects still open.
    static let legacy: [String: Self] = [
        "Sekunnit": .seconds, "Mittaus": .sensor, "Asetusarvo": .target, "Erotus": .difference, "Vahvistus": .gain,
        "Lähtö": .output, "Yläraja": .alarm, "CSV-lohko": .imported, "Summa": .sum, "Tulo": .product,
        "Jakolasku": .divide, "Minimi": .minimum, "Maksimi": .maximum, "Suurempi kuin": .greater,
        "JA": .and, "TAI": .or, "EI": .not, "Valinta": .select, "Rajaus": .clamp,
        "Hystereesi": .hysteresis, "Vetohidastus": .delay, "PI-säädin": .pi
    ]
    /// Input port names saved by Studio 0.9–0.11.
    static let legacyPorts = ["Tulo": "Input", "Ehto": "Condition", "Tosi": "True", "Epätosi": "False", "Virhe": "Error"]

    init(from decoder: Decoder) throws {
        let raw = try decoder.singleValueContainer().decode(String.self)
        guard let kind = Self(rawValue: raw) ?? Self.legacy[raw] else {
            throw DecodingError.dataCorrupted(.init(codingPath: decoder.codingPath, debugDescription: "Unknown block type \(raw)"))
        }
        self = kind
    }

    var inputs: [String] {
        switch self {
        case .sensor, .target, .seconds, .imported: return []
        case .difference: return ["A (+)", "B (−)"]
        case .sum, .product, .divide, .minimum, .maximum, .greater, .and, .or: return ["A", "B"]
        case .select: return ["Condition", "True", "False"]
        case .pi: return ["Error"]
        default: return ["Input"]
        }
    }

    var parameters: [String] {
        switch self {
        case .sensor: return ["Mean"]
        case .target: return ["Value"]
        case .alarm: return ["Alarm limit"]
        case .gain: return ["Factor"]
        case .delay: return ["Delay (s)"]
        case .clamp, .hysteresis: return ["Low limit", "High limit"]
        case .pi: return ["Kp", "Ki (1/s)"]
        default: return []
        }
    }

    var code: String {
        switch self {
        case .seconds: return "SECOND"
        case .sensor: return "SENSOR"
        case .target: return "CONST"
        case .difference: return "SUB"
        case .gain: return "GAIN"
        case .output: return "OUT"
        case .alarm: return "ALARM"
        case .sum: return "ADD"
        case .product: return "MUL"
        case .divide: return "DIV"
        case .minimum: return "MIN"
        case .maximum: return "MAX"
        case .greater: return "GT"
        case .and: return "AND"
        case .or: return "OR"
        case .not: return "NOT"
        case .select: return "SEL"
        case .clamp: return "LIMIT"
        case .hysteresis: return "HYST"
        case .delay: return "TON"
        case .pi: return "PI"
        case .imported: return "CSV"
        }
    }

    var hint: String {
        switch self {
        case .seconds: return "Simulated seconds from 0 to 59. Wraps after one minute."
        case .sensor: return "The measurement varies ±2 around the mean."
        case .target: return "Local constant or setpoint."
        case .difference: return "A − B"
        case .gain: return "Input × factor"
        case .output: return "Limits the request to 0–100 %."
        case .alarm: return "Alarms when the input exceeds the limit."
        case .sum: return "A + B"
        case .product: return "A × B"
        case .divide: return "A / B. Division by zero stops the run."
        case .minimum: return "The smaller of A and B."
        case .maximum: return "The larger of A and B."
        case .greater: return "1 when A > B, otherwise 0."
        case .and: return "Both inputs are non-zero."
        case .or: return "At least one input is non-zero."
        case .not: return "1 when the input is zero."
        case .select: return "A non-zero condition selects the True input."
        case .clamp: return "Limits the value between the low and high limits."
        case .hysteresis: return "On at the high limit, off at the low limit. Starts off."
        case .delay: return "Switches on after the delay. A zero input resets the timer."
        case .pi: return "PI, 1 s step, output 0–100 %, anti-windup."
        case .imported: return "CSV reference without calculation logic."
        }
    }

    var symbol: String {
        switch self {
        case .sensor: return "thermometer.medium"
        case .seconds: return "clock"
        case .target: return "scope"
        case .difference: return "minus.circle"
        case .gain, .product: return "multiply.circle"
        case .output: return "arrow.right.square"
        case .alarm: return "bell"
        case .imported: return "square.stack.3d.up"
        case .sum: return "plus.circle"
        case .divide: return "divide.circle"
        case .minimum: return "arrow.down.to.line"
        case .maximum: return "arrow.up.to.line"
        case .pi: return "dial.medium"
        case .hysteresis: return "arrow.triangle.2.circlepath"
        case .delay: return "timer"
        case .clamp: return "slider.horizontal.3"
        case .greater: return "greaterthan"
        case .select: return "arrow.triangle.branch"
        default: return "switch.2"
        }
    }

    static let groups: [(String, [Self])] = [
        ("Points", [.sensor, .target, .seconds, .output, .alarm]),
        ("Control", [.pi, .hysteresis, .delay, .clamp, .gain]),
        ("Arithmetic", [.sum, .difference, .product, .divide, .minimum, .maximum]),
        ("Logic", [.greater, .and, .or, .not, .select])
    ]
}

struct Block: Identifiable, Codable, Equatable {
    var id = UUID()
    var name: String
    var kind: BlockType
    var x, y: Double
    var unit = ""
    var parameter = 0.0
    var inputs = [String: UUID]()
    var mapping: Mapping?
    var pins = [Pin]()
    var second: Double?
    var tag: String?
    var profile: String?

    var upper: Double { second ?? (kind == .pi ? 0.1 : 100) }
    var arguments: [Double] { Array([parameter, upper].prefix(kind.parameters.count)) }

    var parameterError: String? {
        if !parameter.isFinite || !upper.isFinite { return "The value must be finite." }
        switch kind {
        case .clamp, .hysteresis:
            if parameter >= upper { return "The low limit must be below the high limit." }
        case .delay:
            if !(0...86400).contains(parameter) || parameter.rounded() != parameter {
                return "Enter the delay in whole seconds, 0–86,400."
            }
        default: break
        }
        return nil
    }
}

struct Diagram: Identifiable, Codable, Equatable {
    var id = UUID()
    var name: String
    var blocks: [Block] = []

    mutating func remove(_ id: UUID) {
        blocks.removeAll { $0.id == id }
        for i in blocks.indices { blocks[i].inputs = blocks[i].inputs.filter { $0.value != id } }
    }

    // Shared references indicate a relationship only. Never infer a driver from a type number.
    var sharedReferences: [String: [UUID]] {
        var result: [String: [UUID]] = [:]
        for b in blocks {
            for ref in Set(b.pins.filter { $0.object != 0 }.map(\.reference)) {
                result[ref, default: []].append(b.id)
            }
        }
        return result.filter { $0.value.count > 1 }
    }

    func ordered() throws -> [Block] {
        let byID = Dictionary(grouping: blocks, by: \.id)
        var pending = [UUID: Int](), destinations = [UUID: [UUID]](), queue = [Block]()
        for b in blocks {
            guard byID[b.id]?.count == 1, b.inputs.allSatisfy({
                b.kind.inputs.contains($0.key) && byID[$0.value] != nil
            }) else { throw StudioError("Invalid block ID or connection.") }
            pending[b.id] = b.inputs.count
            if b.inputs.isEmpty { queue.append(b) }
            for id in b.inputs.values { destinations[id, default: []].append(b.id) }
        }
        var i = 0
        while i < queue.count {
            for target in destinations[queue[i].id, default: []] {
                pending[target, default: 0] -= 1
                if pending[target] == 0, let next = byID[target]?.first { queue.append(next) }
            }
            i += 1
        }
        guard queue.count == blocks.count else { throw StudioError("A feedback loop cannot be simulated.") }
        return queue
    }

    func simulate(step: Int) throws -> [UUID: Double] {
        var engine = try Simulation(self)
        return try engine.evaluate(at: step, overrides: [:])
    }
}

struct StudioProject: Identifiable, Codable, Equatable {
    var schema = 1
    var id = UUID()
    var name: String
    var diagrams: [Diagram]

    static func demo() -> Self {
        let t = Block(name: "Supply water", kind: .sensor, x: 32, y: 212, unit: "°C", parameter: 34)
        let sp = Block(name: "Setpoint", kind: .target, x: 32, y: 54, unit: "°C", parameter: 36)
        let d = Block(name: "Control error", kind: .difference, x: 288, y: 54, unit: "K",
                      inputs: ["A (+)": sp.id, "B (−)": t.id])
        let p = Block(name: "P control", kind: .gain, x: 544, y: 54, unit: "%", parameter: 24,
                      inputs: ["Input": d.id])
        let valve = Block(name: "Valve request", kind: .output, x: 544, y: 262, unit: "%",
                          inputs: ["Input": p.id])
        let high = Block(name: "Temperature high", kind: .alarm, x: 288, y: 262, parameter: 35,
                         inputs: ["Input": t.id])
        return Self(name: "Heating · example", diagrams: [
            Diagram(name: "Heating circuit 1", blocks: [sp, t, d, p, valve, high])
        ])
    }

    static func imported(_ pins: [Pin], name: String) throws -> Self {
        let apps = Dictionary(grouping: pins, by: \.application)
        let diagrams = apps.keys.sorted().map { key in
            let groups = Dictionary(grouping: apps[key] ?? [], by: \.block)
            return Diagram(name: key, blocks: groups.keys.sorted().enumerated().map { i, label in
                Block(name: label, kind: .imported, x: Double(36 + (i % 4) * 248),
                      y: Double(48 + (i / 4) * 154), pins: groups[label] ?? [])
            })
        }
        return try Self(name: name, diagrams: diagrams).validated()
    }

    func validated() throws -> Self {
        var project = self
        for d in project.diagrams.indices {
            for b in project.diagrams[d].blocks.indices {
                let inputs = project.diagrams[d].blocks[b].inputs
                if inputs.keys.contains(where: { BlockType.legacyPorts[$0] != nil }) {
                    project.diagrams[d].blocks[b].inputs = Dictionary(
                        inputs.map { (BlockType.legacyPorts[$0.key] ?? $0.key, $0.value) }, uniquingKeysWith: { a, _ in a })
                }
            }
        }
        return try project.checked()
    }

    private func checked() throws -> Self {
        let blocks = diagrams.flatMap(\.blocks)
        guard schema == 1, !name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              (1...1500).contains(diagrams.count), Set(diagrams.map(\.id)).count == diagrams.count,
              blocks.count <= 1500, Set(blocks.map(\.id)).count == blocks.count,
              blocks.reduce(0, { $0 + $1.pins.count }) <= 15000 else {
            throw StudioError("Check the project name, size, IDs and file version.")
        }
        for diagram in diagrams {
            _ = try diagram.ordered()
            let tags = diagram.blocks.compactMap(\.tag)
            guard tags.allSatisfy(Logic.validTag), Set(tags).count == tags.count else {
                throw StudioError("Check the application's block tags.")
            }
            guard !diagram.name.isEmpty else { throw StudioError("Name the application.") }
            for b in diagram.blocks {
                guard !b.name.isEmpty, (0...100000).contains(b.x), (0...100000).contains(b.y),
                      b.parameter.isFinite, b.upper.isFinite else { throw StudioError("Check the block's name, position and value.") }
                if let m = b.mapping, !m.valid {
                    throw StudioError("Check the I/O mapping · \(b.name)")
                }
            }
        }
        return self
    }
}
