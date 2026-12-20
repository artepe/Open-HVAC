import SwiftUI
import Charts
import UniformTypeIdentifiers

struct StudioMonitor: View {
    @ObservedObject var studio: StudioSession
    @State private var confirm = false
    @State private var filter = ""

    private func exportTrend(_ series: [Sample]) {
        let panel = NSSavePanel()
        panel.nameFieldStringValue = "Studio-trend.csv"
        panel.allowedContentTypes = [.commaSeparatedText]
        guard panel.runModal() == .OK, let url = panel.url else { return }
        let iso = ISO8601DateFormatter()
        iso.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        let origin = studio.source == "Simulation" ? "simulation" : "device"
        let id = studio.block?.id.uuidString ?? ""
        let rows = series.map { "\(iso.string(from: $0.time)),\(origin),\(id),\($0.segment),\($0.value)" }
        studio.attempt {
            let text = (["time_utc,source,block_id,segment,value"] + rows).joined(separator: "\n") + "\n"
            try text.write(to: url, atomically: true, encoding: .utf8)
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 15) {
            let used = studio.liveTransports
            let network = (used["modbus"] ?? 0) + (used["ouflex"] ?? 0) > 0
            GroupBox {
                HStack {
                    Label("Device connection", systemImage: "cable.connector").bold()
                    TextField("IP address", text: $studio.host).frame(maxWidth: 200)
                    if (used["modbus"] ?? 0) > 0 || used.isEmpty {
                        Text("Port")
                        TextField("Port", value: $studio.port, format: .number.grouping(.never)).frame(width: 65)
                        Text("ID")
                        TextField("ID", value: $studio.unit, format: .number).frame(width: 45)
                    }
                    Spacer()
                    Button("Start reading…") { confirm = true }
                        .disabled(used.isEmpty || (network && studio.host.isEmpty))
                }.textFieldStyle(.roundedBorder).padding(6).disabled(studio.mode != .idle)
                Text(used.isEmpty ? "Choose the points to monitor in the diagram or add them from the Point library."
                     : Mapping.transports.compactMap { t in used[t.id].map { "\(t.name): \($0)" } }.joined(separator: " · ")
                        + ". Read requests only, about every 3 s. USB controllers are detected automatically; close the Service window's USB connection first.")
                    .font(.caption).foregroundStyle(.secondary).frame(maxWidth: .infinity, alignment: .leading).padding(6)
            }
            .confirmationDialog("Start monitoring: \(studio.liveSource(studio.diagram.blocks.compactMap(LivePoint.init)))?",
                                isPresented: $confirm, titleVisibility: .visible) {
                Button("Read \(studio.diagram.blocks.compactMap(\.mapping).count) points") { studio.start(.live) }
                Button("Cancel", role: .cancel) {}
            } message: { Text("Check the site and the point map. Studio sends read requests only.") }
            HStack {
                Text(studio.block?.name ?? "Choose a point").font(.title2.bold())
                if let b = studio.block { Text(studio.number(b)).font(.title2.monospacedDigit()).foregroundStyle(.teal) }
                Spacer()
                Text(studio.source).foregroundStyle(.secondary)
                if let time = studio.latest { Text(time, style: .time).monospacedDigit() }
            }
            if let b = studio.block, let series = studio.samples[b.id], !series.isEmpty {
                Chart(series) { point in
                    LineMark(x: .value("Time", point.time), y: .value(b.unit, point.value),
                             series: .value("Series", point.segment)).foregroundStyle(.teal)
                    PointMark(x: .value("Time", point.time), y: .value(b.unit, point.value))
                        .symbolSize(9).foregroundStyle(.teal)
                }.chartYScale(domain: .automatic(includesZero: false)).frame(minHeight: 140, maxHeight: 250)
            } else {
                Text("Start a simulation or a read. Choose a point in the table to see its trend.")
                    .foregroundStyle(.secondary).frame(maxWidth: .infinity, minHeight: 145)
                    .background(.quaternary.opacity(0.35), in: RoundedRectangle(cornerRadius: 10))
            }
            if let b = studio.block, let series = studio.samples[b.id], !series.isEmpty {
                let values = series.map(\.value)
                let mean = values.reduce(0) { $0 + $1 / Double(values.count) }
                HStack(spacing: 16) {
                    Text("Min \((values.min() ?? 0).formatted(.number.precision(.fractionLength(0...2))))")
                    Text("Mean \(mean.formatted(.number.precision(.fractionLength(0...2))))")
                    Text("Max \((values.max() ?? 0).formatted(.number.precision(.fractionLength(0...2))))")
                    Spacer()
                    Text("\(series.count) samples")
                    Button("Export trend…") { exportTrend(series) }
                }.monospacedDigit().foregroundStyle(.secondary)
            }
            HStack {
                TextField("Filter by name", text: $filter).textFieldStyle(.roundedBorder).frame(width: 200)
                Spacer()
                Text("Last 300 samples per point").font(.caption).foregroundStyle(.secondary)
            }
            Table(studio.diagram.blocks.filter { filter.isEmpty || $0.name.localizedCaseInsensitiveContains(filter) },
                  selection: $studio.selected) {
                TableColumn("Point", value: \.name)
                TableColumn("Type") { b in Text(b.kind.rawValue) }
                TableColumn("I/O · zero-based") { b in Text(b.mapping?.label ?? "—") }
                TableColumn("Value") { b in Text(studio.number(b)).monospacedDigit() }
                TableColumn("Quality") { b in
                    if let reason = studio.failures[b.id.uuidString] {
                        Text(reason).foregroundStyle(.orange).help(reason)
                    } else if studio.samples[b.id]?.last != nil {
                        Text(studio.mode == .idle ? "Stopped" : studio.mode == .live ? "Read" : "Simulated")
                    } else { Text("No sample").foregroundStyle(.secondary) }
                }
            }.frame(minHeight: 150)
        }.padding(20)
    }
}

