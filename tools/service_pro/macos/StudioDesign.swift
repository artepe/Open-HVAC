import SwiftUI
import UniformTypeIdentifiers

extension Double {
    /// A number for the screen. The whole page uses a point and no grouping, like the design files.
    func figure(_ digits: Int = 2) -> String {
        formatted(.number.grouping(.never).precision(.fractionLength(0...digits)).locale(Locale(identifier: "en_US_POSIX")))
    }
    func fixed(_ digits: Int) -> String {
        formatted(.number.grouping(.never).precision(.fractionLength(digits)).locale(Locale(identifier: "en_US_POSIX")))
    }
}

/// Any JSON value. The parts of a design hold numbers, switches, texts and lists side by side.
enum JSON: Codable, Equatable, ExpressibleByStringLiteral, ExpressibleByFloatLiteral, ExpressibleByIntegerLiteral,
           ExpressibleByBooleanLiteral, ExpressibleByNilLiteral {
    case null, bool(Bool), number(Double), text(String), list([JSON]), object([String: JSON])

    init(stringLiteral value: String) { self = .text(value) }
    init(floatLiteral value: Double) { self = .number(value) }
    init(integerLiteral value: Int) { self = .number(Double(value)) }
    init(booleanLiteral value: Bool) { self = .bool(value) }
    init(nilLiteral: ()) { self = .null }

    init(from decoder: Decoder) throws {
        let value = try decoder.singleValueContainer()
        if value.decodeNil() { self = .null }
        else if let x = try? value.decode(Bool.self) { self = .bool(x) }
        else if let x = try? value.decode(Double.self) { self = .number(x) }
        else if let x = try? value.decode(String.self) { self = .text(x) }
        else if let x = try? value.decode([JSON].self) { self = .list(x) }
        else { self = .object(try value.decode([String: JSON].self)) }
    }

    func encode(to encoder: Encoder) throws {
        var value = encoder.singleValueContainer()
        switch self {
        case .null: try value.encodeNil()
        case .bool(let x): try value.encode(x)
        case .number(let x): try value.encode(x)
        case .text(let x): try value.encode(x)
        case .list(let x): try value.encode(x)
        case .object(let x): try value.encode(x)
        }
    }

    /// What a person types into an input field: a number, true, false, or a name.
    init(typed text: String) {
        let word = text.trimmingCharacters(in: .whitespaces)
        if word.isEmpty { self = .null }
        else if let x = Double(word.replacingOccurrences(of: ",", with: ".")) { self = .number(x) }
        else if ["true", "on"].contains(word.lowercased()) { self = .bool(true) }
        else if ["false", "off"].contains(word.lowercased()) { self = .bool(false) }
        else { self = .text(word) }
    }

    var number: Double? { if case .number(let x) = self { return x } else { return nil } }
    var flag: Bool? { if case .bool(let x) = self { return x } else { return nil } }
    var string: String? { if case .text(let x) = self { return x } else { return nil } }
    var items: [JSON] { if case .list(let x) = self { return x } else { return [] } }
    subscript(key: String) -> JSON? { if case .object(let x) = self { return x[key] } else { return nil } }

    var label: String {
        switch self {
        case .null: return ""
        case .bool(let x): return x ? "true" : "false"
        case .number(let x): return x.figure(4)
        case .text(let x): return x
        case .list(let x): return x.map(\.label).joined(separator: " ")
        case .object: return "…"
        }
    }
}

/// The library of function blocks and the choices of the editor.
struct BlockCatalog: Decodable {
    struct Port: Decodable, Hashable {
        let name, type: String
        let `default`: Double
        let optional: Bool
    }
    struct Kind: Decodable, Identifiable {
        let name, group, text: String
        let notes: [String: String]
        let exact: Bool
        let inputs, outputs: [Port]
        var id: String { name }
    }
    struct Measures: Decodable, Equatable { let width, head, row: Double }
    let blocks: [Kind]
    let units, inputs, outputs: [String]
    let intervals: [Int]
    let measures: Measures
}

/// The open design as the engineering session describes it.
struct DesignState: Decodable {
    struct Wire: Decodable, Identifiable, Equatable {
        let pin, type, text, kind: String
        let source: String?
        var id: String { pin }
        var inGroup: Bool { kind == "same round" || kind == "previous round" }
    }
    struct Output: Decodable, Identifiable, Equatable {
        let pin, type: String
        let point: String?
        var id: String { pin }
    }
    struct Block: Decodable, Identifiable, Equatable {
        static let width = 212.0, head = 46.0, row = 20.0
        let name, type, note: String
        var x, y: Double
        let order: Int
        let alarm: [String: JSON]?
        let inputs: [Wire]
        let outputs: [Output]
        let hidden: [String]?
        var id: String { name }

