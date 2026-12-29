import AppKit
import SwiftUI

/// The lower part of the page: what the design becomes and how it behaves.
struct DesignPanels: View {
    @ObservedObject var design: DesignSession

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 2) {
                ForEach(DesignSession.Panel.allCases, id: \.self) { panel in
                    Button { design.panel = panel } label: {
                        HStack(spacing: 4) {
                            Text(panel.rawValue)
                            if let count = badge(panel) {
                                Text("\(count)").font(.caption2.bold().monospacedDigit()).padding(.horizontal, 5).background(.orange.opacity(0.25), in: Capsule())
                            }
                        }.font(.callout).padding(.horizontal, 9).padding(.vertical, 5).contentShape(Rectangle())
                            .background(design.panel == panel ? Color.accentColor.opacity(0.16) : .clear, in: RoundedRectangle(cornerRadius: 6))
                    }.buttonStyle(.plain).foregroundStyle(design.panel == panel ? Color.accentColor : .primary)
                }
                Spacer(minLength: 0)
            }.padding(.horizontal, 8).padding(.vertical, 5).background(.bar)
            Divider()
            Group {
                switch design.panel {
                case .problems: ProblemPanel(design: design)
                case .order: OrderPanel(design: design)
                case .trend: TrendPanel(design: design)
                case .alarms: AlarmPanel(design: design)
                case .plant: PlantPanel(design: design)
                case .display: DisplayPanel(design: design)
                case .objects: ObjectPanel(design: design)
                case .registers: RegisterPanel(design: design)
                case .packages: PackagePanel(design: design)
                }
            }.frame(maxWidth: .infinity, maxHeight: .infinity)
        }.background(Color(nsColor: .controlBackgroundColor))
    }

    private func badge(_ panel: DesignSession.Panel) -> Int? {
        let count = switch panel {
        case .problems: design.state?.problems.count ?? 0
        case .alarms: design.snapshot?.alarms.filter { $0.active || !$0.acknowledged }.count ?? 0
        default: 0
        }
        return count > 0 ? count : nil
    }
}

/// A short text in the middle of a panel that has nothing to show yet.
struct PanelNote: View {
    let text: String
    init(_ text: String) { self.text = text }
    var body: some View {
        Text(text).foregroundStyle(.secondary).multilineTextAlignment(.center).padding(24).frame(maxWidth: .infinity, maxHeight: .infinity)
    }
}

private struct ProblemPanel: View {
    @ObservedObject var design: DesignSession

    var body: some View {
        if let state = design.state, !state.problems.isEmpty {
            List(state.problems, id: \.self) { problem in
                HStack(alignment: .firstTextBaseline, spacing: 9) {
                    Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange)
                    Button(problem.where) { design.reveal(problem.where) }.buttonStyle(.link)
                    Text(problem.message).textSelection(.enabled)
                }
            }
        } else if let summary = design.state?.summary {
            PanelNote("No problems. The design was compiled in memory into \(summary.objects) objects, \(summary.pages) menu pages and \(summary.registers) Modbus rows.\nNothing has been sent anywhere.")
        }
    }
}

/// The order in which the blocks of a group run, and what each one takes from an earlier round.
private struct OrderPanel: View {
    struct Row: Identifiable {
        let id: Int
        let name, type, before, earlier, other: String
    }
    @ObservedObject var design: DesignSession

    private var rows: [Row] {
        (design.current?.blocks ?? []).filter { $0.order > 0 }.sorted { $0.order < $1.order }.map { block in
            func sources(_ kind: String) -> String {
                var names = [String]()
                for wire in block.inputs where wire.kind == kind {
                    let name = wire.source?.components(separatedBy: ".").first ?? wire.text
                    if !names.contains(name) { names.append(name) }
                }
                return names.joined(separator: ", ")
            }
            return Row(id: block.order, name: block.name, type: block.type, before: sources("same round"), earlier: sources("previous round"), other: sources("other group"))
        }
    }

