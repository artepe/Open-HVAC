import SwiftUI
import UniformTypeIdentifiers

enum StudioPage: String, CaseIterable {
    case design = "Ouflex application", graph = "Diagram", debug = "Testing", catalog = "Point library", monitor = "I/O and trends", alarms = "Alarms"
    case project = "Versions", tool = "OuflexTool", eh203 = "Ouman EH-203"
}

struct Sample: Identifiable {
    var id = UUID()
    let time: Date
    let value: Double
    let segment: Int
}

@MainActor
final class StudioSession: ObservableObject {
    @Published var project = StudioProject.demo() {
        didSet {
            guard oldValue != project else { return }
            if !replaying {
                let key = editKey
                if key == nil || key != previousKey || Date().timeIntervalSince(lastEdit) > 1.4 {
                    remember(oldValue)
                }
                previousKey = key
                lastEdit = Date()
                future.removeAll()
            }
            dirty = project != savedProject
            if latest != nil || mode != .idle || !overrides.isEmpty { stop(clear: true) }
            if let wire, !diagram.blocks.contains(where: { $0.id == wire }) { self.wire = nil }
        }
    }
    struct Edit {
        let project: StudioProject
        let diagram: Int
        let block: UUID?
    }
    private var savedProject: StudioProject?
    private var replaying = false
    private var past = [Edit](), future = [Edit]()
    private var editKey: String?, previousKey: String?
    private var lastEdit = Date.distantPast
    @Published var tick = 0
    @Published var overrides = [UUID: Double]()
    @Published var coding = false
    var pendingSource: String?
    @Published var checking = false
    @Published var wire: UUID?
    @Published var dirty = true
    @Published var projects: [Revision] = []
    @Published var revisions: [Revision] = []
    @Published var diagramIndex = 0
    @Published var selected: UUID?
    @Published var page = StudioPage.graph
    @Published var error: String?
    @Published var notice = "Local draft"
    @Published var importing = false
    @Published var mode = Mode.idle
    @Published var samples = [UUID: [Sample]]()
    @Published var failures = [String: String]()
    @Published var events = [AlarmEvent]()
    @Published var messages = [MessageSlot]()
    @Published var host = ""
    @Published var port = 502
    @Published var unit = 1
    @Published var latest: Date?
    @Published var source = ""
    enum Mode: String {
        case idle = "Stopped", paused = "Paused", simulation = "Simulation", live = "Device · read only"
    }
    let files: ProjectFiles
    let worker: StudioWorker
    private var engine: Simulation?
    private var monitoring: Task<Void, Never>?
    private var lastAlarm = [UUID: Bool]()
    private var segments = [UUID: Int]()
    private var eventFileOK = true

    init(files: ProjectFiles = ProjectFiles(), resources: URL = Bundle.main.resourceURL!) {
        self.files = files
        self.worker = StudioWorker(resources: resources)
        selected = preferredBlock
        do {
            try files.migrate()
            projects = try files.projects()
            if let url = projects.first?.id {
                dirty = false // Launching a saved project must not persist the placeholder diagram.
                try open(url)
            }
        } catch { self.error = error.localizedDescription }
        #if STUDIO_STANDALONE
        // Opening a saved project above normally selects its diagram.
        page = .eh203
        #endif
    }

    var diagram: Diagram { project.diagrams[diagramIndex] }
    private var preferredBlock: UUID? {
        diagram.blocks.first(where: { $0.kind == .sensor })?.id ?? diagram.blocks.first?.id
    }
    var block: Block? { diagram.blocks.first { $0.id == selected } }

    var canUndo: Bool { mode == .idle && !past.isEmpty }
    var canRedo: Bool { mode == .idle && !future.isEmpty }

    private func remember(_ previous: StudioProject) {
        past.append(Edit(project: previous, diagram: diagramIndex, block: selected))
        if past.count > 60 { past.removeFirst() }
    }

    func groupedEdit(_ key: String, action: () -> Void) {
        editKey = key
        defer { editKey = nil }
        action()
    }

    func undo(redo: Bool = false) {
        guard mode == .idle else { return }
        let current = Edit(project: project, diagram: diagramIndex, block: selected)
        guard let edit = redo ? future.popLast() : past.popLast() else { return }
        if redo { past.append(current) } else { future.append(current) }
        previousKey = nil
        replaying = true
        diagramIndex = 0
        project = edit.project
        diagramIndex = min(edit.diagram, project.diagrams.count - 1)
        selected = edit.block
        if block == nil { selected = preferredBlock }
        wire = nil
        replaying = false
        notice = redo ? "Redone" : "Change undone"
    }

    func install(_ next: Diagram, asNew: Bool) throws {
        guard mode == .idle else { throw StudioError("Stop the run before editing.") }
        var copy = project
        if asNew { copy.diagrams.append(next) } else { copy.diagrams[diagramIndex] = next }
        project = try copy.validated()
        chooseDiagram(asNew ? project.diagrams.count - 1 : diagramIndex)
        notice = "Program updated"
    }

