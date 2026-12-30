import AppKit
import SwiftUI

/// The page for whole Ouflex applications: library, canvas, inspector and the results below.
struct DesignView: View {
    @ObservedObject var design: DesignSession
    @State private var naming = false
    @State private var name = ""

    var body: some View {
        VStack(spacing: 0) {
            tools
            Divider()
            if let state = design.state, let group = design.current {
                groups(state)
                Divider()
                HStack(spacing: 0) {
                    DesignLibrary(design: design)
                    Divider()
                    PanelSplit { DesignCanvas(design: design, group: group).id(group.name) } bottom: { DesignPanels(design: design) }
                    Divider()
                    DesignInspector(design: design)
                }
            } else if design.refusals > 0 {
                ContentUnavailableView {
                    Label("Could not open the design", systemImage: "doc.badge.ellipsis")
                } description: {
                    Text("Check the recovery folder and try again. Your original draft is still on disk.")
                } actions: {
                    Button("Show folder") { NSWorkspace.shared.activateFileViewerSelecting([design.folder]) }
                    Button("Try again") { design.perform { try await design.begin() } }
                }
            } else { ProgressView("Opening the design…").frame(maxWidth: .infinity, maxHeight: .infinity) }
        }
        .task { design.perform { try await design.begin() } }
        .alert("Ouflex application", isPresented: Binding(get: { design.error != nil }, set: { if !$0 { design.error = nil } })) {
            Button("OK") { design.error = nil }
        } message: { Text(design.error ?? "") }
        .alert("New program group", isPresented: $naming) {
            TextField("Name", text: $name)
            Button("Cancel", role: .cancel) {}
            Button("Create") { design.change("add_group", ["name": .text(name.isEmpty ? "Group" : name)]) }
        }
    }

    private var tools: some View {
        HStack(spacing: 9) {
            Menu {
                Button("Open…") { choose() }
                Button("Save") { save() }.keyboardShortcut("s")
                Button("Save as…") { saveAs() }
                Divider()
                Button("Open the example with three heating circuits") { design.perform { try await design.open(text: design.example ?? "") } }
                Button("Start with an empty design") { design.perform { try await design.open(text: DesignSession.empty) } }
                Divider()
                Button("Show the saved versions in Finder") { NSWorkspace.shared.activateFileViewerSelecting([design.folder]) }
            } label: { Label(design.file?.lastPathComponent ?? "Design", systemImage: "doc") }.fixedSize()
            Button { design.undo() } label: { Image(systemName: "arrow.uturn.backward") }
                .disabled(design.state?.undo != true).keyboardShortcut("z", modifiers: [.command, .option]).help("Undo")
            Button { design.undo(redo: true) } label: { Image(systemName: "arrow.uturn.forward") }
                .disabled(design.state?.redo != true).keyboardShortcut("z", modifiers: [.command, .option, .shift]).help("Redo")
            Label("Offline. Physical channels are not in use.", systemImage: "network.slash").font(.caption).foregroundStyle(.secondary).lineLimit(1)
            Spacer(minLength: 6)
            if let trial = design.snapshot {
                Text(trial.time.replacingOccurrences(of: "T", with: "  ")).font(.callout.monospacedDigit())
            }
            Toggle("Plant", isOn: $design.withPlant).toggleStyle(.checkbox).disabled(design.state?.plant != true || design.simulating)
                .help("Simulate the heat distribution centre around the application")
            Picker("Speed", selection: $design.speed) { ForEach([1.0, 10, 60, 600], id: \.self) { Text("×\(Int($0))").tag($0) } }.labelsHidden().fixedSize().help("Speed of the simulated time")
            if design.playing {
                Button { Task { await design.pause() } } label: { Label("Pause", systemImage: "pause.fill") }.keyboardShortcut("r")
            } else {
                Button { design.play() } label: { Label(design.simulating ? "Continue" : "Simulate", systemImage: "play.fill") }
                    .keyboardShortcut("r").disabled(design.state?.summary == nil).tint(.teal)
            }
            Button { design.step() } label: { Label("Step", systemImage: "forward.frame") }.disabled(design.state?.summary == nil || design.playing).help("Run one second")
            Button { Task { await design.halt() } } label: { Label("Stop", systemImage: "stop.fill") }.disabled(!design.simulating).tint(.orange).help("End the simulation to edit the design")
        }.padding(.horizontal, 12).padding(.vertical, 8)
    }