    var body: some View {
        let rows = rows
        if rows.isEmpty { PanelNote("The order is worked out when the wires of the group have no problems.") } else {
            Table(rows, selection: Binding(get: { rows.first { $0.name == design.selected }?.id }, set: { id in if let row = rows.first(where: { $0.id == id }) { design.selection = [row.name] } })) {
                TableColumn("No.") { Text("\($0.id)").monospacedDigit() }.width(36)
                TableColumn("Block", value: \.name).width(min: 100, ideal: 150)
                TableColumn("Type", value: \.type).width(min: 90, ideal: 130)
                TableColumn("Runs after", value: \.before)
                TableColumn("From the previous round") { Text($0.earlier).foregroundStyle(.orange) }
                TableColumn("From other groups", value: \.other)
            }
        }
    }
}

private struct AlarmPanel: View {
    @ObservedObject var design: DesignSession

    var body: some View {
        if let alarms = design.snapshot?.alarms, !alarms.isEmpty {
            List(alarms.sorted { rank($0) < rank($1) }) { alarm in
                let (icon, color, text) = look(alarm)
                HStack(spacing: 10) {
                    Image(systemName: icon).foregroundStyle(color).frame(width: 20)
                    Text(text).foregroundStyle(rank(alarm) == 3 ? .secondary : .primary).frame(width: 180, alignment: .leading)
                    Button(alarm.name) { design.reveal(alarm.name) }.buttonStyle(.link).frame(width: 170, alignment: .leading)
                    Text(alarm.text.components(separatedBy: "|").first ?? "").lineLimit(1)
                    Spacer()
                    if !alarm.acknowledged { Button("Acknowledge") { design.acknowledge(alarm.name) }.controlSize(.small) }
                }
            }
        } else { PanelNote(design.simulating ? "The design has no alarms." : "Run the simulation to see the alarms of the design.") }
    }

    private func rank(_ alarm: TrialSnapshot.Alarm) -> Int { alarm.active ? (alarm.acknowledged ? 1 : 0) : alarm.acknowledged ? 3 : 2 }

    private func look(_ alarm: TrialSnapshot.Alarm) -> (String, Color, String) {
        [("bell.fill", .red, "Active"), ("bell.fill", .orange, "Active, acknowledged"), ("bell.badge", .orange, "Ended, not acknowledged"), ("bell", .secondary, "Normal")][rank(alarm)]
    }
}

/// What surrounds the application in the trial: weather, hot water use, network pressures and broken pumps.
private struct PlantPanel: View {
    @ObservedObject var design: DesignSession

    var body: some View {
        if let plant = design.snapshot?.plant {
            HStack(alignment: .top, spacing: 34) {
                VStack(alignment: .leading, spacing: 9) {
                    Text("Surroundings").font(.headline)
                    PlantSlider(label: "Outdoor temperature", unit: "°C", range: -35...25, digits: 0, value: plant.outdoor) { send("outdoor", $0) }
                    PlantSlider(label: "Hot water use", unit: "kg/s", range: 0...0.8, digits: 2, value: plant.tap) { send("tap", $0) }
                    PlantSlider(label: "L1 pressure", unit: "bar", range: 0...3, digits: 1, value: design.value("L1Pressure") ?? 0) { send("L1", $0) }
                    PlantSlider(label: "L2 pressure", unit: "bar", range: 0...3, digits: 1, value: design.value("L2Pressure") ?? 0) { send("L2", $0) }
                }.frame(width: 360)
                VStack(alignment: .leading, spacing: 9) {
                    Text("Circuits").font(.headline)
                    ForEach(plant.valves.keys.sorted(), id: \.self) { name in
                        HStack(spacing: 14) {
                            Text(name).bold().frame(width: 28, alignment: .leading)
                            Text("valve \((plant.valves[name] ?? 0).fixed(0)) %").monospacedDigit().frame(width: 90, alignment: .leading)
                            Text(plant.rooms[name].map { "room \($0.fixed(1)) °C" } ?? "").monospacedDigit().frame(width: 110, alignment: .leading)
                            Toggle("Pump broken", isOn: Binding(get: { plant.broken.contains(name) }, set: { broken in
                                let names = broken ? plant.broken + [name] : plant.broken.filter { $0 != name }
                                design.trial("process", ["broken": .list(names.map { .text($0) })])
                            }))
                        }
                    }
                    Text("District heating supply \(plant.primary.fixed(0)) °C").foregroundStyle(.secondary)
                    Text("A simple energy balance with round numbers. It describes no real building.").font(.caption).foregroundStyle(.secondary)
                }
                Spacer(minLength: 0)
            }.padding(14).frame(maxHeight: .infinity, alignment: .top)
        } else {
            PanelNote(design.state?.plant == true ? "Turn Plant on and run the simulation to see the heat distribution centre."
                      : "The simulated heat distribution centre needs the points of the three-circuit example. Without it, hold the sensors at values of your own.")
        }
    }