struct StudioAlarms: View {
    @ObservedObject var studio: StudioSession
    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Text("Alarm history").font(.title2.bold())
                Spacer()
                Button("Import EK1 message log…") { studio.importFile("messages") }
            }
            Text("State changes · the 500 newest per project · simulation and monitoring are marked by source.")
                .foregroundStyle(.secondary)
            Table(studio.events) {
                TableColumn("Time") { e in Text(e.time.formatted(date: .numeric, time: .standard)) }
                TableColumn("Source", value: \.source)
                TableColumn("Point", value: \.name)
                TableColumn("State") { e in
                    Text(e.state).foregroundStyle((e.state.hasPrefix("Active") || e.state.hasPrefix("Aktiivinen")) ? Color.orange : Color.secondary)
                }
            }.overlay { if studio.events.isEmpty { Text("No state changes seen.").foregroundStyle(.secondary) } }
            Text("EK1 · msgdata.dat").font(.headline)
            Text("Local preview in slot order. The time order is unknown.").foregroundStyle(.secondary)
            List(studio.messages, id: \.slot) { slot in
                HStack {
                    Text("#\(slot.slot) · \(String(slot.object_id))").font(.body.monospaced())
                    Text(slot.text).textSelection(.enabled)
                }
            }.frame(minHeight: 120, maxHeight: 210)
        }.padding(20)
    }
}

struct StudioVersions: View {
    @ObservedObject var studio: StudioSession
    @State private var version: URL?
    @State private var confirm = false
    @State private var differences: [String] = []
    @State private var readable = false

