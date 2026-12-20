import Foundation

struct LivePoint: Encodable {
    let id: String
    let function, address: Int
    let format: String
    let divisor: Double
    let source: String
    let object, property: Int?

    init?(_ block: Block) {
        guard let mapping = block.mapping else { return nil }
        id = block.id.uuidString
        function = mapping.function
        address = mapping.address
        format = mapping.format
        divisor = mapping.divisor
        source = mapping.transport
        object = mapping.object
        property = mapping.property
    }
}

struct SampleBatch: Decodable {
    struct Value: Decodable {
        let value: Double
        let priority, group: Int?
    }
    let values: [String: Value]
    let failures: [String: String]
}

struct MessageSlot: Codable {
    let slot, object_id: Int
    let text: String
}

struct StudioRequest: Encodable {
    let operation: String
    var data: Data?
    var host: String?
    var port: Int?
    var unit: Int?
    var points: [LivePoint]?
}

private struct Response<T: Decodable>: Decodable {
    let result: T?
    let error: String?
}

// Single-use workers keep parsing and device reads out of the web service and main actor.
actor StudioWorker {
    let resources: URL
    init(resources: URL) { self.resources = resources }

    func run<T: Decodable>(_ request: StudioRequest, as: T.Type) async throws -> T {
        let python = resources.appendingPathComponent("Python/bin/python3.12")
        let script = resources.appendingPathComponent("Studio/studio.py")
        let child = Process()
        let input = Pipe(), output = Pipe()
        child.executableURL = python
        child.arguments = ["-I", "-B", script.path]
        child.standardInput = input
        child.standardOutput = output
        let payload = try JSONEncoder().encode(request)
        return try await withTaskCancellationHandler {
            try Task.checkCancellation()
            try child.run()
            defer {
                try? input.fileHandleForWriting.close()
                if child.isRunning { child.terminate() }
            }
            try Task.checkCancellation()
            try input.fileHandleForWriting.write(contentsOf: payload)
            try input.fileHandleForWriting.close()
            let data = output.fileHandleForReading.readDataToEndOfFile()
            child.waitUntilExit()
            try Task.checkCancellation()
            guard child.terminationStatus == 0 else {
                throw StudioError("Python-palvelu keskeytyi (\(child.terminationStatus)).")
            }
            let response = try JSONDecoder().decode(Response<T>.self, from: data)
            guard let result = response.result else { throw StudioError(response.error ?? "Tyhjä vastaus.") }
            return result
        } onCancel: {
            if child.isRunning { child.terminate() }
        }
    }
}

struct WineTool {
    static let home = FileManager.default.homeDirectoryForCurrentUser
    static let standardPrefix = home.appendingPathComponent("Library/Application Support/OpenHVAC Service Pro/Wine/OuflexTool")
    var wine: String
    var prefix: String
    var manager: String

    static func detect(prefix: String = "", wine: String = "", manager: String = "") -> WineTool {
        let fm = FileManager.default
        var wines = [wine, "/opt/homebrew/bin/wine", "/usr/local/bin/wine", "/usr/local/bin/wine64"]
        for base in [home.path + "/Applications", "/Applications"] {
            for edition in ["Stable", "Devel", "Staging"] {
                for bin in ["wine", "wine64"] {
                    wines.append("\(base)/Wine \(edition).app/Contents/Resources/wine/bin/\(bin)")
                }
            }
        }
        let runtime = wines.first { $0.hasPrefix("/") && fm.isExecutableFile(atPath: $0) } ?? ""
        let roots = prefix.isEmpty ? [standardPrefix.path, home.path + "/.wine"] : [prefix]
        for root in roots {
            var candidates = [manager]
            for base in ["Program Files (x86)", "Program Files", ""] {
                for vendor in ["Ouman", "Ouman Oy", ""] {
                    for title in ["Ouflex Tool", "OuflexTool"] {
                        let folder = [root, "drive_c", base, vendor, title].filter { !$0.isEmpty }.joined(separator: "/")
                        candidates.append(folder + "/ProjectManager.exe")
                    }
                }
            }
            if let file = candidates.first(where: { validManager($0, prefix: root) }) {
                return WineTool(wine: runtime, prefix: root, manager: file)
            }
        }
        return WineTool(wine: runtime, prefix: roots[0], manager: "")
    }

    static func validManager(_ path: String, prefix: String) -> Bool {
        guard path.hasPrefix("/"), prefix.hasPrefix("/") else { return false }
        let file = URL(fileURLWithPath: path).resolvingSymlinksInPath()
        let drive = URL(fileURLWithPath: prefix).appendingPathComponent("drive_c").resolvingSymlinksInPath()
        let folder = file.deletingLastPathComponent()
        guard file.path.hasPrefix(drive.path + "/"), file.lastPathComponent.lowercased() == "projectmanager.exe",
              !folder.lastPathComponent.lowercased().replacingOccurrences(of: " ", with: "").contains("batool"),
              let handle = try? FileHandle(forReadingFrom: file) else { return false }
        defer { try? handle.close() }
        return (try? handle.read(upToCount: 2)) == Data([77, 90])
            && ["ApplicationBuilder.exe", "OuFlexDevice.dll", "ProjectManager.exe.config"].allSatisfy {
                FileManager.default.fileExists(atPath: folder.appendingPathComponent($0).path)
            }
    }

    func launch(project: URL? = nil) throws -> Process {
        guard Self.validManager(manager, prefix: prefix), wine.hasPrefix("/"),
              FileManager.default.isExecutableFile(atPath: wine),
              ["wine", "wine64"].contains(URL(fileURLWithPath: wine).lastPathComponent) else {
            throw StudioError("Tarkista Wine, sen ympäristökansio ja Ouflex Toolin asennus.")
        }
        let process = Process()
        let path = URL(fileURLWithPath: wine)
        process.executableURL = path
        process.currentDirectoryURL = URL(fileURLWithPath: manager).deletingLastPathComponent()
        if let project {
            let file = project.resolvingSymlinksInPath()
            guard file.isFileURL, file.pathExtension.lowercased() == "flprj",
                  try file.resourceValues(forKeys: [.isRegularFileKey]).isRegularFile == true else {
                throw StudioError("Valitse paikallinen .flprj-projektitiedosto.")
            }
            // Delegate file association to Wine Explorer. No undocumented Ouflex options.
            process.arguments = ["start", "/unix", file.path]
        } else {
            process.arguments = [manager]
        }
        process.environment = ProcessInfo.processInfo.environment.merging([
            "WINEPREFIX": prefix, "WINEDEBUG": "-all",
            "PATH": path.deletingLastPathComponent().path + ":/usr/bin:/bin:/usr/sbin:/sbin"
        ]) { _, new in new }
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        try process.run()
        return process
    }
}