    private func send(_ key: String, _ value: Double) { design.trial("process", [key: .number(value)]) }
}

private struct PlantSlider: View {
    let label, unit: String
    let range: ClosedRange<Double>
    let digits: Int
    let value: Double
    let send: (Double) -> Void
    @State private var draft: Double?

    var body: some View {
        HStack {
            Text(label).frame(width: 140, alignment: .leading)
            Slider(value: Binding(get: { min(max(draft ?? value, range.lowerBound), range.upperBound) }, set: { draft = $0 }), in: range) { editing in
                if !editing, let draft {
                    let scale = pow(10.0, Double(digits))
                    send((draft * scale).rounded() / scale)
                    self.draft = nil
                }
            }.accessibilityLabel(label)
            Text((draft ?? value).fixed(digits) + " " + unit).monospacedDigit().frame(width: 76, alignment: .trailing)
        }.font(.callout)
    }
}

struct DisplayPage: Decodable {
    struct Row: Decodable {
        let label, value: String
        let page: Int?
        let heading, edit: Bool
        let level: Int
    }
    let number: Int
    let title: String
    let rows: [Row]
}

/// The menus as the finished files define them, with the values of the trial, and an editor for the pages of the design.
private struct DisplayPanel: View {
    @ObservedObject var design: DesignSession
    @State private var path = [Int]()
    @State private var page: DisplayPage?
    @State private var message = ""
    @State private var edited = ""

    var body: some View {
        HStack(alignment: .top, spacing: 18) {
            VStack(alignment: .leading, spacing: 6) {
                HStack {
                    Button { path = [] } label: { Image(systemName: "house") }.help("Start page")
                    Button { path.removeLast() } label: { Image(systemName: "chevron.left") }.disabled(path.isEmpty).help("Back")
                    Text("The rows and values come from the compiled files. The look is our own.").font(.caption).foregroundStyle(.secondary)
                }.controlSize(.small)
                screen
            }.frame(width: 430)
            Divider()
            editor
        }.padding(12)
            .task(id: "\(path.last ?? 0) \(design.snapshot?.elapsed ?? -1) \(design.snapshot?.held.count ?? 0) \(design.state?.text.hashValue ?? 0)") {
                do {
                    page = try await design.ask("screen", path.last.map { ["number": .number(Double($0))] } ?? [:])
                    message = ""
                } catch {
                    if !path.isEmpty { path = [] } else { page = nil; message = error.localizedDescription }
                }
            }
    }