    func duplicate(_ b: Block) {
        guard mode == .idle, b.kind != .imported else { return }
        var copy = b
        copy.id = UUID()
        copy.tag = nil
        copy.name += " · copy"
        copy.mapping = nil
        copy.profile = nil
        appendBlock(copy)
    }

    func attempt(_ action: () throws -> Void) {
        do { try action() } catch { self.error = error.localizedDescription }
    }

    func refresh() throws {
        projects = try files.projects()
        revisions = try files.revisions(project.id)
    }

    func save() throws {
        try files.save(project)
        savedProject = project
        previousKey = nil
        dirty = false
        try refresh()
        notice = "Version saved"
    }

    func switchProject(_ next: StudioProject, saved: Bool) throws {
        _ = try next.validated()
        if dirty && project.id != next.id { try save() }
        stop(clear: true)
        selected = nil
        diagramIndex = 0
        replaying = true
        savedProject = saved ? next : nil
        project = next
        replaying = false
        past.removeAll()
        future.removeAll()
        previousKey = nil
        dirty = !saved
        selected = preferredBlock
        host = ""
        messages = []
        events = []
        eventFileOK = false
        page = .graph
        notice = saved ? "Saved version" : "New draft"
        try refresh()
        events = try files.events(project.id)
        eventFileOK = true
    }

    func open(_ url: URL) throws { try switchProject(files.load(url), saved: true) }

    func restore(_ url: URL) throws {
        let restored = try files.restore(url, current: project)
        try switchProject(restored, saved: true)
        notice = "Restored · previous state backed up"
    }

    func chooseDiagram(_ index: Int) {
        stop(clear: true)
        diagramIndex = index
        selected = preferredBlock
        page = .graph
    }

    func addBlock(_ kind: BlockType) {
        let count = diagram.blocks.count
        appendBlock(Block(name: "\(kind.rawValue) \(count + 1)", kind: kind, x: 0, y: 0,
                          unit: [.output, .pi].contains(kind) ? "%" : "",
                          parameter: [.gain, .pi].contains(kind) ? 1 : kind == .delay ? 3 : 0))
    }

    func appendBlock(_ original: Block) {
        guard mode == .idle else { return }
        guard project.diagrams.reduce(0, { $0 + $1.blocks.count }) < 1500 else {
            error = "A project holds at most 1,500 blocks."
            return
        }
        let count = diagram.blocks.count
        var position = count
        while diagram.blocks.contains(where: {
            abs($0.x - Double(32 + position % 3 * 256)) < 195 && abs($0.y - Double(54 + position / 3 * 160)) < 110
        }) { position += 1 }
        var block = original
        block.x = Double(32 + position % 3 * 256)
        block.y = Double(54 + position / 3 * 160)
        wire = nil
        page = .graph
        project.diagrams[diagramIndex].blocks.append(block)
        selected = block.id
    }

    func connect(_ id: UUID, port: String, source: UUID?) {
        guard let i = diagram.blocks.firstIndex(where: { $0.id == id }), mode == .idle else { return }
        var copy = diagram
        copy.blocks[i].inputs[port] = source
        attempt {
            _ = try copy.ordered()
            project.diagrams[diagramIndex] = copy
            stop(clear: true)
        }
    }

    func importFile(_ operation: String) {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [UTType(filenameExtension:
            ["messages": "dat", "connections": "csv"][operation] ?? "ohstudio") ?? .data]
        panel.allowsMultipleSelection = false
        guard panel.runModal() == .OK, let url = panel.url else { return }
        importing = true
        Task {
            defer { importing = false }
            do {
                if operation == "project" {
                    var copy = try files.load(url)
                    copy.id = UUID()
                    copy.name += " · copy"
                    try switchProject(copy, saved: false)
                } else {
                    let bytes = try files.read(url, maxBytes: 4 * 1024 * 1024)
                    let request = StudioRequest(operation: operation, data: bytes)
                    if operation == "connections" {
                        let pins = try await worker.run(request, as: [Pin].self)
                        let next = try StudioProject.imported(pins, name: url.deletingPathExtension().lastPathComponent)
                        try switchProject(next, saved: false)
                        notice = "Imported \(pins.count) ports · CSV"
                    } else {
                        messages = try await worker.run(request, as: [MessageSlot].self)
                        page = .alarms
                        notice = "EK1 · \(messages.count) log entries"
                    }
                }
            } catch { self.error = error.localizedDescription }
        }
    }

    func export() {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = project.name.replacingOccurrences(of: "/", with: "-") + ".ohstudio"
        guard panel.runModal() == .OK, let url = panel.url else { return }
        attempt {
            try files.encode(project).write(to: url, options: .atomic)
            notice = "Backup exported"
        }
    }

    func stop(clear: Bool = false) {
        monitoring?.cancel()
        monitoring = nil
        mode = .idle
        wire = nil
        engine = nil
        overrides = [:]
        if clear {
            tick = 0
            samples = [:]
            latest = nil
            failures = [:]
            lastAlarm = [:]
            source = ""
            segments = [:]
        }
    }

    func pause() {
        guard mode == .simulation else { return }
        monitoring?.cancel()
        monitoring = nil
        mode = .paused
    }

