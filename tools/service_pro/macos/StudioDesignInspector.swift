import SwiftUI

/// A text field that gives its text only when the person has finished with it, and takes the old text back after a refusal.
struct CommitField: View {
    @ObservedObject var design: DesignSession
    let label, text: String
    let commit: (String) -> Void
    @State private var draft = ""
    @FocusState private var focused: Bool

    init(_ label: String, _ text: String, design: DesignSession, commit: @escaping (String) -> Void) {
        (self.label, self.text, self.design, self.commit) = (label, text, design, commit)
    }

    var body: some View {
        TextField(label, text: $draft).focused($focused)
            .onAppear { draft = text }
            .onChange(of: text) { _, new in draft = new }
            .onChange(of: design.refusals) { draft = text }
            .onSubmit(finish).onChange(of: focused) { _, now in if !now { finish() } }
    }

    private func finish() { if draft != text { commit(draft) } }
}

/// A field with its name above it, for texts that need the whole width.
struct CaptionField: View {
    let label: String
    let field: CommitField

    init(_ label: String, _ text: String, design: DesignSession, commit: @escaping (String) -> Void) {
        (self.label, field) = (label, CommitField("", text, design: design, commit: commit))
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label).font(.caption).foregroundStyle(.secondary)
            field.accessibilityLabel(label)
        }
    }
}

/// A short value with its name in a column of its own.
struct FieldRow<Content: View>: View {
    let label: String
    @ViewBuilder let content: Content

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(label).foregroundStyle(.secondary).frame(width: 124, alignment: .leading)
            content.labelsHidden()
            Spacer(minLength: 0)
        }.font(.callout)
    }
}

/// The properties of what is selected on the canvas or in the list of points.
struct DesignInspector: View {
    @ObservedObject var design: DesignSession

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 11) {
                if let state = design.state {
                    if let name = design.selected, let block = state.block(name) {
                        BlockInspector(design: design, block: block).id(name)
                    } else if let name = design.selected, let point = state.point(name) {
                        PointInspector(design: design, point: point).id(name)
                    } else if design.selection.count > 1 { several } else { overview(state) }
                }
            }.textFieldStyle(.roundedBorder).controlSize(.small).padding(13).frame(maxWidth: .infinity, alignment: .leading)
        }.frame(width: 292).background(Color(nsColor: .controlBackgroundColor))
    }

    private var several: some View {
        let names = JSON.list(design.selection.sorted().map { .text($0) })
        return VStack(alignment: .leading, spacing: 9) {
            Text("\(design.selection.count) selected").font(.headline)
            Button { design.change("duplicate", ["names": names]) } label: { Label("Duplicate with their wires", systemImage: "plus.square.on.square") }
            Button(role: .destructive) { design.change("remove", ["names": names]) } label: { Label("Delete", systemImage: "trash") }
        }.disabled(design.simulating)
    }

    @ViewBuilder private func overview(_ state: DesignState) -> some View {
        Text("Application").font(.headline)
        Group {
            CaptionField("Name", state.name, design: design) { design.change("set_design", ["key": "name", "value": .text($0)]) }
            CaptionField("Title, English|Finnish", state.title, design: design) { design.change("set_design", ["key": "title", "value": .text($0)]) }
            CaptionField("Note", state.note, design: design) { design.change("set_design", ["key": "note", "value": .text($0)]) }
        }.disabled(design.simulating)
        if let group = design.current {
            Divider()
            Text("Program group").font(.headline)
            CaptionField("Name", group.name, design: design) { new in
                design.perform {
                    try await design.edit("rename_group", ["name": .text(group.name), "new": .text(new)])
                    design.group = new
                }
            }.id(group.name).disabled(design.simulating)
            FieldRow(label: "Runs every") {
                Picker("Runs every", selection: Binding(get: { group.interval }, set: { design.change("set_group", ["name": .text(group.name), "key": "interval", "value": .number(Double($0))]) })) {
                    ForEach(design.catalog?.intervals ?? [group.interval], id: \.self) { Text("\(String($0)) ms").tag($0) }
                }.fixedSize()
            }.disabled(design.simulating)
        }
        Divider()
        if let s = state.summary {
            Text("Compiled in memory").font(.headline)
            facts([("Blocks", "\(s.blocks)"), ("Objects", "\(s.objects)"), ("Menu pages", "\(s.pages)"), ("Modbus rows", "\(s.registers)"),
                   ("Wires", "\(s.links.values.reduce(0, +))"), ("From the previous round", "\(s.links["previous round"] ?? 0)"),
                   ("Inputs at their default", "\(s.defaults)"), ("Preliminary settings", "\(s.preliminary)"), ("Physical channels", "\(s.physical)")])
            if !s.unused.isEmpty { warning("Nothing uses: " + s.unused.joined(separator: ", ")) }
            if !s.approximate.isEmpty { warning("Approximate simulation: " + s.approximate.joined(separator: ", ")) }
            ForEach(s.warnings, id: \.self) { warning($0) }
        } else { warning("The design has problems. It cannot be compiled or simulated before they are corrected.") }
    }

    private func facts(_ rows: [(String, String)]) -> some View {
        Grid(alignment: .leading, verticalSpacing: 4) {
            ForEach(rows, id: \.0) { title, value in
                GridRow { Text(title).foregroundStyle(.secondary); Text(value).monospacedDigit() }
            }
        }.font(.callout)
    }

    private func warning(_ text: String) -> some View {
        Label(text, systemImage: "exclamationmark.triangle").font(.caption).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
    }
}