    private var screen: some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(page.map { $0.title.isEmpty ? "Start page" : $0.title } ?? message).font(.system(.body, design: .monospaced).bold()).padding(.horizontal, 10).padding(.vertical, 6)
                .frame(maxWidth: .infinity, alignment: .leading).background(Color.primary.opacity(0.1))
            ScrollView {
                VStack(spacing: 0) {
                    ForEach(Array((page?.rows ?? []).enumerated()), id: \.offset) { _, row in
                        HStack {
                            Text(row.label).bold(row.heading).lineLimit(1)
                            if row.level > 0 { Image(systemName: "lock").font(.caption2).foregroundStyle(.secondary).help("Access level \(row.level)") }
                            Spacer(minLength: 8)
                            Text(row.value).lineLimit(1)
                            if row.page != nil { Image(systemName: "chevron.right").font(.caption2) } else if row.edit { Image(systemName: "pencil").font(.caption2).foregroundStyle(.secondary) }
                        }.font(.system(.callout, design: .monospaced)).padding(.horizontal, 10).padding(.vertical, 3).contentShape(Rectangle())
                            .onTapGesture { if let next = row.page { path.append(next) } }
                    }
                }
            }
        }.background(Color.primary.opacity(0.04)).clipShape(RoundedRectangle(cornerRadius: 8))
            .overlay(RoundedRectangle(cornerRadius: 8).stroke(.secondary.opacity(0.5)))
    }

    /// The pages of the design as lists of rows. A row is a name, or an object like {"page": "L1Settings"}.
    @ViewBuilder private var editor: some View {
        let pages = design.state?.pages ?? []
        VStack(alignment: .leading, spacing: 7) {
            HStack {
                Picker("Page", selection: Binding(get: { pages.contains { $0.name == edited } ? edited : pages.first?.name ?? "" }, set: { edited = $0 })) {
                    ForEach(pages, id: \.name) { Text($0.name).tag($0.name) }
                }.fixedSize()
                Button { design.perform { try await design.edit("add_page"); edited = design.state?.made?.string ?? edited } } label: { Image(systemName: "plus") }.help("Add a page")
            }
            if let shown = pages.first(where: { $0.name == edited }) ?? pages.first {
                CommitField("Title, English|Finnish", shown.title, design: design) { change(shown, "title", .text($0)) }
                ScrollView {
                    VStack(spacing: 4) {
                        ForEach(Array(shown.rows.enumerated()), id: \.offset) { index, row in
                            HStack(spacing: 4) {
                                CommitField("Row", Self.text(row), design: design) { typed in replace(shown, index, Self.row(typed)) }.font(.body.monospaced())
                                Button { swap(shown, index) } label: { Image(systemName: "arrow.up") }.disabled(index == 0).help("Move up")
                                Button { replace(shown, index, nil) } label: { Image(systemName: "minus") }.help("Delete the row")
                            }
                        }
                    }
                }
                HStack {
                    Menu("Add a row") {
                        ForEach(DesignLibrary.sections, id: \.0) { section, title in
                            Menu(title) {
                                ForEach((design.state?.points ?? []).filter { $0.section == section }) { point in
                                    Button("\(point.name)  ·  \(point.title)") { change(shown, "rows", .list(shown.rows + [.text(point.name)])) }
                                }
                            }
                        }
                        Menu("Link to a page") {
                            ForEach(pages.filter { $0.name != shown.name }, id: \.name) { page in
                                Button(page.name) { change(shown, "rows", .list(shown.rows + [.object(["page": .text(page.name)])])) }
                            }
                        }
                    }.fixedSize()
                    Spacer()
                    Button("Delete the page", role: .destructive) { design.change("remove_page", ["name": .text(shown.name)]) }
                }
            } else { PanelNote("The design has no menu pages of its own.") }
        }.textFieldStyle(.roundedBorder).controlSize(.small).disabled(design.simulating)
    }

    static func text(_ row: JSON) -> String {
        if let name = row.string { return name }
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.sortedKeys, .withoutEscapingSlashes]
        return (try? encoder.encode(row)).map { String(decoding: $0, as: UTF8.self) } ?? ""
    }

    static func row(_ typed: String) -> JSON? {
        let text = typed.trimmingCharacters(in: .whitespaces)
        if text.isEmpty { return nil }
        return text.hasPrefix("{") ? (try? JSONDecoder().decode(JSON.self, from: Data(text.utf8))) ?? .text(text) : .text(text)
    }

    private func change(_ page: DesignState.Page, _ key: String, _ value: JSON) { design.change("set_page", ["name": .text(page.name), "key": .text(key), "value": value]) }

    private func replace(_ page: DesignState.Page, _ index: Int, _ row: JSON?) {
        var rows = page.rows
        if let row { rows[index] = row } else { rows.remove(at: index) }
        change(page, "rows", .list(rows))
    }

    private func swap(_ page: DesignState.Page, _ index: Int) {
        var rows = page.rows
        rows.swapAt(index, index - 1)
        change(page, "rows", .list(rows))
    }
}

