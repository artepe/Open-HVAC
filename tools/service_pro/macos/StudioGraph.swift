import SwiftUI

extension BlockType {
    var tint: Color {
        switch self {
        case .sensor: return .teal
        case .target: return .blue
        case .alarm: return .orange
        case .output: return .green
        case .imported: return .indigo
        case .hysteresis, .delay, .pi, .clamp: return .cyan
        case .and, .or, .not, .greater, .select: return .pink
        default: return .purple
        }
    }
}

struct StudioGraph: View {
    @ObservedObject var studio: StudioSession
    @State private var scale = 0.9
    @State private var dragKey = UUID()
    @State private var drag: (UUID, CGFloat, CGFloat)?
    @State private var search = ""
    private let width = 186.0, height = 100.0

    var body: some View {
        HStack(spacing: 0) {
            VStack(spacing: 0) {
                HStack {
                    Menu {
                        ForEach(BlockType.groups, id: \.0) { group, kinds in
                            Section(group) {
                                ForEach(kinds, id: \.self) { kind in
                                    Button { studio.addBlock(kind) } label: { Label(kind.rawValue, systemImage: kind.symbol) }
                                }
                            }
                        }
                    } label: { Label("Add block", systemImage: "plus") }
                    .fixedSize().disabled(studio.mode != .idle)
                    Button { studio.undo() } label: { Image(systemName: "arrow.uturn.backward") }
                        .disabled(!studio.canUndo).help("Undo diagram change")
                        .keyboardShortcut("z", modifiers: [.command, .option])
                    Button { studio.undo(redo: true) } label: { Image(systemName: "arrow.uturn.forward") }
                        .disabled(!studio.canRedo).help("Redo")
                        .keyboardShortcut("z", modifiers: [.command, .option, .shift])
                    Divider().frame(height: 17)
                    Button {
                        studio.attempt {
                            var copy = studio.diagram
                            try copy.arrange()
                            studio.project.diagrams[studio.diagramIndex] = copy
                        }
                    } label: { Label("Arrange", systemImage: "rectangle.3.group") }
                        .disabled(studio.mode != .idle).help("Arrange by connections")
                    Spacer()
                    Button { scale = max(0.25, scale - 0.1) } label: { Image(systemName: "minus.magnifyingglass") }
                    Button("\(Int((scale * 100).rounded())) %") { scale = 1 }.monospacedDigit().frame(minWidth: 50)
                    Button { scale = min(1.6, scale + 0.1) } label: { Image(systemName: "plus.magnifyingglass") }
                }.padding(12)
                Divider()
                GeometryReader { proxy in
                    canvas(viewport: proxy.size)
                }
                Divider()
                HStack {
                    Label("\(studio.diagram.blocks.count) blocks", systemImage: "square.on.square")
                    Text("·  \(studio.diagram.blocks.reduce(0) { $0 + $1.inputs.count }) connections")
                    Spacer()
                    if let id = studio.wire, let from = studio.diagram.blocks.first(where: { $0.id == id }) {
                        Text(from.name + " → choose an input").foregroundStyle(Color.accentColor)
                        Button("Cancel") { studio.wire = nil }.keyboardShortcut(.cancelAction)
                    } else if studio.diagram.blocks.contains(where: { !$0.pins.isEmpty }) {
                        Label("Dashed line · same reference, direction unknown", systemImage: "line.diagonal")
                    } else {
                        Text("Connect by clicking an output and then an input")
                    }
                }.font(.caption).foregroundStyle(.secondary).padding(12)
            }
            Divider()
            inspector.frame(width: 258).background(Color(nsColor: .controlBackgroundColor))
        }
    }

