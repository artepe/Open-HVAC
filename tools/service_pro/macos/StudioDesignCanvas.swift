import SwiftUI

extension Color {
    /// The colour of a wire or a port: numbers and on/off values must not be mixed up.
    static func signal(_ type: String) -> Color { type == "real" ? .blue : type == "binary" ? .purple : .brown }
}

/// The blocks of one program group with their wires.
struct DesignCanvas: View {
    struct Lead {
        let source, type: String
        let start: CGPoint
        var end: CGPoint
    }

    @ObservedObject var design: DesignSession
    let group: DesignState.Group
    @State private var scale = 0.8
    @State private var lead: Lead?
    @State private var moved = CGSize.zero
    @State private var moving = Set<String>()
    @State private var viewport = CGRect.zero

    private var blocks: [DesignState.Block] {
        group.blocks.map { block in
            guard moving.contains(block.name) else { return block }
            var copy = block
            copy.x = max(20, block.x + moved.width)
            copy.y = max(0, block.y + moved.height)
            return copy
        }
    }

    var body: some View {
        let shown = blocks
        let size = CGSize(width: max((shown.map(\.frame.maxX).max() ?? 0) + 120, viewport.width / scale),
                          height: max((shown.map(\.frame.maxY).max() ?? 0) + 80, viewport.height / scale))
        VStack(spacing: 0) {
            GeometryReader { proxy in
                ScrollViewReader { reader in
                    ScrollView([.horizontal, .vertical]) {
                        ZStack(alignment: .topLeading) {
                            DesignWires(design: design, blocks: shown, lead: lead)
                                .contentShape(Rectangle()).onTapGesture { design.selection = [] }
                            ForEach(shown) { block in card(block).id(block.name).offset(x: block.x, y: block.y) }
                            if shown.isEmpty {
                                Text("Drag a block from the library here.").foregroundStyle(.secondary).padding(40)
                            }
                        }
                        .frame(width: size.width, height: size.height, alignment: .topLeading)
                        .coordinateSpace(name: "canvas")
                        .dropDestination(for: String.self) { items, place in items.first.map { drop($0, at: place) } ?? false }
                        .scaleEffect(scale, anchor: .topLeading)
                        .frame(width: size.width * scale, height: size.height * scale, alignment: .topLeading)
                    }
                    .onChange(of: design.selection) { _, names in
                        if moving.isEmpty, names.count == 1, let name = names.first { withAnimation { reader.scrollTo(name, anchor: nil) } }
                    }
                }
                .onAppear { viewport = CGRect(origin: .zero, size: proxy.size) }
                .onChange(of: proxy.size) { _, size in viewport = CGRect(origin: .zero, size: size) }
            }
            .background(Color(nsColor: .windowBackgroundColor))
            Divider()
            HStack(spacing: 12) {
                Text("\(group.blocks.count) blocks · every \(group.interval) ms").foregroundStyle(.secondary)
                if let lead { Text("\(lead.source) → drop on an input").foregroundStyle(Color.accentColor) }
                Spacer()
                Label("number", systemImage: "circle.fill").foregroundStyle(Color.signal("real"))
                Label("on/off", systemImage: "circle.fill").foregroundStyle(Color.signal("binary"))
                Label("previous round", systemImage: "line.diagonal").foregroundStyle(.orange)
                Button { design.arrange() } label: { Label("Arrange", systemImage: "rectangle.3.group") }.disabled(design.simulating)
                Button { scale = max(0.3, scale - 0.1) } label: { Image(systemName: "minus.magnifyingglass") }.help("Smaller")
                Text("\(Int((scale * 100).rounded())) %").monospacedDigit()
                Button { scale = min(1.6, scale + 0.1) } label: { Image(systemName: "plus.magnifyingglass") }.help("Larger")
            }.font(.caption).labelStyle(.titleAndIcon).buttonStyle(.borderless).padding(.horizontal, 12).padding(.vertical, 7)
        }
        .focusable().focusEffectDisabled()
        .onDeleteCommand { if !design.selection.isEmpty { design.change("remove", ["names": .list(design.selection.map { .text($0) })]) } }
    }

    private func card(_ block: DesignState.Block) -> some View {
        DesignCard(design: design, block: block, lead: lead)
            .gesture(DragGesture(minimumDistance: 3, coordinateSpace: .named("canvas"))
                .onChanged { drag(block, $0) }
                .onEnded { release(block, $0) })
            .onTapGesture {
                if NSEvent.modifierFlags.contains(.shift) || NSEvent.modifierFlags.contains(.command) {
                    if design.selection.remove(block.name) == nil { design.selection.insert(block.name) }
                } else { design.selection = [block.name] }
            }
    }