/// Rows that belong to a part of the application, such as the settings or the I/O card.
protocol PartOfApplication { var role: String { get } }

struct GeneratedObject: Decodable, Identifiable, PartOfApplication {
    let id: Int
    let kind, role, name, point, path, text, used: String
    var words: String { "\(id) \(kind) \(role) \(name) \(point) \(text)" }
}

/// A list that is asked from the session again when the design changes, with a search field above it.
private struct SearchedList<Item: Decodable & Sendable & PartOfApplication, Content: View, Extra: View>: View {
    @ObservedObject var design: DesignSession
    let action: String
    let words: (Item) -> String
    @ViewBuilder let extra: ([Item]) -> Extra
    @ViewBuilder let content: ([Item]) -> Content
    @State private var items = [Item]()
    @State private var search = ""
    @State private var role = ""
    @State private var message = ""

    var body: some View {
        let found = items.filter { (role.isEmpty || $0.role == role) && (search.isEmpty || words($0).localizedCaseInsensitiveContains(search)) }
        VStack(spacing: 0) {
            HStack {
                TextField("Search", text: $search).textFieldStyle(.roundedBorder).frame(width: 240)
                Picker("Part", selection: $role) {
                    Text("All parts").tag("")
                    ForEach(Set(items.map(\.role)).sorted(), id: \.self) { Text($0).tag($0) }
                }.labelsHidden().fixedSize()
                Text("\(found.count) of \(items.count)").font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                Spacer()
                extra(items)
            }.controlSize(.small).padding(7)
            if message.isEmpty { content(found) } else { PanelNote(message) }
        }.task(id: design.state?.text) {
            do {
                items = try await design.ask(action)
                message = ""
            } catch { message = error.localizedDescription }
        }
    }
}

private struct ObjectPanel: View {
    @ObservedObject var design: DesignSession

    var body: some View {
        SearchedList<GeneratedObject, _, _>(design: design, action: "objects", words: \.words) { _ in
            Text("Generated in memory. The numbers are object IDs.").font(.caption).foregroundStyle(.secondary)
        } content: { items in
            Table(items) {
                TableColumn("Object") { Text(String($0.id)).monospacedDigit() }.width(78)
                TableColumn("Class", value: \.kind).width(min: 90, ideal: 120)
                TableColumn("Part", value: \.role).width(min: 80, ideal: 100)
                TableColumn("Point", value: \.point).width(min: 100, ideal: 150)
                TableColumn("Object name", value: \.name)
                TableColumn("Display text", value: \.text)
                TableColumn("Used by") { Text($0.used).help($0.used) }
                TableColumn("Folder") { Text($0.path.replacingOccurrences(of: "objects/", with: "", options: .anchored)).truncationMode(.head).help($0.path) }
            }
        }
    }
}

struct ModbusRow: Decodable, Identifiable, PartOfApplication {
    let address, count, object, property, unit: Int
    let form, name, text, role, what: String
    let write: Bool
    var id: Int { address }
    var words: String { "\(address) \(name) \(text) \(what) \(form)" }

    static func csv(_ rows: [ModbusRow]) -> String {
        func cell(_ text: String) -> String { text.contains { ",\"\n".contains($0) } ? "\"\(text.replacingOccurrences(of: "\"", with: "\"\""))\"" : text }
        let lines = rows.map { row in
            [String(row.unit), String(row.address), String(row.count), row.form, row.write ? "read/write" : "read", row.name, row.what, row.text, String(row.object), String(row.property)].map(cell).joined(separator: ",")
        }
        return (["unit,register,count,format,access,point,part,text,object,property"] + lines).joined(separator: "\n") + "\n"
    }
}

private struct RegisterPanel: View {
    @ObservedObject var design: DesignSession