/// Everything that can be the source of an input, or of a point, with the right type.
private struct SourceMenu: View {
    @ObservedObject var design: DesignSession
    let type, text: String
    let pick: (JSON) -> Void

    var body: some View {
        Menu {
            if !text.isEmpty { Button("Disconnect") { pick(.null) } }
            if text.hasPrefix("~") { Button("Use the value of this round") { pick(.text(String(text.dropFirst()))) } }
            else if text.contains("."), Double(text) == nil { Button("Use the value of the previous round") { pick(.text("~" + text)) } }
            Divider()
            ForEach(DesignLibrary.sections.filter { $0.0 != "alarms" }, id: \.0) { section, title in
                let points = (design.state?.points ?? []).filter { $0.section == section && $0.real == (type == "real") }
                if !points.isEmpty { Menu(title) { ForEach(points) { point in Button("\(point.name)  ·  \(point.title)") { pick(.text(point.name)) } } } }
            }
            ForEach(design.state?.groups ?? []) { group in
                Menu("Blocks of \(group.name)") {
                    ForEach(group.blocks) { block in
                        ForEach(block.outputs.filter { ($0.type == "real") == (type == "real") }) { output in
                            Button("\(block.name).\(output.pin)") { pick(.text("\(block.name).\(output.pin)")) }
                        }
                    }
                }
            }
        } label: { Image(systemName: "link") }.menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize().help("Choose the source")
    }
}

private struct BlockInspector: View {
    @ObservedObject var design: DesignSession
    let block: DesignState.Block

    private var kind: BlockCatalog.Kind? { design.catalog?.blocks.first { $0.name == block.type } }

