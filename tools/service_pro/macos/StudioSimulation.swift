import Foundation

struct Diagnostic: Identifiable {
    var id = UUID()
    let block: UUID?
    let message: String
    var warning = false
}

extension Diagram {
    var diagnostics: [Diagnostic] {
        var result = [Diagnostic]()
        if blocks.isEmpty { result.append(Diagnostic(block: nil, message: "Lisää ensin lohko.")) }
        let byID = Dictionary(grouping: blocks, by: \.id)
        var names = Set<String>(), addresses = [String: String]()
        for b in blocks {
            func report(_ message: String, warning: Bool = false) {
                result.append(Diagnostic(block: b.id, message: b.name + " · " + message, warning: warning))
            }
            let name = b.name.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            if name.isEmpty { report("Anna lohkolle nimi.") }
            else if !names.insert(name).inserted { report("Nimi esiintyy useasti.", warning: true) }
            if let error = b.parameterError { report(error) }
            for key in b.kind.inputs {
                guard let id = b.inputs[key], let source = byID[id]?.first else {
                    report("Kytke tulo \(key).")
                    continue
                }
                if source.kind == .imported { report("Tulon \(key) CSV-lähteellä ei ole simulaatioarvoa.") }
            }
            if let m = b.mapping {
                for offset in 0..<(m.format.hasSuffix("32") ? 2 : 1) {
                    let (address, overflow) = m.address.addingReportingOverflow(offset)
                    if overflow || !(0...65535).contains(address) { report("Tarkista I/O-osoite.", warning: true); break }
                    let key = "FC0\(m.function) / \(address)"
                    if let other = addresses[key] { report("\(key) on myös lohkolla \(other).", warning: true) }
                    addresses[key] = b.name
                }
            }
        }
        if !blocks.isEmpty && blocks.allSatisfy({ $0.kind == .imported }) {
            result.append(Diagnostic(block: nil, message: "CSV sisältää viitteet. Lisää paikallinen laskentalogiikka."))
        }
        if blocks.compactMap(\.mapping).count > 64 {
            result.append(Diagnostic(block: nil, message: "I/O-seurannan raja on 64 pistettä.", warning: true))
        }
        return result
    }

    // Longest path assigns a column, original block order breaks ties.
    mutating func arrange() throws {
        var columns = [UUID: Int](), rows = [Int: Int]()
        for b in try ordered() {
            columns[b.id] = (b.inputs.values.compactMap { columns[$0] }.max() ?? -1) + 1
        }
        let count = max(1, (columns.values.max() ?? 0) + 1)
        let rowsPerColumn = min(600, max(4, Int(ceil(sqrt(Double(blocks.count))))))
        for i in blocks.indices {
            let column = columns[blocks[i].id] ?? 0
            let row = rows[column, default: 0]
            rows[column] = row + 1
            let x = count == 1 ? row / rowsPerColumn : column
            let y = count == 1 ? row % rowsPerColumn : row
            guard x < 385, y < 650 else { throw StudioError("Kaavio on liian suuri automaattiseen järjestelyyn.") }
            blocks[i].x = Double(36 + x * 252)
            blocks[i].y = Double(42 + y * 152)
        }
    }
}

struct Simulation {
    let order: [Block]
    private var memory = [UUID: Double]()

    init(_ diagram: Diagram) throws {
        order = try diagram.ordered()
    }

    // One deterministic scan. Commit timer and integrator state only after the entire scan succeeds.
    mutating func evaluate(at step: Int, overrides: [UUID: Double]) throws -> [UUID: Double] {
        var values = [UUID: Double](), next = memory
        for b in order {
            let inputs = b.kind.inputs.compactMap { b.inputs[$0].flatMap { values[$0] } }
            guard inputs.count == b.kind.inputs.count else { continue }
            if let why = b.parameterError { throw StudioError(b.name + " · " + why) }
            let v: Double
            let old = memory[b.id] ?? 0
            switch b.kind {
            case .sensor: v = overrides[b.id] ?? (b.parameter + 2 * sin(Double(step) / 6))
            case .target: v = overrides[b.id] ?? b.parameter
            case .difference: v = inputs[0] - inputs[1]
            case .sum: v = inputs[0] + inputs[1]
            case .gain: v = inputs[0] * b.parameter
            case .product: v = inputs[0] * inputs[1]
            case .divide:
                guard inputs[1] != 0 else { throw StudioError(b.name + " · Jakaja B on nolla.") }
                v = inputs[0] / inputs[1]
            case .minimum: v = min(inputs[0], inputs[1])
            case .maximum: v = max(inputs[0], inputs[1])
            case .greater: v = inputs[0] > inputs[1] ? 1 : 0
            case .and: v = inputs[0] != 0 && inputs[1] != 0 ? 1 : 0
            case .or: v = inputs[0] != 0 || inputs[1] != 0 ? 1 : 0
            case .not: v = inputs[0] == 0 ? 1 : 0
            case .select: v = inputs[0] != 0 ? inputs[1] : inputs[2]
            case .clamp: v = min(b.upper, max(b.parameter, inputs[0]))
            case .hysteresis:
                v = inputs[0] >= b.upper ? 1 : inputs[0] <= b.parameter ? 0 : old
                next[b.id] = v
            case .delay:
                let elapsed = inputs[0] == 0 ? 0 : min(b.parameter + 1, old + 1)
                next[b.id] = elapsed
                v = elapsed > b.parameter ? 1 : 0
            case .pi:
                let p = b.parameter * inputs[0], increment = b.upper * inputs[0]
                let raw = p + old + increment
                guard raw.isFinite else { throw StudioError(b.name + " · PI-laskenta ylitti arvoalueen.") }
                if !(raw > 100 && increment > 0 || raw < 0 && increment < 0) { next[b.id] = old + increment }
                v = min(100, max(0, raw))
            case .output: v = min(100, max(0, inputs[0]))
            case .alarm: v = inputs[0] > b.parameter ? 1 : 0
            case .imported: continue
            }
            guard v.isFinite else { throw StudioError(b.name + " · Laskenta-alue ylittyi.") }
            values[b.id] = v
        }
        memory = next
        return values
    }
}