        var extra: [String] { hidden ?? [] }
        var height: Double { Self.head + Self.row * Double(outputs.count + inputs.count + (extra.isEmpty ? 0 : 1)) + 8 }
        var frame: CGRect { CGRect(x: x, y: y, width: Self.width, height: height) }
        func outputPlace(_ pin: String) -> CGPoint? {
            outputs.firstIndex { $0.pin == pin }.map { CGPoint(x: x + Self.width, y: y + Self.head + Self.row * (Double($0) + 0.5)) }
        }
        func inputPlace(_ pin: String) -> CGPoint? {
            inputs.firstIndex { $0.pin == pin }.map { CGPoint(x: x, y: y + Self.head + Self.row * (Double(outputs.count + $0) + 0.5)) }
        }
        /// The input under a point of the canvas. Outside the rows of the inputs it is the next free optional input.
        func input(at point: CGPoint) -> String? {
            guard frame.insetBy(dx: -14, dy: 0).contains(point) else { return nil }
            let index = Int(floor((point.y - y - Self.head) / Self.row)) - outputs.count
            return inputs.indices.contains(index) ? inputs[index].pin : extra.first
        }
    }
    struct Group: Decodable, Identifiable, Equatable {
        let name, note: String
        let interval: Int
        let blocks: [Block]
        var id: String { name }
    }
    struct Point: Decodable, Identifiable, Equatable {
        let name, section: String
        let data: [String: JSON]
        let real: Bool?
        var id: String { name }
        /// The English half of a text like "Supply|Menovesi".
        var title: String { data["text"]?.string?.components(separatedBy: "|").first ?? name }
        var unit: String { data["unit"]?.string ?? "" }
    }
    struct Page: Decodable, Equatable {
        let name, title: String
        let rows: [JSON]
    }
    struct Problem: Decodable, Hashable { let `where`, message: String }
    struct Summary: Decodable {
        let blocks, objects, registers, pages, defaults, preliminary, physical: Int
        let links: [String: Int]
        let previous, unused, approximate, warnings: [String]
    }
    let name, title, note, text: String
    let changed, undo, redo, plant: Bool
    let problems: [Problem]
    let groups: [Group]
    let points: [Point]
    let pages: [Page]
    let summary: Summary?
    let made: JSON?

    func block(_ name: String) -> Block? { groups.lazy.flatMap(\.blocks).first { $0.name == name } }
    func point(_ name: String) -> Point? { points.first { $0.name == name } }
    func group(of block: String) -> Group? { groups.first { $0.blocks.contains { $0.name == block } } }

    /// Whether a name is a point or an output such as "L1Control.Output".
    func has(_ name: String) -> Bool {
        let parts = name.split(separator: ".", maxSplits: 1).map(String.init)
        return point(name) != nil || parts.count == 2 && block(parts[0])?.outputs.contains { $0.pin == parts[1] } == true
    }
}

/// The values of a trial at one moment of simulated time.
struct TrialSnapshot: Decodable {
    struct Alarm: Decodable, Identifiable {
        let name, text: String
        let active, acknowledged: Bool
        var id: String { name }
    }
    struct Plant: Decodable {
        let outdoor, tap, primary: Double
        let broken: [String]
        let rooms, valves: [String: Double]
    }
    let time: String
    let elapsed: Double
    let values: [String: Double?]
    let alarms: [Alarm]
    let held: [String: JSON]
    let plant: Plant?
    let samples: [[Double]]?
}

struct CheckReport: Decodable {
    struct Step: Decodable, Hashable { let title, state, detail: String }
    let ok: Bool
    let steps: [Step]
    let fingerprint: String
    let path: String?
}

private struct Reply<T: Decodable & Sendable>: Decodable {
    let result: T?
    let error: String?
}

/// The Python process of one engineering session. Requests run one at a time in their order.
/// A request that takes longer than `limit` seconds ends the process, and the session starts a new one.
final class DesignProcess: @unchecked Sendable {
    struct Stopped: LocalizedError { var errorDescription: String? { "The engineering session stopped." } }