    var body: some View {
        HStack {
            Text(block.type).font(.headline)
            if kind?.exact == false { Text("≈ approximate model").font(.caption).foregroundStyle(.orange) }
            Spacer()
            Text("no. \(block.order)").font(.caption).foregroundStyle(.secondary)
        }
        Text(kind?.text ?? "This block type is not in the library.").font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        CaptionField("Name", block.name, design: design) { design.rename(block.name, to: $0) }.disabled(design.simulating)
        Divider()
        Text("Inputs").font(.headline)
        ForEach(block.inputs) { wire in row(wire.pin, type: wire.type, text: wire.kind == "default" ? "" : wire.text, prompt: wire.kind == "default" ? wire.text : "–", wire: wire) }
        if !block.extra.isEmpty {
            DisclosureGroup("More inputs") {
                ForEach(block.extra, id: \.self) { pin in row(pin, type: kind?.inputs.first { $0.name == pin }?.type ?? "real", text: "", prompt: "not connected", wire: nil) }
            }.font(.caption)
        }
        Divider()
        Text("Outputs").font(.headline)
        ForEach(block.outputs) { output in results(output) }
        if let alarm = block.alarm {
            Divider()
            Text("Alarm").font(.headline)
            CaptionField("Text, English|Finnish", alarm["text"]?.string ?? "", design: design) { set("alarm.text", .text($0)) }.disabled(design.simulating)
            ShownPoint(design: design, name: alarm["shows"]?.string) { set("alarm.shows", $0) }
        }
        Divider()
        CaptionField("Note", block.note, design: design) { set("note", $0.isEmpty ? .null : .text($0)) }.disabled(design.simulating)
        ForEach((kind?.notes ?? [:]).sorted { $0.key < $1.key }, id: \.key) { name, note in
            Text("**\(name)**  \(note)").font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }
        HStack {
            Button("Duplicate") { design.change("duplicate", ["names": .list([.text(block.name)])]) }
            Menu("Move to") {
                ForEach((design.state?.groups ?? []).filter { $0.name != design.group }) { group in
                    Button(group.name) {
                        design.perform {
                            try await design.edit("regroup", ["names": .list([.text(block.name)]), "group": .text(group.name)])
                            design.reveal(block.name)
                        }
                    }
                }
            }.fixedSize()
            Spacer()
            Button("Delete", role: .destructive) { design.change("remove", ["names": .list([.text(block.name)])]) }
        }.disabled(design.simulating)
    }

    private func set(_ key: String, _ value: JSON) { design.change("set", ["name": .text(block.name), "key": .text(key), "value": value]) }

    private func row(_ pin: String, type: String, text: String, prompt: String, wire: DesignState.Wire?) -> some View {
        HStack(spacing: 5) {
            Circle().fill(Color.signal(type)).frame(width: 6, height: 6)
            Text(pin).font(.caption).frame(width: 88, alignment: .leading).lineLimit(1).truncationMode(.middle)
            if design.simulating {
                Text(wire.flatMap { design.reading($0) } ?? "–").font(.caption.monospacedDigit()).foregroundStyle(Color.reading)
                Text(wire?.source == nil ? "" : text).font(.caption).foregroundStyle(.secondary).lineLimit(1).truncationMode(.middle)
                Spacer(minLength: 0)
            } else {
                CommitField(prompt, text, design: design) { connect(pin, JSON(typed: $0)) }.font(.caption)
                SourceMenu(design: design, type: type, text: text) { connect(pin, $0) }
            }
        }.help(wire?.kind ?? "")
    }

    private func connect(_ pin: String, _ source: JSON) { design.change("connect", ["target": .text("\(block.name).\(pin)"), "source": source]) }

    private func results(_ output: DesignState.Output) -> some View {
        let name = "\(block.name).\(output.pin)", watched = design.tracks.contains { $0.id == name }
        return HStack(spacing: 5) {
            Circle().fill(Color.signal(output.type)).frame(width: 6, height: 6)
            Text(output.pin).font(.caption)
            if let value = design.reading(name, type: output.type) { Text(value).font(.caption.monospacedDigit()).foregroundStyle(Color.reading) }
            Spacer(minLength: 0)
            if let point = output.point {
                Button(point) { design.selection = [point] }.buttonStyle(.link).font(.caption)
            } else {
                Menu("Show as") {
                    Button("Result on the display and Modbus") { add("values", name) }
                    Button("Output, not connected") { add("outputs", name) }
                    if output.type != "real" { Button("Alarm") { add("alarms", name) } }
                }.menuStyle(.borderlessButton).fixedSize().font(.caption).disabled(design.simulating)
            }
            Button { design.watch(name) } label: { Image(systemName: watched ? "chart.xyaxis.line" : "chart.line.uptrend.xyaxis").foregroundStyle(watched ? Color.accentColor : .secondary) }
                .buttonStyle(.borderless).help(watched ? "Remove from the trend" : "Show in the trend")
        }
    }