    private func canvas(viewport: CGSize) -> some View {
        let blocks = studio.diagram.blocks
        let layout = Dictionary(uniqueKeysWithValues: blocks.map { ($0.id, $0) })
        let shared = studio.diagram.sharedReferences
        let size = CGSize(width: max(viewport.width / scale, (blocks.map(\.x).max() ?? 0) + width + 60),
                          height: max(viewport.height / scale, (blocks.map(\.y).max() ?? 0) + height + 80))
        return ScrollViewReader { reader in
            ScrollView([.horizontal, .vertical]) {
                ZStack(alignment: .topLeading) {
                    Canvas { context, size in
                        var grid = Path()
                        for x in stride(from: 0.0, to: size.width, by: 24) {
                            grid.move(to: CGPoint(x: x, y: 0)); grid.addLine(to: CGPoint(x: x, y: size.height))
                        }
                        for y in stride(from: 0.0, to: size.height, by: 24) {
                            grid.move(to: CGPoint(x: 0, y: y)); grid.addLine(to: CGPoint(x: size.width, y: y))
                        }
                        context.stroke(grid, with: .color(.secondary.opacity(0.13)), lineWidth: 0.65)
                        for ids in shared.values {
                            guard let first = ids.first, let a = layout[first] else { continue }
                            for id in ids.dropFirst() {
                                guard let b = layout[id] else { continue }
                                var line = Path()
                                line.move(to: CGPoint(x: a.x + width/2, y: a.y + height/2))
                                line.addLine(to: CGPoint(x: b.x + width/2, y: b.y + height/2))
                                let focus = ids.contains(where: { $0 == studio.selected })
                                context.stroke(line, with: .color(.indigo.opacity(focus ? 0.95 : 0.25)),
                                               style: StrokeStyle(lineWidth: focus ? 2 : 1, dash: [6, 4]))
                            }
                        }
                        for b in blocks {
                            for (i, key) in b.kind.inputs.enumerated() {
                                guard let id = b.inputs[key], let a = layout[id] else { continue }
                                let start = CGPoint(x: a.x + width, y: a.y + 50)
                                let end = CGPoint(x: b.x, y: b.y + portY(i, count: b.kind.inputs.count))
                                var path = Path()
                                path.move(to: start)
                                let gap = end.x - start.x
                                if gap > 32 {
                                    path.addCurve(to: end, control1: CGPoint(x: start.x + gap/2, y: start.y),
                                                  control2: CGPoint(x: end.x - gap/2, y: end.y))
                                } else {
                                    let middle = abs(end.y - start.y) > 125 ? (start.y + end.y)/2 : min(a.y, b.y) - 18
                                    for p in [CGPoint(x: start.x + 22, y: start.y), CGPoint(x: start.x + 22, y: middle),
                                              CGPoint(x: end.x - 22, y: middle), CGPoint(x: end.x - 22, y: end.y), end] {
                                        path.addLine(to: p)
                                    }
                                }
                                path.move(to: CGPoint(x: end.x - 10, y: end.y - 5))
                                path.addLine(to: end)
                                path.addLine(to: CGPoint(x: end.x - 10, y: end.y + 5))
                                let active = a.id == studio.selected || b.id == studio.selected
                                context.stroke(path, with: .color(active ? .accentColor : .secondary.opacity(0.75)),
                                               style: StrokeStyle(lineWidth: active ? 2.5 : 1.6, lineCap: .round, lineJoin: .round))
                            }
                        }
                    }
                    ForEach(blocks) { b in
                        card(b).id(b.id).offset(x: b.x, y: b.y)
                    }
                    if blocks.isEmpty {
                        Text("Start by adding a sensor or a setpoint.").foregroundStyle(.secondary).padding(36)
                    }
                }.frame(width: size.width, height: size.height, alignment: .topLeading)
                    .scaleEffect(scale, anchor: .topLeading)
                    .frame(width: size.width * scale, height: size.height * scale, alignment: .topLeading)
            }
            .background(Color(nsColor: .windowBackgroundColor))
            .onAppear { if let id = studio.selected { reader.scrollTo(id, anchor: .center) } }
            .onChange(of: studio.selected) { _, id in
                if drag == nil, let id { reader.scrollTo(id, anchor: .center) }
            }
        }
    }

    private func portY(_ index: Int, count: Int) -> Double { count == 3 ? 23 + Double(index) * 27 : count == 2 ? (index == 0 ? 34 : 69) : 50 }

