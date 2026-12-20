import SwiftUI

struct StudioDiagnostics: View {
    @ObservedObject var studio: StudioSession
    var body: some View {
        let items = studio.diagram.diagnostics
        let errors = items.filter { !$0.warning }.count
        VStack(alignment: .leading, spacing: 15) {
            HStack {
                Label("Check", systemImage: "checklist").font(.title2.bold())
                Spacer()
                Text("Errors \(errors)   ·   Notes \(items.count - errors)").monospacedDigit()
            }
            Text(studio.diagram.name).foregroundStyle(.secondary)
            if items.isEmpty {
                ContentUnavailableView("The diagram is ready to simulate", systemImage: "checkmark.circle",
                    description: Text("Inputs and block parameters are in order. Check the behavior in the simulation."))
            } else {
                List(items) { item in
                    Button {
                        studio.selected = item.block
                        studio.page = .graph
                        studio.checking = false
                    } label: {
                        HStack {
                            Image(systemName: item.warning ? "exclamationmark.triangle.fill" : "xmark.circle.fill")
                                .foregroundStyle(item.warning ? .orange : .red)
                            Text(item.message)
                            Spacer()
                            if item.block != nil { Image(systemName: "arrow.up.right") }
                        }.contentShape(Rectangle()).padding(.vertical, 5)
                    }.buttonStyle(.plain)
                }
            }
            HStack {
                Text("I/O addresses are checked per device.").font(.caption).foregroundStyle(.secondary)
                Spacer()
                Button("Close") { studio.checking = false }.keyboardShortcut(.defaultAction)
            }
        }.padding(20).frame(width: 615, height: 390)
    }
}

struct StudioDebug: View {
    @ObservedObject var studio: StudioSession
    @State private var filter = ""
    var body: some View {
        let order = (try? studio.diagram.ordered()) ?? []
        let tags = Logic.tags(studio.diagram)
        let rows = order.filter { b in
            filter.isEmpty || (b.name + " " + b.kind.code + " " + (tags[b.id] ?? "")).localizedCaseInsensitiveContains(filter)
        }
        let testing = studio.mode != .live
        return VStack(alignment: .leading, spacing: 14) {
            HStack {
                Label("Testing", systemImage: "play.square.stack").font(.title2.bold())
                Text("Step \(studio.tick)").monospacedDigit().foregroundStyle(.secondary)
                Spacer()
                Button("Check") { studio.checking = true }
                Button { studio.step() } label: { Label("Step", systemImage: "forward.frame") }
                    .disabled(studio.mode != .idle && studio.mode != .paused)
                Button("Reset") { studio.stop(clear: true) }.disabled(!testing)
            }
            Text(testing ? "One step is one second. Set test values before or during a run. They take effect at the next step and are cleared when the run stops." : "Modbus reading is running. Stop monitoring before local testing.")
                .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            HStack {
                TextField("Search for a block or tag", text: $filter).textFieldStyle(.roundedBorder).frame(maxWidth: 260)
                Spacer()
                Text("Test values \(studio.overrides.count)").foregroundStyle(.secondary)
                Button("Release all") { studio.overrides = [:] }.disabled(studio.overrides.isEmpty)
            }
            Table(rows, selection: $studio.selected) {
                TableColumn("Execution order") { b in
                    HStack {
                        Image(systemName: b.kind.symbol).foregroundStyle(b.kind.tint).frame(width: 17)
                        Text(b.name)
                    }
                }
                TableColumn("Tag") { b in Text(tags[b.id] ?? "").font(.body.monospaced()) }
                TableColumn("Function") { b in Text(b.kind.code).font(.body.monospaced()) }.width(80)
                TableColumn("Value") { b in Text(studio.number(b)).monospacedDigit().bold() }
                TableColumn("Test value") { b in
                    if [.sensor, .target].contains(b.kind) {
                        HStack {
                            Toggle("", isOn: Binding(get: { studio.overrides[b.id] != nil }, set: {
                                studio.overrides[b.id] = $0 ? b.parameter : nil
                            })).labelsHidden().help("Use a test value in the simulation")
                            if studio.overrides[b.id] != nil {
                                TextField("Value", value: Binding(get: { studio.overrides[b.id] ?? b.parameter }, set: {
                                    if $0.isFinite { studio.overrides[b.id] = $0 }
                                }), format: .number).textFieldStyle(.roundedBorder)
                            }
                        }.disabled(!testing)
                    }
                }.width(135)
            }
            HStack {
                if let b = studio.block {
                    VStack(alignment: .leading, spacing: 4) {
                        Text(b.name).bold()
                        Text(b.kind.hint).foregroundStyle(.secondary)
                    }
                    ForEach(b.kind.inputs, id: \.self) { key in
                        if let source = order.first(where: { $0.id == b.inputs[key] }) {
                            Divider().frame(height: 32)
                            VStack(alignment: .leading) {
                                Text(key).font(.caption).foregroundStyle(.secondary)
                                Button(studio.number(source)) { studio.selected = source.id }.buttonStyle(.link).help(source.name)
                            }
                        }
                    }
                    Spacer()
                    Button("Show in diagram") { studio.page = .graph }
                    Button("Trend") { studio.page = .monitor }
                } else { Text("Choose a block to see its inputs.").foregroundStyle(.secondary) }
            }.frame(minHeight: 54)
        }.padding(22)
    }
}