    var body: some View {
        SearchedList<ModbusRow, _, _>(design: design, action: "registers", words: \.words) { items in
            Button("Save as CSV…") { save(items) }.disabled(items.isEmpty)
        } content: { items in
            Table(items) {
                TableColumn("Register") { Text(String($0.address)).monospacedDigit() }.width(64)
                TableColumn("Format", value: \.form).width(min: 150, ideal: 190)
                TableColumn("Access") { Text($0.write ? "read and write" : "read") }.width(96)
                TableColumn("Point", value: \.name).width(min: 120, ideal: 160)
                TableColumn("Shows", value: \.what).width(min: 80, ideal: 130)
                TableColumn("Display text", value: \.text)
                TableColumn("Object") { Text($0.object == 0 ? "–" : String($0.object)).monospacedDigit() }.width(84)
                TableColumn("Property") { Text(String($0.property)).monospacedDigit() }.width(60)
            }
        }
    }

    private func save(_ rows: [ModbusRow]) {
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.commaSeparatedText]
        panel.nameFieldStringValue = "\(design.state?.name ?? "Application") Modbus.csv"
        guard panel.runModal() == .OK, let url = panel.url else { return }
        design.perform { try ModbusRow.csv(rows).write(to: url, atomically: true, encoding: .utf8) }
    }
}

struct FolderComparison: Decodable {
    struct Files: Decodable { let same: Int; let added, removed, changed: [String] }
    struct Object: Decodable, Identifiable { let id: Int; let kind, name: String; let fields: [String]? }
    struct Objects: Decodable { let same: Int; let added, removed, changed: [Object] }
    struct Registers: Decodable { let unit: [Int]; let same, added, removed: Int }
    let files, blocks: Files
    let objects: Objects
    let registers: Registers
    let fingerprints: [String]
}

/// Build the design for a controller from its backup, check folders and compare them. Everything stays on this Mac.
private struct PackagePanel: View {
    @ObservedObject var design: DesignSession
    @State private var backup: URL?
    @State private var before: URL?
    @State private var after: URL?
    @State private var language = Locale.current.language.languageCode?.identifier == "fi" ? "fi" : "en"
    @State private var unit = 1
    @State private var heading = ""
    @State private var report: CheckReport?
    @State private var comparison: FolderComparison?
    @State private var busy = false

    var body: some View {
        HStack(alignment: .top, spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: 9) {
                    Text("Build").font(.headline)
                    folder("Backup of the controller", $backup)
                    HStack {
                        Picker("Display", selection: $language) { Text("English").tag("en"); Text("Finnish").tag("fi") }.fixedSize()
                        TextField("Unit", value: $unit, format: .number).frame(width: 48)
                        Text("Modbus unit").foregroundStyle(.secondary)
                    }
                    Button("Build into a new folder") { build() }.disabled(backup == nil || design.state?.summary == nil)
                    Divider()
                    Text("Check").font(.headline)
                    Button("Check a backup or a build…") { choose { url in run("Check of \(url.lastPathComponent)") { report = try await design.check(url) } } }
                    Divider()
                    Text("Compare").font(.headline)
                    folder("Before", $before)
                    folder("After", $after)
                    Button("Compare the folders") { compare() }.disabled(before == nil || after == nil)
                    Text("All of this happens on this Mac. The page cannot send anything to a controller. Keep the folders private: they contain the settings of the controller.")
                        .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                }.controlSize(.small).padding(12).frame(maxWidth: .infinity, alignment: .leading)
            }.frame(width: 300).disabled(busy)
            Divider()
            results
        }
    }

    private func folder(_ label: String, _ url: Binding<URL?>) -> some View {
        HStack {
            Text(label).frame(width: 128, alignment: .leading)
            Button(url.wrappedValue.map { "\($0.deletingLastPathComponent().lastPathComponent)/\($0.lastPathComponent)" } ?? "Choose…") { choose { url.wrappedValue = $0 } }
                .lineLimit(1).truncationMode(.middle).help(url.wrappedValue?.path ?? "Choose a Device folder")
        }
    }

    private func choose(_ use: @escaping (URL) -> Void) {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.message = "Choose a Device folder. Its files are only read."
        if panel.runModal() == .OK, let url = panel.url { use(url) }
    }

    private func run(_ title: String, _ action: @escaping () async throws -> Void) {
        (heading, report, comparison, busy) = (title, nil, nil, true)
        design.perform {
            defer { busy = false }
            try await action()
        }
    }

    private func build() {
        guard let backup else { return }
        run("Build of \(design.state?.name ?? "")") {
            let result = try await design.build(backup: backup, language: language, unit: unit)
            report = result
            (before, after) = (backup, result.path.map { URL(fileURLWithPath: $0) })
        }
    }

    private func compare() {
        guard let before, let after else { return }
        run("\(before.deletingLastPathComponent().lastPathComponent) → \(after.deletingLastPathComponent().lastPathComponent)") {
            comparison = try await design.ask("compare", ["left": .text(before.path), "right": .text(after.path)])
        }
    }

    @ViewBuilder private var results: some View {
        if busy { ProgressView("Working…").frame(maxWidth: .infinity, maxHeight: .infinity) }
        else if let report { ReportList(title: heading, report: report) }
        else if let comparison { ComparisonList(title: heading, comparison: comparison) }
        else { PanelNote("Build the design on a backup of your own controller, check a folder, or compare two folders.") }
    }
}

