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
        ("modbus", "Modbus TCP"), ("ouflex", "Ouflex · verkko (RPC)"),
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
        case "eh800": return "EH-800 USB · " + (property.map { "parametri \($0)" } ?? "mittaus \(address + 1)") + scale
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
    case sensor = "Mittaus", target = "Asetusarvo", difference = "Erotus"
    case gain = "Vahvistus", output = "Lähtö", alarm = "Yläraja", imported = "CSV-lohko"

    case sum = "Summa", product = "Tulo", divide = "Jakolasku", minimum = "Minimi", maximum = "Maksimi"
    case greater = "Suurempi kuin", and = "JA", or = "TAI", not = "EI", select = "Valinta"
    case clamp = "Rajaus", hysteresis = "Hystereesi", delay = "Vetohidastus", pi = "PI-säädin"

    var inputs: [String] {
        switch self {
        case .sensor, .target, .imported: return []
        case .difference: return ["A (+)", "B (−)"]
        case .sum, .product, .divide, .minimum, .maximum, .greater, .and, .or: return ["A", "B"]
        case .select: return ["Ehto", "Tosi", "Epätosi"]
        case .pi: return ["Virhe"]
        default: return ["Tulo"]
        }
    }

    var parameters: [String] {
        switch self {
        case .sensor: return ["Keskiarvo"]
        case .target: return ["Arvo"]
        case .alarm: return ["Hälytysraja"]
        case .gain: return ["Kerroin"]
        case .delay: return ["Viive (s)"]
        case .clamp, .hysteresis: return ["Alaraja", "Yläraja"]
        case .pi: return ["Kp", "Ki (1/s)"]
        default: return []
        }
    }

    var code: String {
        switch self {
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
        case .sensor: return "Mittaus vaihtelee ±2 keskiarvon ympärillä."
        case .target: return "Paikallinen vakio tai tavoitearvo."
        case .difference: return "A − B"
        case .gain: return "Tulo × kerroin"
        case .output: return "Rajaa pyynnön välille 0–100 %."
        case .alarm: return "Hälyttää, kun tulo ylittää rajan."
        case .sum: return "A + B"
        case .product: return "A × B"
        case .divide: return "A / B. Nollalla jako pysäyttää ajon."
        case .minimum: return "Pienempi arvoista A ja B."
        case .maximum: return "Suurempi arvoista A ja B."
        case .greater: return "A > B tuottaa arvon 1, muuten 0."
        case .and: return "Molemmat tulot poikkeavat nollasta."
        case .or: return "Ainakin yksi tulo poikkeaa nollasta."
        case .not: return "1, kun tulo on nolla."
        case .select: return "Nollasta poikkeava ehto valitsee Tosi-tulon."
        case .clamp: return "Rajaa arvon ala- ja ylärajan väliin."
        case .hysteresis: return "Ylärajalla päälle, alarajalla pois. Alussa pois."
        case .delay: return "Kytkeytyy viiveen jälkeen. Nollatulo nollaa ajastimen."
        case .pi: return "PI, 1 s askel, lähtö 0–100 %, integroinnin rajoitus."
        case .imported: return "CSV-viite ilman laskentalogiikkaa."
        }
    }

    var symbol: String {
        switch self {
        case .sensor: return "thermometer.medium"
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
        ("Pisteet", [.sensor, .target, .output, .alarm]),
        ("Säätö", [.pi, .hysteresis, .delay, .clamp, .gain]),
        ("Laskenta", [.sum, .difference, .product, .divide, .minimum, .maximum]),
        ("Logiikka", [.greater, .and, .or, .not, .select])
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
        if !parameter.isFinite || !upper.isFinite { return "Arvon on oltava äärellinen." }
        switch kind {
        case .clamp, .hysteresis:
            if parameter >= upper { return "Alarajan on oltava ylärajaa pienempi." }
        case .delay:
            if !(0...86400).contains(parameter) || parameter.rounded() != parameter {
                return "Anna viive kokonaisina sekunteina väliltä 0–86 400."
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
            }) else { throw StudioError("Virheellinen lohkotunnus tai kytkentä.") }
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
        guard queue.count == blocks.count else { throw StudioError("Takaisinkytkentää ei voi simuloida.") }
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
        let t = Block(name: "Menovesi", kind: .sensor, x: 32, y: 212, unit: "°C", parameter: 34)
        let sp = Block(name: "Tavoite", kind: .target, x: 32, y: 54, unit: "°C", parameter: 36)
        let d = Block(name: "Säätövirhe", kind: .difference, x: 288, y: 54, unit: "K",
                      inputs: ["A (+)": sp.id, "B (−)": t.id])
        let p = Block(name: "P-säätö", kind: .gain, x: 544, y: 54, unit: "%", parameter: 24,
                      inputs: ["Tulo": d.id])
        let valve = Block(name: "Venttiilipyyntö", kind: .output, x: 544, y: 262, unit: "%",
                          inputs: ["Tulo": p.id])
        let high = Block(name: "Lämpötila korkea", kind: .alarm, x: 288, y: 262, parameter: 35,
                         inputs: ["Tulo": t.id])
        return Self(name: "Lämmitys · esimerkki", diagrams: [
            Diagram(name: "Lämmityspiiri 1", blocks: [sp, t, d, p, valve, high])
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
        let blocks = diagrams.flatMap(\.blocks)
        guard schema == 1, !name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              (1...1500).contains(diagrams.count), Set(diagrams.map(\.id)).count == diagrams.count,
              blocks.count <= 1500, Set(blocks.map(\.id)).count == blocks.count,
              blocks.reduce(0, { $0 + $1.pins.count }) <= 15000 else {
            throw StudioError("Tarkista projektin nimi, koko, tunnisteet ja tiedostoversio.")
        }
        for diagram in diagrams {
            _ = try diagram.ordered()
            let tags = diagram.blocks.compactMap(\.tag)
            guard tags.allSatisfy(Logic.validTag), Set(tags).count == tags.count else {
                throw StudioError("Tarkista sovelluksen lohkotunnukset.")
            }
            guard !diagram.name.isEmpty else { throw StudioError("Anna sovellukselle nimi.") }
            for b in diagram.blocks {
                guard !b.name.isEmpty, (0...100000).contains(b.x), (0...100000).contains(b.y),
                      b.parameter.isFinite, b.upper.isFinite else { throw StudioError("Tarkista lohkon nimi, sijainti ja arvo.") }
                if let m = b.mapping, !m.valid {
                    throw StudioError("Tarkista I/O-määritys · \(b.name)")
                }
            }
        }
        return self
    }
}