    /// Dragging from an output draws a wire. Dragging from anywhere else moves the block.
    private func drag(_ block: DesignState.Block, _ gesture: DragGesture.Value) {
        guard !design.simulating else { return }
        if lead == nil && moving.isEmpty {
            if let output = block.outputs.first(where: { pin in
                block.outputPlace(pin.pin).map { abs($0.y - gesture.startLocation.y) < 10 && $0.x - gesture.startLocation.x < 70 } ?? false
            }), let start = block.outputPlace(output.pin) {
                lead = Lead(source: "\(block.name).\(output.pin)", type: output.type, start: start, end: gesture.location)
            } else {
                moving = design.selection.contains(block.name) ? design.selection : [block.name]
            }
        }
        if lead != nil { lead?.end = gesture.location } else { moved = gesture.translation }
    }

    private func release(_ block: DesignState.Block, _ gesture: DragGesture.Value) {
        defer { lead = nil }
        if let lead {
            _ = connect(lead.source, at: gesture.location)
        } else if !moving.isEmpty {
            let places = Dictionary(uniqueKeysWithValues: blocks.filter { moving.contains($0.name) }.map { ($0.name, JSON.list([.number($0.x), .number($0.y)])) })
            design.perform {  // keep the new places on the screen until the session has answered
                defer { moving = []; moved = .zero }
                try await design.edit("move", ["places": .object(places)])
            }
        }
    }

    private func connect(_ source: String, at place: CGPoint) -> Bool {
        guard let target = group.blocks.last(where: { $0.input(at: place) != nil }), let pin = target.input(at: place) else { return false }
        design.change("connect", ["target": .text("\(target.name).\(pin)"), "source": .text(source)])
        design.selection = [target.name]
        return true
    }

    /// The library drops "block:Type" and the list of points "point:Name".
    private func drop(_ item: String, at place: CGPoint) -> Bool {
        guard !design.simulating else { return false }
        let parts = item.split(separator: ":", maxSplits: 1).map(String.init)
        guard parts.count == 2 else { return false }
        if parts[0] == "point" { return connect(parts[1], at: place) }
        design.change("add_block", ["type": .text(parts[1]), "group": .text(group.name), "x": .number(max(20, place.x - 40)), "y": .number(max(0, place.y - 20))])
        return true
    }
}

/// The wires between the blocks of a group. Wires from points and other groups are written beside the inputs.
struct DesignWires: View {
    @ObservedObject var design: DesignSession
    let blocks: [DesignState.Block]
    let lead: DesignCanvas.Lead?

    var body: some View {
        let places = Dictionary(blocks.map { ($0.name, $0) }) { first, _ in first }
        Canvas { context, size in
            var dots = Path()
            for x in stride(from: 24.0, to: size.width, by: 24) {
                for y in stride(from: 24.0, to: size.height, by: 24) { dots.addRect(CGRect(x: x, y: y, width: 1, height: 1)) }
            }
            context.fill(dots, with: .color(.secondary.opacity(0.35)))
            for block in blocks {
                for wire in block.inputs where wire.inGroup {
                    guard let source = wire.source, let dot = source.firstIndex(of: "."), let from = places[String(source[..<dot])],
                          let start = from.outputPlace(String(source[source.index(after: dot)...])), let end = block.inputPlace(wire.pin) else { continue }
                    let earlier = wire.kind == "previous round", chosen = design.selection.contains(block.name) || design.selection.contains(from.name)
                    let value = design.value(source)
                    var color = earlier ? Color.orange : Color.signal(wire.type)
                    if design.simulating && wire.type == "binary" { color = value == 0 ? .secondary : .green }
                    let path = Self.path(from: start, to: end, below: max(from.frame.maxY, block.frame.maxY) + 14)
                    context.stroke(path, with: .color(color.opacity(chosen ? 1 : 0.5)),
                                   style: StrokeStyle(lineWidth: chosen ? 2.6 : 1.6, lineCap: .round, lineJoin: .round, dash: earlier ? [6, 4] : []))
                }
            }
            if let lead {
                context.stroke(Self.path(from: lead.start, to: lead.end, below: nil), with: .color(Color.signal(lead.type)), style: StrokeStyle(lineWidth: 2.4, dash: [5, 4]))
            }
        }
    }

    static func path(from start: CGPoint, to end: CGPoint, below: Double?) -> Path {
        var path = Path()
        path.move(to: start)
        let gap = end.x - start.x
        if gap > 24 || below == nil {
            let bend = max(24, abs(gap) / 2)
            path.addCurve(to: end, control1: CGPoint(x: start.x + bend, y: start.y), control2: CGPoint(x: end.x - bend, y: end.y))
        } else if let below {  // back to the left: around the lower edge of both blocks
            for point in [CGPoint(x: start.x + 16, y: start.y), CGPoint(x: start.x + 16, y: below), CGPoint(x: end.x - 16, y: below), CGPoint(x: end.x - 16, y: end.y), end] {
                path.addLine(to: point)
            }
        }
        return path
    }
}

