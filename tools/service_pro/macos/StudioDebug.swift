import SwiftUI

struct StudioDiagnostics: View {
    @ObservedObject var studio: StudioSession
    var body: some View {
        let items = studio.diagram.diagnostics
        let errors = items.filter { !$0.warning }.count
        VStack(alignment: .leading, spacing: 15) {
            HStack {
                Label("Tarkistus", systemImage: "checklist").font(.title2.bold())
                Spacer()
                Text("Virheet \(errors)   ·   Huomiot \(items.count - errors)").monospacedDigit()
            }
            Text(studio.diagram.name).foregroundStyle(.secondary)
            if items.isEmpty {
                ContentUnavailableView("Kaavio on valmis simuloitavaksi", systemImage: "checkmark.circle",
                    description: Text("Tulot ja lohkojen parametrit ovat kunnossa. Tarkista toiminta simulaatiossa."))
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
                Text("I/O-osoitteiden oikeellisuus tarkistetaan laitekohtaisesti.").font(.caption).foregroundStyle(.secondary)
                Spacer()
                Button("Sulje") { studio.checking = false }.keyboardShortcut(.defaultAction)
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
                Label("Testaus", systemImage: "play.square.stack").font(.title2.bold())
                Text("Askel \(studio.tick)").monospacedDigit().foregroundStyle(.secondary)
                Spacer()
                Button("Tarkista") { studio.checking = true }
                Button { studio.step() } label: { Label("Askel", systemImage: "forward.frame") }
                    .disabled(studio.mode != .idle && studio.mode != .paused)
                Button("Nollaa") { studio.stop(clear: true) }.disabled(!testing)
            }
            Text(testing ? "Yksi askel vastaa yhtä sekuntia. Valitse testiarvot ennen ajoa tai sen aikana. Ne tulevat voimaan seuraavalla askeleella ja poistuvat pysäytyksessä." : "Modbus-luku on käynnissä. Pysäytä seuranta ennen paikallista testausta.")
                .foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            HStack {
                TextField("Hae lohkoa tai tunnusta", text: $filter).textFieldStyle(.roundedBorder).frame(maxWidth: 260)
                Spacer()
                Text("Testiarvoja \(studio.overrides.count)").foregroundStyle(.secondary)
                Button("Vapauta kaikki") { studio.overrides = [:] }.disabled(studio.overrides.isEmpty)
            }
            Table(rows, selection: $studio.selected) {
                TableColumn("Suoritusjärjestys") { b in
                    HStack {
                        Image(systemName: b.kind.symbol).foregroundStyle(b.kind.tint).frame(width: 17)
                        Text(b.name)
                    }
                }
                TableColumn("Tunnus") { b in Text(tags[b.id] ?? "").font(.body.monospaced()) }
                TableColumn("Toiminto") { b in Text(b.kind.code).font(.body.monospaced()) }.width(80)
                TableColumn("Arvo") { b in Text(studio.number(b)).monospacedDigit().bold() }
                TableColumn("Testiarvo") { b in
                    if [.sensor, .target].contains(b.kind) {
                        HStack {
                            Toggle("", isOn: Binding(get: { studio.overrides[b.id] != nil }, set: {
                                studio.overrides[b.id] = $0 ? b.parameter : nil
                            })).labelsHidden().help("Käytä testiarvoa simulaatiossa")
                            if studio.overrides[b.id] != nil {
                                TextField("Arvo", value: Binding(get: { studio.overrides[b.id] ?? b.parameter }, set: {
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
                    Button("Kaavioon") { studio.page = .graph }
                    Button("Trendi") { studio.page = .monitor }
                } else { Text("Valitse lohko tarkastellaksesi sen tuloja.").foregroundStyle(.secondary) }
            }.frame(minHeight: 54)
        }.padding(22)
    }
}