    func compare() {
        readable = false
        differences = []
        guard let version else { return }
        studio.attempt {
            let previous = try studio.files.load(version)
            differences = ProjectFiles.compare(previous, studio.project)
            readable = true
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack {
                Text("Project versions").font(.title2.bold())
                Spacer()
                Button("Open backup…") { studio.importFile("project") }
                Button("Export backup…") { studio.export() }
            }
            HStack {
                Text("Project")
                TextField("Name", text: $studio.project.name)
                Text("Application")
                TextField("Name", text: $studio.project.diagrams[studio.diagramIndex].name)
            }.textFieldStyle(.roundedBorder).disabled(studio.mode != .idle)
            Text("The backup holds the local diagram, port references and I/O mappings. Logs stay on the Mac.")
                .foregroundStyle(.secondary)
            HSplitView {
                List(studio.revisions, selection: $version) { item in
                    VStack(alignment: .leading, spacing: 4) {
                        Text(item.time.formatted(date: .numeric, time: .standard)).monospacedDigit()
                        Text(item.name).foregroundStyle(.secondary).font(.caption)
                    }.padding(.vertical, 4)
                }.frame(minWidth: 190, idealWidth: 225, maxWidth: 300)
                VStack(alignment: .leading, spacing: 12) {
                    Text("Selected version → current draft").font(.headline)
                    if readable {
                        if differences.isEmpty { Text("No changes.") }
                        List(differences.indices, id: \.self) { i in Text(differences[i]).textSelection(.enabled) }
                    } else { Text("Save a version and select it to compare.").foregroundStyle(.secondary) }
                    Spacer()
                    Button("Restore selected version…") { confirm = true }
                        .disabled(!readable || studio.mode != .idle)
                }.padding().frame(minWidth: 360, maxWidth: .infinity, alignment: .leading)
            }
            Button("Show project folder in Finder") { NSWorkspace.shared.open(studio.files.root) }.buttonStyle(.link)
        }.padding(20)
        .onChange(of: version) { _, _ in compare() }
        .onChange(of: studio.project) { _, _ in compare() }
        .confirmationDialog("Restore the local version?", isPresented: $confirm, titleVisibility: .visible) {
            Button("Back up current and restore") {
                if let version { studio.attempt { try studio.restore(version) } }
            }
        } message: { Text("Restoring creates a new version. No connection is made to the controller.") }
    }
}

@MainActor
final class ToolSession: ObservableObject {
    @Published var tool: WineTool
    @Published var message = ""
    @Published var running = false
    private var child: Process?
    private let defaults = UserDefaults.standard

    init() {
        tool = WineTool.detect(prefix: defaults.string(forKey: "studio.prefix") ?? "",
                               wine: defaults.string(forKey: "studio.wine") ?? "",
                               manager: defaults.string(forKey: "studio.manager") ?? "")
    }

    func choose(_ type: String) {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = type == "prefix"
        panel.canChooseFiles = !panel.canChooseDirectories
        panel.showsHiddenFiles = true
        panel.treatsFilePackagesAsDirectories = true
        guard panel.runModal() == .OK, let url = panel.url else { return }
        switch type {
        case "wine": tool.wine = url.path
        case "prefix": tool = WineTool.detect(prefix: url.path, wine: tool.wine)
        default:
            var parent = url.deletingLastPathComponent()
            while parent.lastPathComponent != "drive_c", parent.path != "/" {
                parent = parent.deletingLastPathComponent()
            }
            let prefix = parent.deletingLastPathComponent().path
            guard WineTool.validManager(url.path, prefix: prefix) else {
                message = "Choose ProjectManager.exe in the folder of the Ouflex Tool installed in the Wine prefix."
                return
            }
            tool.prefix = prefix
            tool.manager = url.path
        }
        remember()
    }

    func remember() {
        message = ""
        defaults.set(tool.wine, forKey: "studio.wine")
        defaults.set(tool.prefix, forKey: "studio.prefix")
        defaults.set(tool.manager, forKey: "studio.manager")
    }

    func launch(project: URL?) {
        do {
            let process = try tool.launch(project: project)
            child = process
            running = true
            message = "Launch request sent. Check the separate Wine window."
            process.terminationHandler = { [weak self] result in
                let status = result.terminationStatus
                Task { @MainActor in
                    self?.message = "The Wine process ended · code \(status)."
                    self?.running = false
                    self?.child = nil
                }
            }
        } catch { message = error.localizedDescription }
    }