    private let python, script: URL
    private let queue = DispatchQueue(label: "org.openhvac.studio.design")
    private let limit: Double
    private var child: Process?
    private var input, output: FileHandle?
    private var buffer = Data()

    init(resources: URL, limit: Double = 120) {
        self.limit = limit
        python = resources.appendingPathComponent("Python/bin/python3.12")
        script = resources.appendingPathComponent("Service/ouflex_workbench.py")
    }

    deinit { try? input?.close() }  // the process ends when its input ends

    func send<T: Decodable & Sendable>(_ action: String, _ values: [String: JSON], as type: T.Type) async throws -> T {
        let line = try JSONEncoder().encode(values.merging(["action": .text(action)]) { $1 }) + [10]
        let data = try await withCheckedThrowingContinuation { next in
            queue.async { next.resume(with: Result { try self.exchange(line) }) }
        }
        let reply = try JSONDecoder().decode(Reply<T>.self, from: data)
        if let error = reply.error { throw StudioError(error) }
        guard let result = reply.result else { throw StudioError("The engineering session gave no answer.") }
        return result
    }

    private func exchange(_ line: Data) throws -> Data {
        if child == nil { try launch() }
        let late = DispatchWorkItem { [child] in child?.terminate() }
        DispatchQueue.global().asyncAfter(deadline: .now() + limit, execute: late)
        defer { late.cancel() }
        do {
            try input?.write(contentsOf: line)
            while true {
                if let end = buffer.firstIndex(of: 10) {
                    defer { buffer.removeSubrange(...end) }
                    return Data(buffer[..<end])
                }
                // availableData returns what there is. read(upToCount:) would wait for the whole count.
                guard let more = output?.availableData, !more.isEmpty else { throw Stopped() }
                buffer.append(more)
            }
        } catch {
            stop()
            throw Stopped()
        }
    }

    private func launch() throws {
        signal(SIGPIPE, SIG_IGN)  // a stopped process is an error of the request and must not end Studio
        let process = Process(), requests = Pipe(), replies = Pipe()
        process.executableURL = python
        process.arguments = ["-I", "-B", script.path]
        process.standardInput = requests
        process.standardOutput = replies
        try process.run()
        (child, input, output) = (process, requests.fileHandleForWriting, replies.fileHandleForReading)
        buffer.removeAll()
    }

    private func stop() {
        try? input?.close()
        if child?.isRunning == true { child?.terminate() }
        (child, input, output) = (nil, nil, nil)
    }

    /// Only for tests: end the process as a crash would.
    func interrupt() { queue.sync { child?.terminate(); child?.waitUntilExit() } }
}

/// One open design with its trial. The Python session holds the design. This object shows it and asks for changes.
@MainActor
final class DesignSession: ObservableObject {
    enum Panel: String, CaseIterable {
        case problems = "Problems", order = "Order", trend = "Trend", alarms = "Alarms", plant = "Plant", display = "Display"
        case objects = "Objects", registers = "Modbus map", packages = "Packages"
    }
    struct Track: Identifiable, Equatable {
        var id: String
        let slot: Int  // the place of its colour, which stays when other tracks go away
        var points = [CGPoint]()  // simulated seconds and value

        func value(at second: Double) -> Double? { points.last { $0.x <= second }.map { Double($0.y) } }

        /// At most `limit` points for the screen. The lowest and highest value of every part stay.
        func thinned(_ limit: Int = 400) -> [CGPoint] {
            guard points.count > limit else { return points }
            let part = (points.count * 2 + limit - 1) / limit
            return stride(from: 0, to: points.count, by: part).flatMap { start -> [CGPoint] in
                let piece = points[start..<min(start + part, points.count)]
                guard let low = piece.min(by: { $0.y < $1.y }), let high = piece.max(by: { $0.y < $1.y }) else { return [] }
                return low == high ? [low] : low.x < high.x ? [low, high] : [high, low]
            }
        }
    }

    @Published private(set) var state: DesignState?
    @Published private(set) var catalog: BlockCatalog?
    @Published private(set) var snapshot: TrialSnapshot?
    @Published private(set) var tracks = [Track]()
    @Published private(set) var origin = Date(timeIntervalSince1970: 0)  // when the trial began, as if its clock were UTC
    @Published private(set) var playing = false
    @Published private(set) var file: URL?
    @Published var group = ""
    @Published var selection = Set<String>()
    @Published var panel = Panel.problems
    @Published var error: String?
    @Published private(set) var refusals = 0  // input fields take their old text back when this grows
    @Published var notice = ""
    @Published private(set) var draftError: String?
    private var opening = false
    @Published var speed = 10.0
    @Published var withPlant = true
    @Published var outdoor = -10.0

