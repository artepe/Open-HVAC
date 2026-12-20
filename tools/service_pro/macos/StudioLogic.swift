import Foundation

// A small declarative block notation. No evaluated Swift, Python, shell or device commands.
enum Logic {
    struct Problem: LocalizedError {
        let line: Int
        let message: String
        var errorDescription: String? { line == 0 ? message : "Line \(line) · \(message)" }
    }

    static func validTag(_ tag: String) -> Bool {
        tag.range(of: "^[a-z][a-z0-9_]{0,47}$", options: .regularExpression).map { $0 == tag.startIndex..<tag.endIndex } ?? false
    }

    static func tags(_ d: Diagram) -> [UUID: String] {
        var used = Set(d.blocks.compactMap(\.tag))
        var result = [UUID: String]()
        for b in d.blocks {
            if let tag = b.tag { result[b.id] = tag; continue }
            let name = b.name.folding(options: [.diacriticInsensitive, .caseInsensitive], locale: Locale(identifier: "fi_FI"))
            let ascii = name.lowercased().replacingOccurrences(of: "[^a-z0-9]+", with: "_", options: .regularExpression)
            let base = String(ascii.trimmingCharacters(in: CharacterSet(charactersIn: "_")).prefix(38))
            let prefix = validTag(base) ? base : "block"
            var tag = prefix, n = 2
            while used.contains(tag) { tag = prefix + "_\(n)"; n += 1 }
            used.insert(tag)
            result[b.id] = tag
        }
        return result
    }

    static func source(_ diagram: Diagram) throws -> String {
        let names = tags(diagram)
        let encoder = JSONEncoder()
        encoder.outputFormatting = .withoutEscapingSlashes
        return try diagram.blocks.map { b in
            let inputs = b.kind.inputs.map { b.inputs[$0].flatMap { names[$0] } ?? "?" }
            let args = inputs + b.arguments.map { String($0) }
            let labels = String(decoding: try encoder.encode([b.name, b.unit]), as: UTF8.self)
            return "\(names[b.id]!) = \(b.kind.code)(\(args.joined(separator: ", ")))  \(labels)"
        }.joined(separator: "\n")
    }