/// One block: its outputs first, then the inputs with their sources, or their values during a trial.
struct DesignCard: View {
    @ObservedObject var design: DesignSession
    let block: DesignState.Block
    let lead: DesignCanvas.Lead?

    private var troubled: Bool {
        design.state?.problems.contains { $0.where == block.name || $0.where.hasPrefix(block.name + ".") } ?? false
    }

    var body: some View {
        let chosen = design.selection.contains(block.name)
        VStack(spacing: 0) {
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                VStack(alignment: .leading, spacing: 1) {
                    Text(block.name).font(.system(size: 13, weight: .semibold)).lineLimit(1)
                    Text(block.type).font(.system(size: 10)).foregroundStyle(.secondary).lineLimit(1)
                }
                Spacer(minLength: 2)
                if troubled { Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange) }
                if block.alarm != nil { Image(systemName: active ? "bell.fill" : "bell").foregroundStyle(active ? .red : .secondary) }
                if block.order > 0 {
                    Text("\(block.order)").font(.system(size: 10, weight: .bold).monospacedDigit()).foregroundStyle(.secondary)
                        .padding(.horizontal, 5).padding(.vertical, 1).background(.quaternary, in: Capsule()).help("Order in the program group")
                }
            }.padding(.horizontal, 10).frame(height: DesignState.Block.head)
            ForEach(block.outputs) { output in
                HStack(spacing: 5) {
                    Text(design.reading("\(block.name).\(output.pin)", type: output.type) ?? output.point ?? "")
                        .foregroundStyle(design.simulating ? Color.accentColor : .secondary).lineLimit(1).truncationMode(.middle)
                    Spacer(minLength: 2)
                    Text(output.pin)
                }.modifier(PortRow(color: .signal(output.type), side: .trailing, filled: true, dimmed: lead != nil))
            }
            ForEach(block.inputs) { wire in
                HStack(spacing: 5) {
                    Text(wire.pin).layoutPriority(1)
                    Spacer(minLength: 2)
                    Text(design.reading(wire) ?? wire.text).foregroundStyle(tint(wire)).italic(wire.kind == "default" && !design.simulating)
                        .lineLimit(1).truncationMode(.middle)
                }.modifier(PortRow(color: .signal(wire.type), side: .leading, filled: wire.source != nil, dimmed: lead.map { $0.type != wire.type } ?? false))
                    .help("\(wire.pin) ← \(wire.text)  ·  \(wire.kind)")
            }
            if !block.extra.isEmpty {
                Text("+ \(block.extra.first ?? "")\(block.extra.count > 1 ? " … \(block.extra.last ?? "")" : "")")
                    .font(.system(size: 10)).foregroundStyle(.tertiary).frame(maxWidth: .infinity, alignment: .leading).padding(.leading, 12)
                    .frame(height: DesignState.Block.row).help("Drop a wire here to use the next free input")
            }
            Spacer(minLength: 0)
        }
        .frame(width: DesignState.Block.width, height: block.height)
        .background(RoundedRectangle(cornerRadius: 9).fill(Color(nsColor: .controlBackgroundColor)))
        .overlay(RoundedRectangle(cornerRadius: 9).stroke(chosen ? Color.accentColor : troubled ? .orange : active ? .red : .secondary.opacity(0.4), lineWidth: chosen ? 2.2 : 1))
        .shadow(color: .black.opacity(0.08), radius: 3, y: 1)
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine).accessibilityLabel("\(block.name), \(block.type)")
    }

    private var active: Bool { block.alarm != nil && design.snapshot?.alarms.first { $0.name == block.name }?.active == true }

    private func tint(_ wire: DesignState.Wire) -> Color {
        if design.simulating { return .accentColor }
        return wire.kind == "wrong" ? .red : wire.kind == "previous round" ? .orange : wire.kind == "default" ? .secondary.opacity(0.7) : .secondary
    }
}

private struct PortRow: ViewModifier {
    let color: Color
    let side: HorizontalEdge
    let filled, dimmed: Bool

    func body(content: Content) -> some View {
        content.font(.system(size: 11)).padding(.horizontal, 12).frame(height: DesignState.Block.row)
            .overlay(alignment: side == .leading ? .leading : .trailing) {
                Circle().fill(filled ? color : Color(nsColor: .controlBackgroundColor)).overlay(Circle().stroke(color, lineWidth: 1.5))
                    .frame(width: 9, height: 9).offset(x: side == .leading ? -4.5 : 4.5)
            }
            .opacity(dimmed ? 0.35 : 1)
    }
}