    func step() {
        if mode == .idle { start(.paused) }
        guard mode == .paused else { return }
        do { try scan() } catch { stop(); self.error = error.localizedDescription }
    }

    private func scan() throws {
        guard let values = try engine?.evaluate(at: tick, overrides: overrides) else { return }
        try ingest(values, metadata: [:], errors: [:])
        tick += 1
    }

    func start(_ next: Mode) {
        guard next != .idle, mode == .idle || (mode == .paused && next == .simulation) else { return }
        let points = diagram.blocks.compactMap(LivePoint.init)
        if mode != .paused {
            do {
                _ = try project.validated()
                guard eventFileOK else { throw StudioError("The alarm history could not be opened. Check the project folder.") }
                if next != .live && diagram.diagnostics.contains(where: { !$0.warning }) {
                    checking = true
                    return
                }
                if next == .live && !(1...64).contains(points.count) {
                    throw StudioError("Choose 1–64 I/O points in the diagram.")
                }
                if next == .live && host.isEmpty && points.contains(where: { ["modbus", "ouflex"].contains($0.source) }) {
                    throw StudioError("Enter an IP address for Modbus and Ouflex points.")
                }
                let preset = overrides
                stop(clear: true)
                if next != .live {
                    engine = try Simulation(diagram)
                    overrides = preset
                }
            } catch { self.error = error.localizedDescription; return }
        }
        mode = next
        source = next == .live ? liveSource(points) : "Simulation"
        if next == .paused { return }
        let request = StudioRequest(operation: "poll", host: host.isEmpty ? nil : host, port: port, unit: unit, points: points)
        monitoring = Task { [weak self] in
            while !Task.isCancelled, let self {
                do {
                    if next == .simulation {
                        try scan()
                    } else {
                        let batch = try await worker.run(request, as: SampleBatch.self)
                        try Task.checkCancellation()
                        var values = [UUID: Double]()
                        for (key, result) in batch.values {
                            if let id = UUID(uuidString: key) { values[id] = result.value }
                        }
                        try ingest(values, metadata: batch.values, errors: batch.failures)
                    }
                    try await Task.sleep(nanoseconds: next == .simulation ? 1_000_000_000 : 3_000_000_000)
                } catch {
                    if Task.isCancelled { return }
                    stop()
                    self.error = error.localizedDescription
                    return
                }
            }
        }
    }

    /// Where a live run reads from, e.g. "192.0.2.10:502 · ID 9 + USB · C203/S203".
    func liveSource(_ points: [LivePoint]) -> String {
        let kinds = Set(points.map(\.source))
        var parts = [String]()
        if kinds.contains("modbus") { parts.append("\(host):\(port) · ID \(unit)") }
        if kinds.contains("ouflex") { parts.append("\(host) · Ouflex RPC") }
        if kinds.contains("ouflexc") { parts.append("USB · C203/S203") }
        if kinds.contains("eh800") { parts.append("USB · EH-800") }
        return parts.joined(separator: " + ")
    }

    var liveTransports: [String: Int] {
        diagram.blocks.compactMap(\.mapping).reduce(into: [:]) { $0[$1.transport, default: 0] += 1 }
    }

    func ingest(_ values: [UUID: Double], metadata: [String: SampleBatch.Value], errors: [String: String]) throws {
        let now = Date()
        failures = errors
        for key in errors.keys {
            if let id = UUID(uuidString: key) { segments[id, default: 0] += 1 }
        }
        var updated = samples
        var changed = false
        for b in diagram.blocks {
            guard let value = values[b.id] else { continue }
            let highLimit = mode == .live && b.kind == .alarm && b.mapping?.format != "ek1"
            let displayed = highLimit ? (value > b.parameter ? 1.0 : 0.0) : value
            var series = updated[b.id, default: []]
            series.append(Sample(time: now, value: displayed, segment: segments[b.id, default: 0]))
            updated[b.id] = Array(series.suffix(300))
            let meta = metadata[b.id.uuidString]
            guard ((mode == .simulation || mode == .paused) && b.kind == .alarm) ||
                    (mode == .live && (b.mapping?.format == "ek1" || b.kind == .alarm)) else { continue }
            let active = displayed != 0
            let previous = lastAlarm[b.id]
            lastAlarm[b.id] = active
            if previous == active || (previous == nil && !active) { continue }
            var state = active ? "Active" : "Cleared"
            if let priority = meta?.priority, let group = meta?.group { state += " · P\(priority) · R\(group)" }
            let event = AlarmEvent(source: source, name: diagram.name + " / " + b.name, state: state)
            events.insert(event, at: 0)
            changed = true
        }
        samples = updated
        latest = now
        if changed {
            events = Array(events.prefix(500))
            if eventFileOK { try files.record(events, id: project.id) }
        }
    }

    func number(_ b: Block) -> String {
        if failures[b.id.uuidString] != nil { return "Read error" }
        guard let sample = samples[b.id]?.last else { return "—" }
        if b.kind == .alarm || (source != "Simulation" && b.mapping?.format == "ek1") {
            return sample.value == 0 ? "Normal" : "Active"
        }
        return sample.value.formatted(.number.precision(.fractionLength(0...2))) + " " + b.unit
    }
}