struct ReportList: View {
    let title: String
    let report: CheckReport

    var body: some View {
        List {
            HStack {
                Text(title).font(.headline)
                Text(report.ok ? "Passed" : "Failed").bold().foregroundStyle(report.ok ? .green : .red)
                Spacer()
                if let path = report.path { Button("Show in Finder") { NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: path)]) }.controlSize(.small) }
            }
            ForEach(report.steps, id: \.self) { step in
                HStack(alignment: .firstTextBaseline, spacing: 9) {
                    let (icon, color) = look(step.state)
                    Image(systemName: icon).foregroundStyle(color).accessibilityLabel(step.state)
                    Text(step.title).frame(width: 150, alignment: .leading)
                    Text(step.detail).foregroundStyle(.secondary).textSelection(.enabled)
                }
            }
            Text("Fingerprint \(report.fingerprint)").font(.caption.monospaced()).foregroundStyle(.secondary).textSelection(.enabled)
        }
    }

    private func look(_ state: String) -> (String, Color) {
        switch state {
        case "ok": return ("checkmark.circle.fill", .green)
        case "warning": return ("exclamationmark.triangle.fill", .orange)
        case "error": return ("xmark.octagon.fill", .red)
        default: return ("info.circle", .secondary)
        }
    }
}

private struct ComparisonList: View {
    let title: String
    let comparison: FolderComparison

    var body: some View {
        let c = comparison
        List {
            Text(title).font(.headline)
            if c.fingerprints.first == c.fingerprints.last { Label("The folders are identical.", systemImage: "equal.circle.fill").foregroundStyle(.green) }
            Text("Modbus: \(c.registers.same) rows the same, \(c.registers.added) new, \(c.registers.removed) removed. Unit \(c.registers.unit.map(String.init).joined(separator: " → ")).")
            section("Objects", same: c.objects.same, added: c.objects.added.map(label), removed: c.objects.removed.map(label), changed: c.objects.changed.map(label))
            section("Blocks", same: c.blocks.same, added: c.blocks.added, removed: c.blocks.removed, changed: c.blocks.changed)
            section("Files", same: c.files.same, added: c.files.added, removed: c.files.removed, changed: c.files.changed)
        }
    }

    private func label(_ object: FolderComparison.Object) -> String {
        "\(object.id)  \(object.kind)  \(object.name)" + (object.fields.map { "  ·  " + $0.joined(separator: ", ") } ?? "")
    }

    private func section(_ title: String, same: Int, added: [String], removed: [String], changed: [String]) -> some View {
        DisclosureGroup("\(title): \(same) the same, \(changed.count) changed, \(added.count) new, \(removed.count) removed") {
            ForEach([("arrow.triangle.2.circlepath", "changed", changed), ("plus", "new", added), ("minus", "removed", removed)], id: \.1) { icon, word, items in
                ForEach(items, id: \.self) { item in Label(item, systemImage: icon).font(.callout.monospaced()).textSelection(.enabled).accessibilityLabel("\(word) \(item)") }
            }
        }
    }
}
