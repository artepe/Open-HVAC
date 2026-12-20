import Foundation

struct AlarmEvent: Codable, Identifiable {
    var id = UUID()
    var time = Date()
    var source, name, state: String
}

struct Revision: Identifiable {
    let id: URL
    let time: Date
    let name: String
}

struct ProjectFiles {
    let root: URL
    private let fm = FileManager.default

    private let legacy: URL?

    init(root: URL? = nil) {
        let home = FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/OpenHVAC Service Pro")
        self.root = root ?? home.appendingPathComponent("Engineering Studio 0.9")
        legacy = root == nil ? home.appendingPathComponent("Engineering Studio") : nil
    }

    // Older Service Pro builds cannot decode new block types. Migrate once, preserving all revisions.
    func migrate() throws {
        guard let legacy, !fm.fileExists(atPath: root.path), fm.fileExists(atPath: legacy.path) else { return }
        let stage = root.deletingLastPathComponent().appendingPathComponent(".migration-\(UUID())")
        defer { try? fm.removeItem(at: stage) }
        try fm.copyItem(at: legacy, to: stage)
        try fm.moveItem(at: stage, to: root)
    }

    private func directory(_ id: UUID) -> URL {
        root.appendingPathComponent(id.uuidString)
    }

    func read(_ url: URL, maxBytes: Int = 16 * 1024 * 1024) throws -> Data {
        let properties = try url.resourceValues(forKeys: [.fileSizeKey, .isRegularFileKey])
        guard properties.isRegularFile == true, let size = properties.fileSize, size <= maxBytes else {
            throw StudioError("Valitse tiedosto, jonka koko on enintään \(maxBytes / 1024 / 1024) Mt.")
        }
        let file = try FileHandle(forReadingFrom: url)
        defer { try? file.close() }
        let bytes = try file.read(upToCount: maxBytes + 1) ?? Data()
        guard bytes.count <= maxBytes else { throw StudioError("Tiedosto on liian suuri.") }
        return bytes
    }

    func load(_ url: URL) throws -> StudioProject {
        try JSONDecoder().decode(StudioProject.self, from: read(url)).validated()
    }

    private func ensure(_ dir: URL) throws {
        try fm.createDirectory(at: dir, withIntermediateDirectories: true,
                               attributes: [.posixPermissions: 0o700])
    }

    private func list(_ url: URL) throws -> [URL] {
        try fm.contentsOfDirectory(at: url, includingPropertiesForKeys: [.contentModificationDateKey],
                                   options: .skipsHiddenFiles)
    }

    func revisions(_ id: UUID) throws -> [Revision] {
        let dir = directory(id)
        try ensure(dir)
        return try list(dir).filter { $0.pathExtension == "ohstudio" }.map { url in
            let time = try url.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate ?? .distantPast
            return Revision(id: url, time: time, name: url.lastPathComponent.contains("restore") ? "Ennen palautusta" : "Versio")
        }.sorted { $0.id.lastPathComponent > $1.id.lastPathComponent }
    }

    func projects() throws -> [Revision] {
        try ensure(root)
        var projects = [Revision]()
        for dir in try list(root) {
            guard let id = UUID(uuidString: dir.lastPathComponent),
                  let latest = try revisions(id).first else { continue }
            let name = (try? load(latest.id).name) ?? "Lukuvirhe · \(id.uuidString.prefix(8))"
            projects.append(Revision(id: latest.id, time: latest.time, name: name))
        }
        return projects.sorted { $0.time > $1.time }
    }

    func encode(_ project: StudioProject) throws -> Data {
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys, .prettyPrinted]
        let bytes = try encoder.encode(project.validated())
        guard bytes.count <= 16 * 1024 * 1024 else { throw StudioError("Projekti ylittää 16 Mt.") }
        return bytes
    }

    @discardableResult
    func save(_ project: StudioProject, beforeRestore: Bool = false) throws -> URL {
        let bytes = try encode(project)
        let previous = try revisions(project.id).first
        let now = Int64(Date().timeIntervalSince1970 * 1000000)
        let last = previous.flatMap { Int64($0.id.lastPathComponent.prefix(16)) } ?? 0
        let stamp = max(now, last + 1)
        let suffix = beforeRestore ? "restore" : "save"
        let url = directory(project.id).appendingPathComponent("\(stamp)-\(suffix)-\(UUID()).ohstudio")
        try bytes.write(to: url, options: .atomic)
        return url
    }

    func restore(_ url: URL, current: StudioProject) throws -> StudioProject {
        let version = try load(url)
        guard version.id == current.id else { throw StudioError("Versio kuuluu toiseen projektiin.") }
        try save(current, beforeRestore: true)
        try save(version)
        return version
    }

    private func historyURL(_ id: UUID) -> URL { directory(id).appendingPathComponent("events.json") }

    func events(_ id: UUID) throws -> [AlarmEvent] {
        let url = historyURL(id)
        if !fm.fileExists(atPath: url.path) { return [] }
        return try JSONDecoder().decode([AlarmEvent].self, from: read(url))
    }

    func record(_ events: [AlarmEvent], id: UUID) throws {
        try ensure(directory(id))
        try JSONEncoder().encode(Array(events.prefix(500))).write(to: historyURL(id), options: .atomic)
    }

    static func compare(_ old: StudioProject, _ current: StudioProject) -> [String] {
        var lines: [String] = []
        func change<T: Equatable>(_ label: String, _ a: T, _ b: T) {
            if a != b { lines.append("\(label) · \(a) → \(b)") }
        }
        change("Nimi", old.name, current.name)
        for app in old.diagrams where !current.diagrams.contains(where: { $0.id == app.id }) {
            lines.append("− Sovellus · \(app.name)")
        }
        for app in current.diagrams {
            guard let prev = old.diagrams.first(where: { $0.id == app.id }) else {
                lines.append("+ Sovellus · \(app.name) · \(app.blocks.count) lohkoa")
                continue
            }
            change("Sovellus", prev.name, app.name)
            let before = Dictionary(uniqueKeysWithValues: prev.blocks.map { ($0.id, $0) })
            let after = Dictionary(uniqueKeysWithValues: app.blocks.map { ($0.id, $0) })
            for b in prev.blocks where after[b.id] == nil { lines.append("− \(prev.name) / \(b.name)") }
            for b in app.blocks {
                let key = "\(app.name) / \(b.name)"
                guard let a = before[b.id] else { lines.append("+ \(key)"); continue }
                change(key, a.name, b.name)
                change(key, a.kind.rawValue, b.kind.rawValue)
                change(key + " · arvo", a.parameter, b.parameter)
                change(key + " · toinen parametri", a.upper, b.upper)
                change(key + " · tunnus", a.tag ?? "", b.tag ?? "")
                change(key + " · profiili", a.profile ?? "", b.profile ?? "")
                change(key + " · yksikkö", a.unit, b.unit)
                change(key + " · I/O", a.mapping?.label ?? "—", b.mapping?.label ?? "—")
                if a.x != b.x || a.y != b.y { lines.append("\(key) · siirretty") }
                if a.pins != b.pins { lines.append("\(key) · CSV-viitteet muuttuivat") }
                for port in Set(a.inputs.keys).union(b.inputs.keys).sorted() where a.inputs[port] != b.inputs[port] {
                    let x = a.inputs[port].flatMap { before[$0]?.name } ?? "—"
                    let y = b.inputs[port].flatMap { after[$0]?.name } ?? "—"
                    lines.append("\(key) · \(port) · \(x) → \(y)")
                }
            }
        }
        return lines
    }
}