    private func groups(_ state: DesignState) -> some View {
        HStack(spacing: 6) {
            Text("PROGRAM GROUPS").font(.caption2.bold()).foregroundStyle(.secondary)
            ForEach(state.groups) { group in
                Button { design.group = group.name; design.selection = [] } label: {
                    Text("\(group.name)  \(group.blocks.count)").monospacedDigit().padding(.horizontal, 10).padding(.vertical, 4).contentShape(Rectangle())
                        .background(design.current?.name == group.name ? Color.accentColor.opacity(0.18) : Color.primary.opacity(0.05), in: Capsule())
                }.buttonStyle(.plain).help(group.note)
            }
            Button { name = ""; naming = true } label: { Image(systemName: "plus") }.help("Add a program group").disabled(design.simulating)
            Button { design.change("remove_group", ["name": .text(design.current?.name ?? "")]) } label: { Image(systemName: "minus") }
                .help("Remove the group").disabled(design.simulating || state.groups.count < 2)
            Spacer()
            if design.simulating { Text("Stop the simulation to edit.").font(.caption).foregroundStyle(.secondary) }
        }.buttonStyle(.borderless).padding(.horizontal, 12).padding(.vertical, 6)
    }

    private func choose() {
        let panel = NSOpenPanel()
        panel.allowedContentTypes = [.json]
        if panel.runModal() == .OK, let url = panel.url { design.perform { try await design.open(url) } }
    }

    private func save() {
        if let file = design.file { design.perform { try await design.save(to: file) } } else { saveAs() }
    }

    private func saveAs() {
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.json]
        panel.nameFieldStringValue = "\(design.state?.name ?? "Application").json"
        if panel.runModal() == .OK, let url = panel.url { design.perform { try await design.save(to: url) } }
    }
}

/// Two views above each other. The border between them can be dragged.
private struct PanelSplit<Top: View, Bottom: View>: View {
    @ViewBuilder let top: Top
    @ViewBuilder let bottom: Bottom
    @AppStorage("design.panelHeight") private var height = 300.0
    @State private var start: Double?

    var body: some View {
        GeometryReader { place in
            let shown = min(max(height, 140), max(140, place.size.height - 240))
            VStack(spacing: 0) {
                top.frame(maxWidth: .infinity, maxHeight: .infinity)
                Divider().overlay {
                    Rectangle().fill(.clear).frame(height: 9).contentShape(Rectangle())
                        .onHover { if $0 { NSCursor.resizeUpDown.push() } else { NSCursor.pop() } }
                        .gesture(DragGesture(coordinateSpace: .global).onChanged { drag in
                            if start == nil { start = shown }
                            height = (start ?? shown) - drag.translation.height
                        }.onEnded { _ in start = nil })
                }.zIndex(1)
                bottom.frame(height: shown)
            }
        }
    }
}

/// The state of the design for the bar at the bottom of the window.
struct DesignStatus: View {
    @ObservedObject var design: DesignSession

    var body: some View {
        let problems = design.state?.problems.count ?? 0
        Circle().fill(design.playing ? .teal : problems > 0 ? .orange : .secondary).frame(width: 8, height: 8)
        Text(design.playing ? "Simulation" : design.simulating ? "Paused" : "Editing").bold()
        if let summary = design.state?.summary {
            Text("\(summary.blocks) blocks  ·  \(summary.objects) objects  ·  \(summary.registers) Modbus rows  ·  \(summary.preliminary) preliminary values").monospacedDigit()
        }
        if problems > 0 { Text("\(problems) problem\(problems == 1 ? "" : "s")").bold().foregroundStyle(.orange) }
        Spacer()
        if let error = design.draftError {
            Label("Draft not saved", systemImage: "exclamationmark.triangle.fill").foregroundStyle(.orange).help(error)
        } else {
            Text(design.state?.changed == true ? "Unsaved changes" : design.notice)
        }
    }
}