    private func card(_ b: Block) -> some View {
        let selected = b.id == studio.selected
        let tint = b.kind.tint
        let measured = studio.samples[b.id] != nil || studio.failures[b.id.uuidString] != nil
        let parameter = b.parameter.formatted(.number.precision(.fractionLength(0...2)))
        return VStack(alignment: .leading, spacing: 7) {
            HStack {
                Label(b.kind.rawValue, systemImage: b.kind.symbol).foregroundStyle(tint).font(.caption.bold())
                Spacer()
                if b.mapping != nil { Image(systemName: "cable.connector").foregroundStyle(.secondary) }
            }
            Text(b.name).lineLimit(1).font(.headline)
            Group {
                if measured { Text(studio.number(b)).bold().foregroundStyle(selected ? Color.accentColor : Color.primary) }
                else if b.kind == .imported { Text("\(b.pins.count) ports") }
                else if b.kind == .difference { Text("A − B") }
                else if b.kind == .select { Text("SEL · 1 / 0") }
                else if b.kind.parameters.isEmpty && b.kind != .output { Text(b.kind.code + "  ·  " + b.kind.inputs.joined(separator: ", ")) }
                else if b.kind.parameters.count == 2 { Text(parameter + "  /  " + b.upper.formatted()) }
                else if b.kind == .output { Text("0 … 100 %") }
                else { Text((b.kind == .alarm ? "> " : b.kind == .gain ? "× " : "") + parameter + " " + b.unit) }
            }.font(.system(.body, design: .monospaced)).foregroundStyle(.secondary).lineLimit(1)
        }
        .padding(.horizontal, 15).frame(width: width, height: height, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 12).fill(Color(nsColor: .controlBackgroundColor)))
        .overlay(RoundedRectangle(cornerRadius: 12).stroke(selected ? Color.accentColor : tint.opacity(0.45),
                                                           lineWidth: selected ? 2.2 : 1))
        .shadow(color: .black.opacity(0.07), radius: 4, y: 2)
        .contentShape(Rectangle()).onTapGesture { studio.selected = b.id }
        .gesture(DragGesture(minimumDistance: 3, coordinateSpace: .global).onChanged { gesture in
            guard studio.mode == .idle, let i = studio.diagram.blocks.firstIndex(where: { $0.id == b.id }) else { return }
            if drag == nil { dragKey = UUID(); drag = (b.id, CGFloat(b.x), CGFloat(b.y)); studio.selected = b.id }
            guard let start = drag, start.0 == b.id else { return }
            var moved = studio.diagram.blocks[i]
            moved.x = min(100000, max(24, start.1 + gesture.translation.width/scale))
            moved.y = min(100000, max(24, start.2 + gesture.translation.height/scale))
            studio.groupedEdit(dragKey.uuidString) { studio.project.diagrams[studio.diagramIndex].blocks[i] = moved }
        }.onEnded { _ in drag = nil })
        .overlay(alignment: .topLeading) {
            ForEach(b.kind.inputs.indices, id: \.self) { i in
                let key = b.kind.inputs[i]
                Button {
                    if let source = studio.wire {
                        studio.connect(b.id, port: key, source: source)
                        studio.wire = nil
                    }
                    studio.selected = b.id
                } label: {
                    Circle().fill(b.inputs[key] == nil ? Color(nsColor: .controlBackgroundColor) : tint)
                        .overlay(Circle().stroke(studio.wire == nil ? tint : Color.accentColor, lineWidth: 2))
                        .frame(width: 10, height: 10).frame(width: 21, height: 21).contentShape(Rectangle())
                }.help(key).buttonStyle(.plain).disabled(studio.mode != .idle)
                    .offset(x: -10.5, y: portY(i, count: b.kind.inputs.count) - 10.5)
            }
        }
        .overlay(alignment: .trailing) {
            Button {
                studio.wire = studio.wire == b.id ? nil : b.id
                studio.selected = b.id
            } label: {
                Circle().fill(studio.wire == b.id ? Color.accentColor : tint)
                    .frame(width: studio.wire == b.id ? 16 : 11).frame(width: 22, height: 22).contentShape(Rectangle())
            }.buttonStyle(.plain).disabled(studio.mode != .idle).offset(x: 11).help("Connect output · " + b.name)
        }
        .accessibilityLabel(b.name + " · " + b.kind.rawValue)
    }

    private var inspector: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                TextField("Find a block or port", text: $search)
                Divider()
                if !search.isEmpty {
                    ForEach(studio.diagram.blocks.filter { b in
                        b.name.localizedCaseInsensitiveContains(search) ||
                        b.pins.contains(where: { ($0.name + " " + $0.port + " " + $0.reference).localizedCaseInsensitiveContains(search) })
                    }) { b in
                        Button(b.name) { studio.selected = b.id; search = "" }.buttonStyle(.link)
                    }
                }
                if let b = studio.block {
                    Group {
                        HStack {
                            Label(b.kind.rawValue, systemImage: b.kind.symbol).font(.headline).foregroundStyle(b.kind.tint)
                            Spacer()
                            Text(b.kind.code).font(.caption.monospaced().bold()).foregroundStyle(.secondary)
                        }
                        if let tag = b.tag { Text(tag).font(.caption.monospaced()).textSelection(.enabled) }
                        Text(b.kind.hint).font(.caption).foregroundStyle(.secondary)
                        Text("Properties").font(.headline)
                        TextField("Name", text: field(b, \.name))
                        TextField("Unit", text: field(b, \.unit))
                        if let label = b.kind.parameters.first {
                            LabeledContent(label) {
                                TextField("Value", value: field(b, \.parameter), format: .number).frame(width: 92)
                            }
                        }
                        if b.kind.parameters.count == 2 {
                            let other = field(b, \.second)
                            LabeledContent(b.kind.parameters[1]) {
                                TextField("Value", value: Binding(get: { other.wrappedValue ?? b.upper },
                                    set: { other.wrappedValue = $0 }), format: .number).frame(width: 92)
                            }
                        }
                        if let reason = b.parameterError { Text(reason).foregroundStyle(.orange).font(.caption) }
                        if !b.kind.inputs.isEmpty && b.kind != .imported {
                            Divider()
                            Text("Connections").font(.headline)
                            ForEach(b.kind.inputs, id: \.self) { key in
                                Picker(key, selection: Binding(get: { b.inputs[key] }, set: {
                                    studio.connect(b.id, port: key, source: $0)
                                })) {
                                    Text("Unconnected").tag(UUID?.none)
                                    ForEach(studio.diagram.blocks.filter { $0.id != b.id }) {
                                        Text($0.name).tag(Optional($0.id))
                                    }
                                }
                            }
                        }
                        mapping(b)
                        Divider()
                        if b.kind != .imported {
                            Button { studio.duplicate(b) } label: { Label("Duplicate block", systemImage: "plus.square.on.square") }
                                .keyboardShortcut("d").help("Copies inputs and values without the I/O mapping")
                        }
                        Button("Delete block", role: .destructive) {
                            studio.project.diagrams[studio.diagramIndex].remove(b.id)
                            studio.selected = nil
                            studio.stop(clear: true)
                        }
                    }.disabled(studio.mode != .idle)
                    if !b.pins.isEmpty { references(b) }
                } else { Text("Choose a block in the diagram.").foregroundStyle(.secondary) }
            }.textFieldStyle(.roundedBorder).padding(16)
        }
    }

    private func field<T>(_ b: Block, _ key: WritableKeyPath<Block, T>) -> Binding<T> {
        Binding(get: { (studio.diagram.blocks.first { $0.id == b.id } ?? b)[keyPath: key] }, set: { value in
            guard let i = studio.diagram.blocks.firstIndex(where: { $0.id == b.id }) else { return }
            guard studio.mode == .idle else { return }
            var block = studio.diagram.blocks[i]
            block[keyPath: key] = value
            if block.mapping != b.mapping { block.profile = nil }
            studio.groupedEdit(b.id.uuidString + String(describing: key)) {
                studio.project.diagrams[studio.diagramIndex].blocks[i] = block
            }
        })
    }

    @ViewBuilder private func mapping(_ b: Block) -> some View {
        Divider()
        let binding = field(b, \.mapping)
        Toggle("Monitor an I/O point", isOn: Binding(get: { b.mapping != nil }, set: {
            binding.wrappedValue = $0 ? Mapping() : nil
        }))
        if let m = b.mapping {
            if let profile = b.profile { Text(profile).font(.caption.bold()).foregroundStyle(.teal) }
            let map = Binding(get: { binding.wrappedValue ?? m }, set: { binding.wrappedValue = $0 })
            let number = { (path: WritableKeyPath<Mapping, Int?>, fallback: Int) in
                Binding<Int>(get: { m[keyPath: path] ?? fallback }, set: { value in
                    var copy = m
                    copy[keyPath: path] = value
                    binding.wrappedValue = copy
                })
            }
            Picker("Connection", selection: Binding(get: { m.transport }, set: { transport in
                if transport != m.transport { binding.wrappedValue = Mapping.fresh(transport) }
            })) {
                ForEach(Mapping.transports, id: \.id) { Text($0.name).tag($0.id) }
            }
            switch m.transport {
            case "ouflex", "ouflexc":
                LabeledContent("Object") {
                    TextField("Object", value: number(\.object, 0), format: .number.grouping(.never))
                }
                LabeledContent("Property") {
                    TextField("Property", value: number(\.property, 85), format: .number.grouping(.never))
                }
                LabeledContent("Divisor") { TextField("Divisor", value: map.divisor, format: .number) }
                Text(m.transport == "ouflex"
                     ? "Ouflex RPC read (port 111 and the device's service port). 85 = present value. Enter the IP address on the I/O tab."
                     : "C203/S203 USB service port. 85 = present value, 661 = manual mode, 662 = alarm state. Values are already in engineering units.")
                    .font(.caption).foregroundStyle(.secondary)
            case "eh800":
                Picker("Source", selection: Binding(get: { m.property == nil ? 0 : 1 }, set: { kind in
                    var copy = m
                    copy.property = kind == 0 ? nil : (m.property ?? 1)
                    copy.address = 0
                    binding.wrappedValue = copy
                })) {
                    Text("Measurement (MEASUREMENTS)").tag(0); Text("Parameter (GET PROPERTY)").tag(1)
                }
                if m.property == nil {
                    LabeledContent("Measurement no.") {
                        TextField("Measurement", value: Binding(get: { m.address + 1 }, set: { value in
                            var copy = m
                            copy.address = max(0, value - 1)
                            binding.wrappedValue = copy
                        }), format: .number)
                    }
                } else {
                    LabeledContent("Parameter number") {
                        TextField("Parameter", value: number(\.property, 1), format: .number.grouping(.never))
                    }
                }
                LabeledContent("Divisor") { TextField("Divisor", value: map.divisor, format: .number) }
                Text("Through the EH-800 / EH-800B USB service port. Measurements are already in engineering units; parameters are raw values (for example divisor 10).")
                    .font(.caption).foregroundStyle(.secondary)
            default:
                Picker("Read", selection: Binding(get: { m.function }, set: { fn in
                    var copy = m
                    copy.function = fn
                    if fn < 3 { copy.format = "u16"; copy.divisor = 1 }
                    binding.wrappedValue = copy
                })) {
                    ForEach(1...4, id: \.self) { Text(["01 · Coil", "02 · DI", "03 · Holding", "04 · Input"][$0 - 1]).tag($0) }
                }
                Text("Address · zero-based").font(.caption)
                TextField("Address", value: map.address, format: .number.grouping(.never))
                if m.function >= 3 {
                    Picker("Interpretation", selection: Binding(get: { m.format }, set: { fmt in
                        var copy = m
                        copy.format = fmt
                        if fmt == "ek1" { copy.divisor = 1 }
                        binding.wrappedValue = copy
                    })) {
                        Text("U16").tag("u16"); Text("I16").tag("i16"); Text("EK1 alarm").tag("ek1")
                        Text("I32 · MSW first").tag("i32")
                        Text("U32 · MSW first").tag("u32")
                    }
                    if m.format != "ek1" {
                        LabeledContent("Divisor") { TextField("Divisor", value: map.divisor, format: .number) }
                    }
                }
                Text("Check the address in the site's point map. Ouflex: port 502, ID 9 with EK1 or 1 with the factory application. The connection starts only from the I/O tab.")
                    .font(.caption).foregroundStyle(.secondary)
            }
            if !m.valid {
                Label("Check the values", systemImage: "exclamationmark.triangle").foregroundStyle(.orange).font(.caption)
            }
        }
    }

    private func references(_ b: Block) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("CSV · \(b.pins.count) ports").font(.headline)
            ForEach(b.pins.indices, id: \.self) { i in
                let p = b.pins[i]
                Divider()
                Text(p.port + " · " + p.name).bold()
                Text("\(p.reference) · \(p.period) ms").monospacedDigit()
                if p.object != 0 {
                    ForEach(studio.project.diagrams) { app in
                        ForEach(app.blocks.filter { $0.id != b.id && $0.pins.contains(where: { $0.reference == p.reference }) }) { other in
                            Button(app.name + " / " + other.name) {
                                if let index = studio.project.diagrams.firstIndex(where: { $0.id == app.id }),
                                   index != studio.diagramIndex { studio.chooseDiagram(index) }
                                studio.selected = other.id
                            }.buttonStyle(.link)
                        }
                    }
                }
            }
        }.font(.caption)
    }
}