    private func add(_ section: String, _ source: String) { design.change("add_point", ["section": .text(section), "source": .text(source)]) }
}

private struct ShownPoint: View {
    @ObservedObject var design: DesignSession
    let name: String?
    let pick: (JSON) -> Void

    var body: some View {
        FieldRow(label: "Message shows") {
            Picker("Message shows", selection: Binding(get: { name ?? "" }, set: { pick($0.isEmpty ? .null : .text($0)) })) {
                Text("no value").tag("")
                ForEach((design.state?.points ?? []).filter { !["alarms", "schedules"].contains($0.section) }) { Text($0.name).tag($0.name) }
            }
        }.disabled(design.simulating)
    }
}

private struct PointInspector: View {
    @ObservedObject var design: DesignSession
    let point: DesignState.Point

    private var title: String {
        ["sensors": "Sensor, simulated", "settings": "Setting", "schedules": "Schedule", "values": "Result", "outputs": "Output, not connected", "alarms": "Alarm"][point.section] ?? point.section
    }

    var body: some View {
        HStack {
            Text(title).font(.headline)
            Spacer()
            Button { design.watch(point.name) } label: { Image(systemName: "chart.line.uptrend.xyaxis") }.buttonStyle(.borderless).help("Show in the trend")
        }
        if design.simulating && ["sensors", "settings", "schedules"].contains(point.section) { HoldPanel(design: design, point: point) }
        Group {
            CaptionField("Name", point.name, design: design) { design.rename(point.name, to: $0) }
            CaptionField("Text, English|Finnish", point.data["text"]?.string ?? "", design: design) { set("text", .text($0)) }
            switch point.section {
            case "schedules": week
            case "alarms": alarm
            default: value
            }
            if point.section != "alarms" { CaptionField("Note", point.data["note"]?.string ?? "", design: design) { set("note", $0.isEmpty ? .null : .text($0)) } }
            if ["settings", "schedules"].contains(point.section) {
                Toggle("Preliminary value", isOn: Binding(get: { point.data["preliminary"]?.flag ?? true }, set: { set("preliminary", .bool($0)) }))
            }
            number("Modbus register", "register", prompt: "automatic")
            Button("Delete", role: .destructive) { design.change("remove", ["names": .list([.text(point.name)])]) }
        }.disabled(design.simulating)
    }

    private func set(_ key: String, _ value: JSON) { design.change("set", ["name": .text(point.name), "key": .text(key), "value": value]) }

    private func number(_ label: String, _ key: String, prompt: String = "") -> some View {
        FieldRow(label: label) {
            CommitField(prompt, point.data[key]?.label ?? "", design: design) { set(key, JSON(typed: $0)) }.frame(width: 96)
        }
    }

    private func choice(_ label: String, _ key: String, _ items: [String], empty: String) -> some View {
        FieldRow(label: label) {
            Picker(label, selection: Binding(get: { point.data[key]?.string ?? "" }, set: { set(key, $0.isEmpty ? .null : .text($0)) })) {
                Text(empty).tag("")
                ForEach(items, id: \.self) { Text($0).tag($0) }
            }.fixedSize()
        }
    }

