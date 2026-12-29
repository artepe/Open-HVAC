import SwiftUI

struct OuflexGraph: Encodable {
    struct Operation: Encodable {
        let name: String
        let op: String
        let inputs: [String]
    }

    enum Source: Encodable, Equatable {
        case number(Double)
        case seconds

        func encode(to encoder: Encoder) throws {
            var value = encoder.singleValueContainer()
            switch self {
            case .number(let n): try value.encode(n)
            case .seconds: try value.encode("clock.second")
            }
        }
    }

    private(set) var schema = 1
    let name: String
    var variables = [String: Source]()
    var blocks = [Operation]()

    static func example() -> StudioProject {
        let a = Block(name: "A", kind: .target, x: 42, y: 58, parameter: 7)
        let b = Block(name: "B", kind: .target, x: 42, y: 254, parameter: 11)
        let sum = Block(name: "Total", kind: .sum, x: 345, y: 132, inputs: ["A": a.id, "B": b.id])
        return StudioProject(name: "InternalSum", diagrams: [Diagram(name: "InternalSum", blocks: [a, b, sum])])
    }

    static func clockExample() -> StudioProject {
        let clock = Block(name: "Seconds", kind: .seconds, x: 42, y: 58, unit: "s")
        let offset = Block(name: "Offset", kind: .target, x: 42, y: 254, parameter: 7.25)
        let total = Block(name: "Total", kind: .sum, x: 345, y: 132, inputs: ["A": clock.id, "B": offset.id])
        return StudioProject(name: "ClockSum", diagrams: [Diagram(name: "ClockSum", blocks: [clock, offset, total])])
    }

    init(_ project: StudioProject) throws {
        let checked = try project.validated()
        guard checked.diagrams.count == 1, let diagram = checked.diagrams.first else {
            throw StudioError("The bench compiler needs one diagram. Open the InternalSum example to start.")
        }
        name = diagram.name
        let ordered = try diagram.ordered()
        let names = Dictionary(uniqueKeysWithValues: ordered.map { ($0.id, $0.name) })
        guard Set(names.values).count == names.count else { throw StudioError("Use unique block names.") }
        for b in ordered {
            guard b.mapping == nil, b.pins.isEmpty, b.profile == nil else {
                throw StudioError("Remove external mappings and profiles from \(b.name).")
            }
            switch b.kind {
            case .target where b.inputs.isEmpty:
                variables[b.name] = .number(b.parameter)
            case .seconds where b.inputs.isEmpty:
                guard schema == 1 else { throw StudioError("Use only one seconds block.") }
                variables[b.name] = .seconds
                schema = 2
            case .sum, .difference, .product:
                let ports = b.kind.inputs
                guard b.inputs.count == 2, let a = b.inputs[ports[0]].flatMap({ names[$0] }),
                      let c = b.inputs[ports[1]].flatMap({ names[$0] }) else {
                    throw StudioError("Connect both inputs of \(b.name).")
                }
                let op = b.kind == .sum ? "Add" : b.kind == .product ? "Multiply" : "Subtract"
                blocks.append(Operation(name: b.name, op: op, inputs: [a, c]))
            default:
                throw StudioError("Use only internal setpoints, seconds, sums, products and differences. Check \(b.name).")
            }
        }
        guard variables.count >= 2, !blocks.isEmpty else { throw StudioError("Add two sources and an arithmetic block.") }
    }
}

struct OuflexRequest: Encodable {
    let action: String, graph: OuflexGraph
    let factory, ek1, output, host: String
    let bench: Bool
    let plan, confirmed: String?
}

struct OuflexResult: Decodable {
    let simulated: [String: Double]?
    let cycle: [[String: Double]]?
    let count, current, oldUnit, newUnit, added, removed: Int?
    let plan, sha, error, message: String?
    let ok: Bool?
}

extension StudioWorker {
    // Keep an in-progress transfer independent of UI cancellation. No implicit retries.
    func compileOuflex(_ request: OuflexRequest) throws -> OuflexResult {
        let process = Process(), input = Pipe(), output = Pipe()
        process.executableURL = resources.appendingPathComponent("Python/bin/python3.12")
        process.arguments = ["-I", "-B", resources.appendingPathComponent("Service/ouflex_studio.py").path]
        process.standardInput = input
        process.standardOutput = output
        let data = try JSONEncoder().encode(request)
        try process.run()
        defer { try? input.fileHandleForWriting.close() }
        try input.fileHandleForWriting.write(contentsOf: data)
        try input.fileHandleForWriting.close()
        let reply = output.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        let result = try JSONDecoder().decode(OuflexResult.self, from: reply)
        if let message = result.error { throw StudioError(message) }
        guard process.terminationStatus == 0 else { throw StudioError("Compiler stopped. Check the controller.") }
        return result
    }
}