/// The library of blocks and the points of the design, both ready to be dragged to the canvas.
struct DesignLibrary: View {
    @ObservedObject var design: DesignSession
    @State private var search = ""
    @State private var points = false
    static let sections = [("sensors", "Sensors, simulated"), ("settings", "Settings"), ("schedules", "Schedules"), ("values", "Results"), ("outputs", "Outputs, not connected"), ("alarms", "Alarms")]

    var body: some View {
        VStack(spacing: 8) {
            Picker("", selection: $points) { Text("Blocks").tag(false); Text("Points").tag(true) }.pickerStyle(.segmented).labelsHidden()
            HStack {
                TextField("Search", text: $search).textFieldStyle(.roundedBorder)
                if points { adder }
            }
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 3) { if points { pointList } else { blockList } }.padding(.bottom, 12)
            }
        }.padding(10).frame(width: 226).background(.bar)
    }

    private func found(_ texts: String...) -> Bool { search.isEmpty || texts.contains { $0.localizedCaseInsensitiveContains(search) } }

    @ViewBuilder private var blockList: some View {
        let kinds = (design.catalog?.blocks ?? []).filter { found($0.name, $0.text, $0.group) }
        ForEach(Array(Set(kinds.map(\.group))).sorted(), id: \.self) { group in
            Text(group.uppercased()).font(.caption2.bold()).foregroundStyle(.secondary).padding(.top, 8)
            ForEach(kinds.filter { $0.group == group }) { kind in
                HStack(spacing: 6) {
                    Text(kind.name).lineLimit(1)
                    Spacer(minLength: 0)
                    if !kind.exact { Text("≈").foregroundStyle(.orange).help("The simulation model of this block is approximate") }
                    Text("\(kind.inputs.count) → \(kind.outputs.count)").font(.caption2.monospacedDigit()).foregroundStyle(.tertiary)
                }.modifier(LibraryRow(chosen: false)).help(kind.text).draggable("block:\(kind.name)")
                    .onTapGesture(count: 2) {
                        guard let group = design.current, !design.simulating else { return }
                        design.change("add_block", ["type": .text(kind.name), "group": .text(group.name), "x": 40, "y": .number((group.blocks.map(\.frame.maxY).max() ?? 0) + 28)])
                    }
            }
        }
    }

    @ViewBuilder private var pointList: some View {
        ForEach(Self.sections, id: \.0) { section, title in
            let items = (design.state?.points ?? []).filter { $0.section == section && found($0.name, $0.title) }
            if !items.isEmpty {
                Text(title.uppercased()).font(.caption2.bold()).foregroundStyle(.secondary).padding(.top, 8)
                ForEach(items) { point in
                    HStack(spacing: 6) {
                        Circle().fill(Color.signal(point.real == true ? "real" : "binary")).frame(width: 6, height: 6)
                        Text(point.name).lineLimit(1).truncationMode(.middle)
                        Spacer(minLength: 0)
                        if design.snapshot?.held.keys.contains(point.name) == true { Image(systemName: "hand.raised.fill").foregroundStyle(.orange).font(.caption2) }
                        Text(design.reading(point.name, type: point.real == true ? "real" : "binary", unit: point.unit) ?? point.data["value"]?.label ?? "")
                            .font(.caption.monospacedDigit()).foregroundStyle(design.simulating ? Color.accentColor : .secondary).lineLimit(1)
                    }.modifier(LibraryRow(chosen: design.selection.contains(point.name))).help(point.title)
                        .draggable("point:\(point.name)").onTapGesture { design.selection = [point.name] }
                }
            }
        }
    }

    private var adder: some View {
        Menu {
            Button("Sensor, number") { design.change("add_point", ["section": "sensors"]) }
            Button("Sensor, on/off") { design.change("add_point", ["section": "sensors", "binary": true]) }
            Divider()
            Button("Setting, number") { design.change("add_point", ["section": "settings"]) }
            Button("Setting, on/off") { design.change("add_point", ["section": "settings", "binary": true]) }
            Divider()
            Button("Schedule") { design.change("add_point", ["section": "schedules"]) }
        } label: { Image(systemName: "plus") }.menuStyle(.borderlessButton).fixedSize().disabled(design.simulating).help("Add a point")
    }
}

struct LibraryRow: ViewModifier {
    let chosen: Bool
    func body(content: Content) -> some View {
        content.font(.callout).padding(.horizontal, 7).padding(.vertical, 4).contentShape(Rectangle())
            .background(chosen ? Color.accentColor.opacity(0.18) : Color.primary.opacity(0.04), in: RoundedRectangle(cornerRadius: 6))
    }
}