    @ViewBuilder private var value: some View {
        if let source = point.data["from"]?.string {
            FieldRow(label: "From") { Button(source) { design.reveal(source) }.buttonStyle(.link) }
        } else if let flag = point.data["value"]?.flag {
            Toggle("Value at the start", isOn: Binding(get: { flag }, set: { set("value", .bool($0)) }))
        } else { number("Value at the start", "value") }
        if point.real == true {
            choice("Unit", "unit", design.catalog?.units ?? [], empty: "none")
            number("Step", "step", prompt: "0.5")
            if ["sensors", "settings"].contains(point.section) {
                FieldRow(label: "Limits") {
                    CommitField("lowest highest", point.data["limits"]?.label ?? "", design: design) { typed in
                        let ends = typed.split(whereSeparator: { " …;".contains($0) }).map { JSON(typed: String($0)) }
                        set("limits", ends.isEmpty ? .null : .list(ends))
                    }.frame(width: 96)
                }
            }
        }
        if ["sensors", "outputs"].contains(point.section) {
            let names = point.section == "sensors" ? design.catalog?.inputs : design.catalog?.outputs
            choice("Planned channel", "channel", (names ?? []).filter { point.real != true || $0.hasPrefix(point.section == "sensors" ? "UI" : "AO") }, empty: "none")
            CaptionField("Planned signal", point.data["signal"]?.string ?? "", design: design) { set("signal", $0.isEmpty ? .null : .text($0)) }
            Label("A plan only. Physical channels are not in use.", systemImage: "powerplug").font(.caption).foregroundStyle(.secondary)
        }
    }

    @ViewBuilder private var alarm: some View {
        FieldRow(label: "From") { Button(point.data["from"]?.string ?? "–") { design.reveal(point.data["from"]?.string ?? "") }.buttonStyle(.link) }
        number("Delay before alarm, s", "entry", prompt: "5")
        number("Delay before return, s", "exit", prompt: "5")
        number("Priority 1–5", "priority", prompt: "1")
        number("Routing group 1–10", "group", prompt: "1")
        ShownPoint(design: design, name: point.data["shows"]?.string) { set("shows", $0) }
    }

    /// One change on each line, such as "mon-fri 22:00 on".
    @ViewBuilder private var week: some View {
        let lines = (point.data["week"]?.items ?? []).map { row in
            row.items.enumerated().map { $0.offset == 2 ? ($0.element.flag == true || $0.element.number == 1 ? "on" : "off") : $0.element.label }.joined(separator: " ")
        }
        Text("Changes in the week").font(.caption).foregroundStyle(.secondary)
        ForEach(Array(lines.enumerated()), id: \.offset) { index, line in
            CommitField("mon-fri 22:00 on", line, design: design) { typed in
                var rows = lines
                if typed.trimmingCharacters(in: .whitespaces).isEmpty { rows.remove(at: index) } else { rows[index] = typed }
                store(rows)
            }.font(.body.monospaced())
        }
        Button("Add a change") { store(lines + ["daily 12:00 off"]) }
    }

    private func store(_ lines: [String]) {
        set("week", .list(lines.map { line in .list(line.split(separator: " ").enumerated().map { $0.offset == 2 ? JSON(typed: String($0.element)) : .text(String($0.element)) }) }))
    }
}

/// Give a point another value during the trial, or make a sensor fail.
private struct HoldPanel: View {
    @ObservedObject var design: DesignSession
    let point: DesignState.Point

    var body: some View {
        let held = design.snapshot?.held[point.name], value = design.value(point.name) ?? 0
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(design.reading(point.name, type: point.real == true ? "real" : "binary", unit: point.unit) ?? "–").font(.title3.monospacedDigit().bold())
                Spacer()
                if held != nil { Label(held == .null ? "Sensor fault" : "Held", systemImage: "hand.raised.fill").font(.caption).foregroundStyle(.orange) }
            }
            if point.real == true {
                CommitField("Hold at", held?.label ?? "", design: design) { typed in
                    if let number = JSON(typed: typed).number { design.hold(point.name, .number(number)) }
                }
            } else {
                Toggle("On", isOn: Binding(get: { value != 0 }, set: { design.hold(point.name, .bool($0)) }))
            }
            HStack {
                if point.section == "sensors" { Button("Sensor fault") { design.fail(point.name) } }
                if held != nil { Button("Release") { design.release(point.name) } }
            }
        }.padding(9).background(Color.accentColor.opacity(0.08), in: RoundedRectangle(cornerRadius: 8))
    }
}