    let process: DesignProcess
    let folder: URL
    private let resources: URL
    private var loop: Task<Void, Never>?

    init(resources: URL = Bundle.main.resourceURL!, folder: URL? = nil) {
        self.resources = resources
        self.folder = folder ?? FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/OpenHVAC Service Pro/Ouflex Designs")
        process = DesignProcess(resources: resources)
    }

    var current: DesignState.Group? { state?.groups.first { $0.name == group } ?? state?.groups.first }
    var selected: String? { selection.count == 1 ? selection.first : nil }
    var simulating: Bool { snapshot != nil }
    private var draft: URL { folder.appendingPathComponent("draft.json") }

    // Requests

    func ask<T: Decodable & Sendable>(_ action: String, _ values: [String: JSON] = [:], as type: T.Type = T.self) async throws -> T {
        do {
            return try await process.send(action, values, as: type)
        } catch let stopped as DesignProcess.Stopped {
            // Begin a new process with the last known text. Only the history of the changes is lost.
            guard let text = state?.text, action != "open" else { throw stopped }
            snapshot = nil
            let old: DesignState = try await process.send("open", ["text": .text(text)], as: DesignState.self)
            show(old)
            throw StudioError("The engineering session stopped and was started again with your design. Try the last step once more.")
        }
    }

    /// Run a request from the interface and show its error.
    func perform(_ action: @escaping () async throws -> Void) {
        Task {
            do { try await action() } catch {
                self.error = error.localizedDescription
                self.refusals += 1
            }
        }
    }

    private func show(_ next: DesignState) {
        state = next
        if !next.groups.contains(where: { $0.name == group }) { group = next.groups.first?.name ?? "" }
        selection = selection.filter { next.block($0) != nil || next.point($0) != nil }
        tracks.removeAll { !next.has($0.id) }
        do {
            try keep(next.text, at: draft)
            draftError = nil
        } catch {
            if draftError == nil {
                self.error = "Studio could not save the recovery draft. Save a copy before closing. " + error.localizedDescription
            }
            draftError = error.localizedDescription
        }
    }

    private func keep(_ text: String, at url: URL) throws {
        try keep(Data(text.utf8), at: url)
    }