/// One minute of arithmetic outputs. Values come from the bridge, including after a file readback.
private struct MinutePreview: View {
    let samples: [[String: Double]]
    let outputs: [String]
    let fromFiles: Bool
    @State private var second = 0.0
    @State private var selected = ""

    var body: some View {
        let key = outputs.contains(selected) ? selected : outputs.last ?? ""
        let values = samples.compactMap { $0[key] }
        if values.count == 60, let low = values.min(), let high = values.max() {
            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    Label(fromFiles ? "Device files · 60 samples" : "Diagram · 60 samples",
                          systemImage: fromFiles ? "doc.text.magnifyingglass" : "waveform.path")
                        .foregroundStyle(.secondary)
                    Spacer()
                    if outputs.count > 1 {
                        Picker("Result", selection: Binding(get: { key }, set: { selected = $0 })) {
                            ForEach(outputs, id: \.self) { Text($0).tag($0) }
                        }.frame(maxWidth: 200)
                    } else { Text(key).bold() }
                    Text(values[Int(second)].formatted(.number.precision(.fractionLength(0...6))))
                        .font(.title3.monospacedDigit().bold()).foregroundStyle(Color.accentColor)
                }
                Canvas { context, size in
                    let range = max(high - low, 0.000001)
                    func point(_ i: Int) -> CGPoint {
                        CGPoint(x: 5 + Double(i) / 59 * (size.width - 10),
                                y: high == low ? size.height / 2 : 5 + (high - values[i]) / range * (size.height - 10))
                    }
                    var line = Path()
                    line.addLines(values.indices.map(point))
                    context.stroke(line, with: .color(.accentColor), lineWidth: 2)
                    let p = point(Int(second))
                    var cursor = Path()
                    cursor.move(to: CGPoint(x: p.x, y: 0))
                    cursor.addLine(to: CGPoint(x: p.x, y: size.height))
                    context.stroke(cursor, with: .color(.secondary.opacity(0.55)), lineWidth: 1)
                    context.fill(Path(ellipseIn: CGRect(x: p.x - 4, y: p.y - 4, width: 8, height: 8)),
                                 with: .color(.accentColor))
                }
                .frame(height: 62).background(.quaternary.opacity(0.4), in: RoundedRectangle(cornerRadius: 6))
                HStack {
                    Text("\(Int(second)) s").monospacedDigit().frame(width: 40)
                    Slider(value: $second, in: 0...59, step: 1).accessibilityLabel("Second")
                    Button("+1 s") { second = second == 59 ? 0 : second + 1 }
                }
            }
        }
    }
}

struct StudioCompiler: View {
    @ObservedObject var studio: StudioSession
    @Environment(\.dismiss) private var dismiss
    @State private var factory = ""
    @State private var ek1 = ""
    @State private var host = ""
    @State private var output: URL?
    @State private var checked = false
    @State private var busy = false
    @State private var confirm = false
    @State private var review: OuflexResult?
    @State private var status = "Open an example or validate a diagram. ClockSum simulates one minute on this Mac."
    @State private var simulation = ""
    @State private var samples = [[String: Double]]()
    @State private var outputs = [String]()
    @State private var readback = false