    func stop() {
        if let child, child.isRunning { child.terminate() }
    }
}

struct StudioTool: View {
    @ObservedObject var launcher: ToolSession
    @State private var confirm = false
    @State private var confirmStop = false
    @State private var project: URL?

    private func path(_ label: String, _ path: String, key: String) -> some View {
        HStack {
            VStack(alignment: .leading, spacing: 6) {
                Text(label).font(.headline)
                Text(path.isEmpty ? "Not found" : path).textSelection(.enabled).foregroundStyle(.secondary)
                    .lineLimit(3).truncationMode(.middle)
            }
            Spacer()
            Button("Choose…") { launcher.choose(key) }
        }.padding(10)
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 18) {
                Label("OuflexTool · experimental Wine launch", systemImage: "macwindow").font(.title2.bold())
                Text("Studio opens the original Project Manager without command-line options. Ouman's license terms and activation stay as they are. The program runs in its own window.")
                GroupBox {
                    path("Wine", launcher.tool.wine, key: "wine")
                    Divider()
                    path("Wine prefix", launcher.tool.prefix, key: "prefix")
                    Divider()
                    path("Project Manager", launcher.tool.manager, key: "manager")
                }.disabled(launcher.running)
                HStack {
                    Button("Detect again") {
                        launcher.tool = WineTool.detect()
                        launcher.remember()
                    }.disabled(launcher.running)
                    if launcher.running {
                        Button("Stop Wine process…") { confirmStop = true }
                    } else {
                        Button("Launch OuflexTool…") { project = nil; confirm = true }.buttonStyle(.borderedProminent)
                            .disabled(launcher.tool.manager.isEmpty || launcher.tool.wine.isEmpty)
                    }
                    Button("Open .flprj…") {
                        let panel = NSOpenPanel()
                        panel.allowedContentTypes = [UTType(filenameExtension: "flprj") ?? .data]
                        panel.allowsMultipleSelection = false
                        guard panel.runModal() == .OK, let file = panel.url else { return }
                        project = file
                        confirm = true
                    }.disabled(launcher.running || launcher.tool.manager.isEmpty || launcher.tool.wine.isEmpty)
                }
                Text("Opening a project uses the file association of the chosen Wine prefix. Open only trusted .flprj files. A Studio project cannot be converted to the OuflexTool format.")
                    .font(.caption).foregroundStyle(.secondary)
                if !launcher.message.isEmpty { Text(launcher.message).bold() }
                Divider()
                Label("Verified locally", systemImage: "checkmark.circle").font(.headline)
                Text("Diagram editing, Open-HVAC connection CSV, project versions and local restore.")
                Label("Experimental", systemImage: "flask").font(.headline).foregroundStyle(.orange)
                Text("Device mappings, EK1 decoding and the simplified simulation. In the M1 test the OuflexTool 2.13.6 installer stopped on Wine 11.0 and 11.23. Finding the files does not prove the program works.")
                HStack {
                    Link("Ouman product page", destination: URL(string: "https://ouman.fi/tuote/ouman-ouflex/ouflex-tool-ohjelmointityokalu/")!)
                    Link("Ouman download folder", destination: URL(string: "https://ouflextool.ouman.net/downloads/Info/Old%20Ouflex%20Tool/")!)
                }
            }.frame(maxWidth: 760, alignment: .leading).padding(28)
        }.frame(maxWidth: .infinity)
        .confirmationDialog("Open the external OuflexTool?", isPresented: $confirm, titleVisibility: .visible) {
            Button("Launch") { launcher.launch(project: project) }
        } message: {
            Text((project.map { "Wine opens the file " + $0.lastPathComponent + " with its registered application. " } ?? "") +
                 "The external program can change devices. Use it only with your own access rights.")
        }
        .confirmationDialog("Stop the launched process?", isPresented: $confirmStop, titleVisibility: .visible) {
            Button("Stop", role: .destructive) { launcher.stop() }
        } message: { Text("Unsaved OuflexTool changes may be lost.") }
    }
}