    private func keep(_ data: Data, at url: URL) throws {
        try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true,
                                                attributes: [.posixPermissions: 0o700])
        try data.write(to: url, options: .atomic)
    }

    // Files

    func begin() async throws {
        guard state == nil, !opening else { return }
        opening = true
        defer { opening = false }
        catalog = try await ask("catalog")
        if FileManager.default.fileExists(atPath: draft.path) {
            // A read error must not turn a real project into a new sample.
            let bytes = try Data(contentsOf: draft)
            do {
                guard let text = String(data: bytes, encoding: .utf8) else {
                    throw StudioError("The recovery draft is not UTF-8.")
                }
                try await open(text: text)
                notice = "Recovered local draft"
                return
            } catch let stopped as DesignProcess.Stopped {
                throw stopped
            } catch {
                let copy = version("unreadable-draft")
                try keep(bytes, at: copy)
                self.error = "Studio could not open the draft. The original is in Versions/\(copy.lastPathComponent). " + error.localizedDescription
            }
        }
        try await open(text: example ?? Self.empty)
    }

    static let empty = #"{"schema": 3, "name": "Application", "title": "Application", "groups": [{"name": "Main", "interval": 1000, "blocks": []}]}"#

    var example: String? { try? String(contentsOf: resources.appendingPathComponent("Studio/three-circuits.json"), encoding: .utf8) }

    private func version(_ name: String) -> URL { folder.appendingPathComponent("Versions/\(name)-\(Self.stamp()).json") }

    /// Open the text of a design. A design that is not in a file goes to the versions first.
    func open(text: String, from url: URL? = nil) async throws {
        await halt()
        // A failed backup must leave the worker and the editor on the same design.
        if let old = state, old.changed || file == nil, old.text != example, old.text != text {
            try keep(old.text, at: version("draft"))
        }
        let next: DesignState = try await ask("open", ["text": .text(text)])
        file = url
        selection = []
        group = ""
        show(next)
        notice = url.map { "Opened \($0.lastPathComponent)" } ?? ""
    }

    func open(_ url: URL) async throws {
        let size = try url.resourceValues(forKeys: [.fileSizeKey]).fileSize ?? 0
        guard size < 8 << 20 else { throw StudioError("Choose a design file smaller than 8 MB.") }
        try await open(text: String(contentsOf: url, encoding: .utf8), from: url)
    }

    /// Write the design and keep the file that was there before as a version.
    func save(to url: URL) async throws {
        guard let text = state?.text else { return }
        let data = Data(text.utf8)
        if FileManager.default.fileExists(atPath: url.path) {
            let old = try Data(contentsOf: url)
            if old != data { try keep(old, at: version(url.deletingPathExtension().lastPathComponent)) }
        }
        try data.write(to: url, options: .atomic)
        file = url
        show(try await ask("mark_saved"))
        notice = "Saved \(url.lastPathComponent)"
    }

    // Changes

    func edit(_ op: String, _ values: [String: JSON] = [:]) async throws {
        await halt()
        let next: DesignState = try await ask("edit", values.merging(["op": .text(op)]) { $1 })
        if op == "rename", let old = values["name"]?.string, let new = values["new"]?.string {
            for index in tracks.indices where tracks[index].id == old || tracks[index].id.hasPrefix(old + ".") {
                tracks[index].id = new + tracks[index].id.dropFirst(old.count)
            }
        }
        show(next)
        if let name = next.made?.string, next.block(name) != nil || next.point(name) != nil { selection = [name] }
        else if let names = next.made?.items.compactMap(\.string), !names.isEmpty { selection = Set(names) }
        else if let name = next.made?.string, next.groups.contains(where: { $0.name == name }) { group = name }
    }

    func change(_ op: String, _ values: [String: JSON] = [:]) { perform { try await self.edit(op, values) } }

    func undo(redo: Bool = false) {
        perform {
            await self.halt()
            self.show(try await self.ask("undo", ["redo": .bool(redo)]))
        }
    }

    func arrange() {
        perform {
            await self.halt()
            self.show(try await self.ask("tidy", ["group": .text(self.group)]))
        }
    }

    func rename(_ name: String, to new: String) {
        guard new != name, !new.isEmpty else { return }
        perform {
            try await self.edit("rename", ["name": .text(name), "new": .text(new)])
            self.selection = [new]
        }
    }

    /// The place in the design that a problem names: a block, a point or a group.
    func reveal(_ place: String) {
        guard let state else { return }
        let name = place.components(separatedBy: CharacterSet(charactersIn: ".,")).first ?? place
        if let found = state.group(of: name) {
            group = found.name
            selection = [name]
        } else if state.point(name) != nil {
            selection = [name]
        } else if state.groups.contains(where: { $0.name == name }) {
            group = name
            selection = []
        }
    }

    // Trial

    func start() async throws {
        let plant = withPlant && state?.plant == true
        tracks = tracks.map { Track(id: $0.id, slot: $0.slot) }
        let first: TrialSnapshot = try await ask("start", plant ? ["outdoor": .number(outdoor)] : [:])
        origin = (try? Date(first.time + "Z", strategy: .iso8601)) ?? origin
        snapshot = first
    }

    func play() {
        guard loop == nil else { return }
        playing = true
        loop = Task { [weak self] in
            do {
                if self?.simulating == false { try await self?.start() }
                while !Task.isCancelled, let self {
                    let begin = Date(), pace = self.speed <= 1 ? 1.0 : 0.5
                    try await self.advance(max(1, self.speed * pace))
                    let rest = pace - Date().timeIntervalSince(begin)
                    if rest > 0 { try await Task.sleep(nanoseconds: UInt64(rest * 1e9)) }
                }
            } catch is CancellationError {
            } catch { self?.error = error.localizedDescription }
            self?.playing = false
            self?.loop = nil
        }
    }

    func pause() async {
        loop?.cancel()
        await loop?.value
    }

    func step(_ seconds: Double = 1) {
        perform {
            await self.pause()
            if !self.simulating { try await self.start() }
            try await self.advance(seconds)
        }
    }

    /// Stop the trial before the design changes.
    func halt() async {
        await pause()
        if snapshot != nil { let _: JSON? = try? await ask("stop") }
        snapshot = nil
    }

    func advance(_ seconds: Double) async throws {
        let watched = tracks.map(\.id)
        let next: TrialSnapshot = try await ask("run", ["seconds": .number(seconds), "watch": .list(watched.map { .text($0) })])
        snapshot = next
        for (index, name) in watched.enumerated() where tracks.indices.contains(index) && tracks[index].id == name {
            let rows = (next.samples ?? []).filter { $0.count > index + 1 }
            tracks[index].points = Array((tracks[index].points + rows.map { CGPoint(x: $0[0], y: $0[index + 1]) }).suffix(3600))
        }
    }

    func hold(_ name: String, _ value: JSON) { trial("put", ["name": .text(name), "value": value]) }
    func fail(_ name: String) { trial("put", ["name": .text(name), "fault": true]) }
    func release(_ name: String) { trial("put", ["name": .text(name), "release": true]) }
    func acknowledge(_ name: String) { trial("acknowledge", ["name": .text(name)]) }
    func trial(_ action: String, _ values: [String: JSON]) {
        perform { self.snapshot = try await self.ask(action, values) }
    }

    func watch(_ name: String) {
        if let index = tracks.firstIndex(where: { $0.id == name }) { tracks.remove(at: index) }
        else if let free = (0..<6).first(where: { slot in !tracks.contains { $0.slot == slot } }) { tracks.append(Track(id: name, slot: free)) }
        else { error = "The trend shows at most six points." }
        if tracks.contains(where: { $0.id == name }) { panel = .trend }
    }

    // Packages. All of this happens on this Mac.

    /// Build the design for the controller that a backup belongs to, into a new folder.
    func build(backup: URL, language: String, unit: Int) async throws -> CheckReport {
        guard let state, state.summary != nil else { throw StudioError("Correct the problems of the design first.") }
        let place = folder.appendingPathComponent("Builds")
        try FileManager.default.createDirectory(at: place, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
        let name = state.name.isEmpty ? "Application" : state.name.replacingOccurrences(of: "/", with: "-")
        return try await ask("compile", ["backup": .text(backup.path), "output": .text(place.appendingPathComponent("\(name)-\(Self.stamp())").path),
                                         "language": .text(language), "unit": .number(Double(unit))])
    }

    /// Check a folder: a finished build with its report, or any Device folder such as a backup.
    func check(_ url: URL) async throws -> CheckReport {
        let build = FileManager.default.fileExists(atPath: url.appendingPathComponent("build.json").path)
        return try await ask(build ? "validate" : "inspect", ["path": .text(url.path)])
    }

    static func stamp() -> String {
        Date().formatted(.verbatim("\(year: .defaultDigits)\(month: .twoDigits)\(day: .twoDigits)-\(hour: .twoDigits(clock: .twentyFourHour, hourCycle: .zeroBased))\(minute: .twoDigits)\(second: .twoDigits)",
                                   timeZone: .current, calendar: Calendar(identifier: .gregorian))) + "-" + UUID().uuidString.prefix(4)
    }

    // Texts of values

    /// What a trend track measures: the unit of its point, or of the point that shows the output of the block.
    func measure(_ name: String) -> (binary: Bool, unit: String) {
        if let point = state?.point(name) { return (point.real != true, point.unit) }
        let parts = name.split(separator: ".", maxSplits: 1).map(String.init)
        guard parts.count == 2, let output = state?.block(parts[0])?.outputs.first(where: { $0.pin == parts[1] }) else { return (false, "") }
        return (output.type != "real", output.point.flatMap { state?.point($0)?.unit } ?? "")
    }

    func value(_ name: String?) -> Double? {
        guard let name, let found = snapshot?.values[name] else { return nil }
        return found
    }

    func reading(_ name: String?, type: String, unit: String = "") -> String? {
        guard let x = value(name) else { return nil }
        if type != "real" { return type != "binary" ? x.figure() : x == 0 ? "Off" : "On" }
        return x.figure() + (unit.isEmpty ? "" : " " + unit)
    }

    /// The value that an input of a block gets in the trial.
    func reading(_ wire: DesignState.Wire) -> String? {
        guard simulating else { return nil }
        if let source = wire.source { return reading(source, type: wire.type) }
        return wire.type == "binary" ? (["1", "true"].contains(wire.text) ? "On" : "Off") : Double(wire.text)?.figure() ?? wire.text
    }
}