    private var usesClock: Bool {
        studio.project.diagrams.contains { $0.blocks.contains { $0.kind == .seconds } }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 15) {
            HStack {
                Label("Ouflex Application Compiler", systemImage: "cpu").font(.title2.bold())
                Spacer()
                Text("Experimental · 1.8.6").foregroundStyle(.secondary)
                Button("Close") { dismiss() }.keyboardShortcut(.cancelAction)
            }
            GroupBox {
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        Text(studio.project.name).bold().lineLimit(1)
                        Spacer()
                        Button("Open InternalSum") { open(OuflexGraph.example()) }
                        Button("Open ClockSum") { open(OuflexGraph.clockExample()) }
                        Button("Validate and simulate") { run("simulate") }
                    }
                    if !samples.isEmpty {
                        MinutePreview(samples: samples, outputs: outputs, fromFiles: readback)
                    } else if !simulation.isEmpty {
                        Text(simulation).font(.system(.body, design: .monospaced)).lineLimit(3)
                    }
                    Divider()
                    folder("Factory Device", $factory)
                    folder(usesClock ? "Block libraries" : "EK1 Device", $ek1)
                    HStack {
                        Button("Compile on Mac") { run("compile") }
                            .disabled(factory.isEmpty || ek1.isEmpty)
                        if let url = output {
                            Button("Show files") { NSWorkspace.shared.open(url) }
                        }
                    }
                }.padding(9)
            }
            if usesClock {
                Label("Offline only · The clock is simulated on this Mac. Controller transfer is disabled.", systemImage: "desktopcomputer")
                    .foregroundStyle(.secondary)
            } else {
                GroupBox {
                    VStack(alignment: .leading, spacing: 10) {
                        Toggle("This is an isolated bench with all actuators and loads disconnected.", isOn: $checked)
                            .onChange(of: checked) { _, _ in review = nil }
                        HStack {
                            TextField("Controller IPv4", text: $host).textFieldStyle(.roundedBorder)
                                .onChange(of: host) { _, _ in review = nil }
                            Button("Check and back up") { run("preflight") }
                                .disabled(!checked || output == nil || host.isEmpty)
                            Button("Send to controller…") { confirm = true }
                                .buttonStyle(.borderedProminent).tint(.orange)
                                .disabled(!checked || review?.sha == nil)
                        }
                        if let r = review, let hash = r.sha {
                            Text("Verified \(r.count ?? 0) files · Modbus \(r.oldUnit ?? 0) → \(r.newUnit ?? 0) · +\(r.added ?? 0) / −\(r.removed ?? 0) rows")
                            Text("SHA-256  " + hash).font(.system(.caption, design: .monospaced)).textSelection(.enabled)
                            Button("View recovery plan") { reveal(r.plan) }
                        }
                    }.padding(9)
                }
            }
            HStack {
                if busy { ProgressView().controlSize(.small) }
                Text(status).fixedSize(horizontal: false, vertical: true).textSelection(.enabled)
            }
        }
        .padding(22).frame(width: 710)
        .disabled(busy).interactiveDismissDisabled(busy)
        .onAppear { host = studio.host }
        .alert("Replace the application on \(host)?", isPresented: $confirm) {
            Button("Cancel", role: .cancel) {}
            Button("Replace application", role: .destructive) { run("deploy") }
        } message: {
            Text("This replaces \(review?.current ?? 0) application groups. Keep power connected. Recovery requires separate approval. Confirm the reviewed SHA-256 \(review?.sha ?? "").")
        }
    }

    private func open(_ project: StudioProject) {
        do {
            try studio.switchProject(project, saved: false)
            dismiss()
        } catch { status = error.localizedDescription }
    }

    private func reveal(_ path: String?) {
        if let path { NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: path)]) }
    }

    private func folder(_ title: String, _ path: Binding<String>) -> some View {
        HStack {
            Button(title + "…") {
                let panel = NSOpenPanel()
                panel.canChooseDirectories = true
                panel.canChooseFiles = false
                panel.allowsMultipleSelection = false
                if panel.runModal() == .OK, let url = panel.url {
                    path.wrappedValue = url.path
                    samples = []
                    simulation = ""
                    review = nil
                    output = nil
                }
            }.frame(width: 140, alignment: .leading)
            Text(path.wrappedValue.isEmpty ? "Select a local backup" : path.wrappedValue)
                .foregroundStyle(.secondary).lineLimit(1).truncationMode(.middle)
        }
    }

    private func run(_ action: String) {
        guard !busy, studio.mode == .idle else { return }
        if action == "deploy" && (!checked || review?.sha == nil) { return }
        samples = []
        simulation = ""
        let approved = review
        review = nil
        if action == "compile" { output = nil }
        let url = output ?? FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/OpenHVAC Service Pro/Ouflex Compiler")
            .appendingPathComponent(UUID().uuidString)
        busy = true
        status = action == "deploy" ? "Keep power connected. Waiting for startup and readback…" : "Checking…"
        Task {
            defer { busy = false }
            do {
                let request = OuflexRequest(action: action, graph: try OuflexGraph(studio.project),
                    factory: factory, ek1: ek1, output: url.path, host: host, bench: checked,
                    plan: approved?.plan, confirmed: action == "deploy" ? approved?.sha : nil)
                let result = try await studio.worker.compileOuflex(request)
                simulation = "Simulation · " + (result.simulated ?? [:]).sorted { $0.key < $1.key }
                    .map { "\($0.key) = \($0.value.formatted())" }.joined(separator: "    ")
                samples = result.cycle ?? []
                outputs = request.graph.blocks.map(\.name)
                readback = action == "compile"
                switch action {
                case "compile":
                    output = url
                    status = "Compiled \(result.count ?? 0) files locally. Only InternalSum has bench evidence."
                case "preflight":
                    review = result
                    status = "Review the package and recovery plan. Nothing has been sent."
                case "deploy":
                    status = result.ok == true ? "Startup and files verified. Check the calculation separately."
                        : result.message ?? "Check the controller before continuing."
                    output = nil
                    checked = false
                    reveal(result.plan)
                default:
                    status = "Diagram validated locally."
                }
            } catch {
                status = error.localizedDescription
                if action == "deploy" { status += " Check the controller before continuing." }
            }
        }
    }
}