    static func compile(_ source: String, into base: Diagram) throws -> Diagram {
        guard source.utf8.count <= 1024 * 1024 else { throw Problem(line: 0, message: "The program can be at most 1 MB.") }
        let oldTags = tags(base)
        let old = Dictionary(uniqueKeysWithValues: base.blocks.map { (oldTags[$0.id]!, $0) })
        var diagram = Diagram(id: base.id, name: base.name)
        var refs = [(line: Int, links: [String])](), ids = [String: UUID]()
        let types = Dictionary(uniqueKeysWithValues: BlockType.allCases.map { ($0.code, $0) })
        let trim = { (s: Substring) in String(s).trimmingCharacters(in: .whitespaces) }
        for (index, line) in source.split(omittingEmptySubsequences: false, whereSeparator: \.isNewline).enumerated() {
            if trim(line).isEmpty { continue }
            func fail(_ message: String) -> Problem { Problem(line: index+1, message: message) }
            guard diagram.blocks.count < 1500, line.utf8.count <= 16384 else { throw fail("Too many blocks or a line that is too long.") }
            guard let equal = line.firstIndex(of: "="), let open = line.firstIndex(of: "("),
                  let close = line.firstIndex(of: ")"), equal < open, open < close else {
                throw fail("Write, for example, setpoint = CONST(36).")
            }
            let tag = trim(line[..<equal])
            guard validTag(tag) else { throw fail("A tag starts with a lowercase letter. Use a–z, 0–9 and underscores, at most 48 characters.") }
            guard ids[tag] == nil else { throw fail("The tag \(tag) is already in use.") }
            let operation = trim(line[line.index(after: equal)..<open]).uppercased()
            guard let kind = types[operation] else { throw fail("Unknown block \(operation).") }
            let args = trim(line[line.index(after: open)..<close])
            let parts = args.isEmpty ? [] : args.split(separator: ",", omittingEmptySubsequences: false).map(trim)
            let signature = kind.inputs + kind.parameters
            guard parts.count == signature.count else {
                throw fail("Check the parameters · \(kind.code)(\(signature.joined(separator: ", ")))")
            }
            if kind == .imported && old[tag]?.kind != .imported { throw fail("CSV references come from the connection file.") }
            if let prior = old[tag], prior.kind != kind, prior.mapping != nil || prior.kind == .imported {
                throw fail("Remove the I/O mapping or use a new tag before changing the type.")
            }
            var b = old[tag] ?? Block(name: tag, kind: kind, x: 0, y: 0)
            b.tag = tag
            b.kind = kind
            b.inputs = [:]
            b.parameter = 0
            b.second = nil
            let suffix = trim(line[line.index(after: close)...])
            if !suffix.isEmpty {
                guard let pair = try? JSONDecoder().decode([String].self, from: Data(suffix.utf8)),
                      pair.count == 2, !pair[0].trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
                    throw fail("Give the name and unit as [\"Name\",\"°C\"].")
                }
                b.name = pair[0]
                b.unit = pair[1]
            }
            for (i, literal) in parts.dropFirst(kind.inputs.count).enumerated() {
                guard let number = Double(literal), number.isFinite else {
                    throw fail("\(kind.parameters[i]) needs a number. Use a decimal point.")
                }
                if i == 0 { b.parameter = number } else { b.second = number }
            }
            if let problem = b.parameterError { throw fail(problem) }
            ids[tag] = b.id
            diagram.blocks.append(b)
            refs.append((index+1, Array(parts.prefix(kind.inputs.count))))
        }
        guard !diagram.blocks.isEmpty else { throw Problem(line: 0, message: "Add at least one block to the program.") }
        var added = false
        for i in diagram.blocks.indices {
            let b = diagram.blocks[i]
            if old[b.tag!] == nil { added = true }
            for (port, input) in zip(b.kind.inputs, refs[i].links) {
                guard let target = ids[input] else {
                    throw Problem(line: refs[i].line, message: "Input \(port) · source “\(input)” not found.")
                }
                diagram.blocks[i].inputs[port] = target
            }
        }
        do { _ = try diagram.ordered() }
        catch {
            // Trace a remaining dependency to identify one actual cycle, including self-loops.
            let byID = Dictionary(uniqueKeysWithValues: diagram.blocks.enumerated().map { ($1.id, $0) })
            var finished = Set<Int>()
            for first in diagram.blocks.indices {
                var path = Set<Int>(), stack = [(first, false)]
                while let (i, returning) = stack.popLast() {
                    if returning { path.remove(i); finished.insert(i); continue }
                    if finished.contains(i) { continue }
                    if !path.insert(i).inserted {
                        throw Problem(line: refs[i].line, message: "Circular connection · \(diagram.blocks[i].name)")
                    }
                    stack.append((i, true))
                    for id in diagram.blocks[i].inputs.values {
                        if let next = byID[id] { stack.append((next, false)) }
                    }
                }
            }
            throw error
        }
        if added { try diagram.arrange() }
        return diagram
    }

    static let heating = """
    outdoor = SENSOR(-5)  ["Outdoor temperature","°C"]
    base = CONST(30)  ["Base level","°C"]
    correction = GAIN(outdoor, -0.8)  ["Outdoor correction","K"]
    request = ADD(base, correction)  ["Calculated request","°C"]
    setpoint = LIMIT(request, 24, 55)  ["Supply water setpoint","°C"]
    supply = SENSOR(33)  ["Supply water","°C"]
    error = SUB(setpoint, supply)  ["Control error","K"]
    control = PI(error, 8, 0.4)  ["PI control","%"]
    valve = OUT(control)  ["Valve request","%"]
    """

    static let pump = """
    outdoor = SENSOR(15)  ["Outdoor temperature","°C"]
    summer = HYST(outdoor, 14, 16)  ["Summer mode",""]
    demand = NOT(summer)  ["Heating demand",""]
    pump = TON(demand, 3)  ["Pump run request",""]
    """
}
