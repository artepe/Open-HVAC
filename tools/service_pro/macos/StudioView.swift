import SwiftUI

struct StudioView<ControllerPanel: View>: View {
    @ObservedObject var studio: StudioSession
    @StateObject private var launcher = ToolSession()
    @ObservedObject var design: DesignSession
    @ViewBuilder let controllerPanel: () -> ControllerPanel
    @Environment(\.openWindow) private var openWindow
    @State private var appName = ""
    @State private var help = false
    @State private var compiler = false
    @State private var naming = false
    @State private var removing = false
    @State private var newProject = false
    private let version = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "development build"
    private let icons: [StudioPage: String] = [
        .design: "flowchart", .graph: "square.3.layers.3d", .debug: "play.square.stack", .catalog: "books.vertical", .monitor: "waveform.path.ecg",
        .alarms: "bell", .project: "clock.arrow.circlepath", .tool: "macwindow", .eh203: "dial.medium"
    ]

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 15) {
                Image(systemName: "point.3.connected.trianglepath.dotted")
                    .font(.system(size: 21, weight: .semibold)).foregroundStyle(.white)
                    .frame(width: 39, height: 39).background(LinearGradient(colors: [.teal, .blue], startPoint: .topLeading, endPoint: .bottomTrailing), in: RoundedRectangle(cornerRadius: 10))
                VStack(alignment: .leading, spacing: 2) {
                    Text("Service Pro Studio").font(.title3.bold())
                    if studio.page == .eh203 {
                        Text("Ouman EH-203  ·  Lämmityksen säätö").foregroundStyle(.secondary)
                    } else {
                        Text(studio.page == .design ? design.state?.name ?? "" : studio.project.name + (studio.dirty ? "  •" : "")).foregroundStyle(.secondary).lineLimit(1)
                    }
                }
                Spacer()
                if studio.page != .design && studio.page != .eh203 { actions } else if studio.mode != .idle {
                    Button { studio.stop() } label: { Label("Stop · \(studio.mode.rawValue)", systemImage: "stop.fill") }.tint(.orange)
                }
                #if STUDIO_STANDALONE
                Button { openWindow(id: "service") } label: { Label("EH-203", systemImage: "rectangle.on.rectangle") }
                    .keyboardShortcut("2", modifiers: [.command, .option]).help("Open EH-203 in a separate window")
                #else
                Button { openWindow(id: "service") } label: { Label("Service", systemImage: "rectangle.on.rectangle") }
                    .keyboardShortcut("2", modifiers: [.command, .option]).help("Open the service dashboard")
                #endif
            }.controlSize(.large).padding(.horizontal, 18).padding(.vertical, 13)
            Divider()
            HStack(spacing: 0) {
                sidebar
                Divider()
                Group {
                    switch studio.page {
                    case .design: DesignView(design: design)
                    case .graph: StudioGraph(studio: studio)
                    case .debug: StudioDebug(studio: studio)
                    case .catalog: StudioCatalog(studio: studio)
                    case .monitor: StudioMonitor(studio: studio)
                    case .alarms: StudioAlarms(studio: studio)
                    case .project: StudioVersions(studio: studio)
                    case .tool: StudioTool(launcher: launcher)
                    case .eh203: controllerPanel()
                    }
                }.frame(maxWidth: .infinity, maxHeight: .infinity)
            }
            Divider()
            HStack(spacing: 10) {
                if studio.page == .eh203 {
                    Text("EH-203  ·  G  Vaihda piiriä     ↑ ↓  Selaa     − +  Muuta     Enter  OK     Esc  Palaa")
                    Spacer()
                } else if studio.page == .design { DesignStatus(design: design) } else { status }
                Text("·  Local  /  \(version)").foregroundStyle(.secondary)
            }.font(.caption).padding(.horizontal, 16).padding(.vertical, 9)
        }
        .sheet(isPresented: $compiler) { StudioCompiler(studio: studio) }
        .sheet(isPresented: $help) { StudioHelp() }
        .sheet(isPresented: $studio.coding) { StudioCode(studio: studio) }
        .sheet(isPresented: $studio.checking) { StudioDiagnostics(studio: studio) }
        .disabled(studio.importing)
        .overlay { if studio.importing { ProgressView("Importing…").padding().background(.regularMaterial, in: RoundedRectangle(cornerRadius: 12)) } }
        .alert("Studio", isPresented: Binding(get: { studio.error != nil }, set: { if !$0 { studio.error = nil } })) {
            Button("OK") { studio.error = nil }
        } message: { Text(studio.error ?? "") }
        .alert(newProject ? "New project" : "New application", isPresented: $naming) {
            TextField("Name", text: $appName)
            Button("Cancel", role: .cancel) {}
            Button("Create") {
                let name = appName.trimmingCharacters(in: .whitespacesAndNewlines)
                guard !name.isEmpty else { return }
                if newProject {
                    studio.attempt { try studio.switchProject(StudioProject(name: name, diagrams: [Diagram(name: "Application 1")]), saved: false) }
                } else if studio.project.diagrams.count >= 1500 {
                    studio.error = "A project holds at most 1,500 applications."
                } else {
                    studio.project.diagrams.append(Diagram(name: name))
                    studio.chooseDiagram(studio.project.diagrams.count - 1)
                }
            }
        }
        .confirmationDialog("Remove \(studio.diagram.name) from this draft?", isPresented: $removing, titleVisibility: .visible) {
            Button("Save a version and remove the application", role: .destructive) {
                studio.attempt {
                    try studio.save()
                    let index = studio.diagramIndex
                    var revised = studio.project
                    revised.diagrams.remove(at: index)
                    studio.diagramIndex = 0
                    studio.project = revised
                    studio.chooseDiagram(0)
                }
            }
        }
        .onDisappear { studio.stop() }
    }

    private func addExample(_ name: String, _ source: String) {
        studio.attempt {
            let example = try Logic.compile(source, into: Diagram(name: name))
            try studio.install(example, asNew: true)
        }
    }

    /// The commands of the diagram and the testing pages.
    @ViewBuilder private var actions: some View {
        if studio.mode == .idle {
            Button { studio.coding = true } label: { Label("Program", systemImage: "chevron.left.forwardslash.chevron.right") }
                .keyboardShortcut("e", modifiers: [.command, .shift]).help("Edit as text")
            Button { studio.checking = true } label: { Label("Check", systemImage: "checkmark.circle") }
                .keyboardShortcut("b")
            Button { studio.start(.simulation) } label: { Label("Simulate", systemImage: "play.fill") }
                .keyboardShortcut("r").tint(.teal).help("Local simulation")
        } else {
            if studio.mode == .simulation {
                Button { studio.pause() } label: { Label("Pause", systemImage: "pause.fill") }
            } else if studio.mode == .paused {
                Button { studio.step() } label: { Label("Step", systemImage: "forward.frame") }
                Button { studio.start(.simulation) } label: { Label("Continue", systemImage: "play.fill") }
            }
            Button { studio.stop() } label: { Label("Stop", systemImage: "stop.fill") }.tint(.orange)
        }
        Button { studio.attempt { try studio.save() } } label: {
            Label("Save", systemImage: "square.and.arrow.down")
        }.keyboardShortcut("s").buttonStyle(.borderedProminent)
    }

    @ViewBuilder private var status: some View {
        Circle().fill(studio.mode == .idle ? Color.secondary : studio.mode == .live ? .orange : .teal)
            .frame(width: 8, height: 8)
        Text(studio.mode.rawValue).bold()
        if studio.mode == .idle && studio.latest != nil { Text("Last sample · " + studio.source) }
        if studio.mode == .simulation || studio.mode == .paused {
            Text("Step \(studio.tick)  ·  No device connection").monospacedDigit()
        }
        if !studio.overrides.isEmpty {
            Text("Test values \(studio.overrides.count)").bold().foregroundStyle(.orange)
        }
        if !studio.failures.isEmpty { Text("\(studio.failures.count) read errors").foregroundStyle(.orange) }
        Spacer()
        Text(studio.dirty ? "Unsaved changes" : studio.notice)
    }

    private var sidebar: some View {
        VStack(alignment: .leading, spacing: 5) {
            Button { compiler = true } label: {
                Label("Ouflex compiler", systemImage: "cpu")
                    .frame(maxWidth: .infinity, alignment: .leading)
            }.disabled(studio.mode != .idle)
            Menu {
                Button("New project…") { appName = ""; newProject = true; naming = true }
                Button("Heating example") {
                    studio.attempt { try studio.switchProject(.demo(), saved: false) }
                }
                Divider()
                Button("Add PI control and heating curve") { addExample("Heating curve and PI", Logic.heating) }
                Button("Add pump summer stop") { addExample("Summer stop", Logic.pump) }
                Divider()
                Button("Import connection CSV…") { studio.importFile("connections") }
                Button("Open backup…") { studio.importFile("project") }
                Divider()
                ForEach(studio.projects) { project in
                    Button(project.name + " · " + project.time.formatted(date: .numeric, time: .shortened)) {
                        studio.attempt { try studio.open(project.id) }
                    }.disabled(studio.revisions.first?.id == project.id)
                }
            } label: { Label("Projects", systemImage: "folder") }
                .controlSize(.large).disabled(studio.mode != .idle).padding(.bottom, 12)
            Text("WORKSPACE").font(.caption.bold()).foregroundStyle(.secondary).padding(.leading, 8)
            ForEach(StudioPage.allCases, id: \.self) { page in
                Button { studio.page = page } label: {
                    HStack {
                        Image(systemName: icons[page] ?? "circle").frame(width: 20)
                        Text(page.rawValue)
                        Spacer()
                    }.padding(8).contentShape(Rectangle())
                        .background(studio.page == page ? Color.accentColor.opacity(0.16) : .clear,
                                    in: RoundedRectangle(cornerRadius: 7))
                }.buttonStyle(.plain).foregroundStyle(studio.page == page ? Color.accentColor : .primary)
            }
            Divider().padding(.vertical, 10)
            HStack {
                Text("APPLICATIONS").font(.caption.bold()).foregroundStyle(.secondary)
                Spacer()
                Button { appName = ""; newProject = false; naming = true } label: { Image(systemName: "plus") }
                    .help("Add application")
                Button { removing = true } label: { Image(systemName: "minus") }
                    .disabled(studio.project.diagrams.count == 1).help("Remove selected application")
            }.buttonStyle(.borderless).padding(.horizontal, 7).disabled(studio.mode != .idle)
            ScrollView {
                LazyVStack(spacing: 4) {
                    ForEach(Array(studio.project.diagrams.enumerated()), id: \.element.id) { index, app in
                        Button { studio.chooseDiagram(index) } label: {
                            HStack {
                                Image(systemName: index == studio.diagramIndex ? "square.fill" : "square")
                                    .foregroundStyle(.teal).font(.caption)
                                Text(app.name).lineLimit(2)
                                Spacer()
                                Text("\(app.blocks.count)").foregroundStyle(.secondary).monospacedDigit()
                            }.padding(8).contentShape(Rectangle())
                        }.buttonStyle(.plain).help(app.name)
                    }
                }
            }.disabled(studio.mode != .idle)
            Button { help = true } label: { Label("Quick guide", systemImage: "questionmark.circle") }
                .buttonStyle(.borderless).padding(5)
            Button { studio.importFile("connections") } label: { Label("Import connection CSV…", systemImage: "square.and.arrow.down") }
                .buttonStyle(.borderless).disabled(studio.mode != .idle).padding(5)
        }.padding(12).frame(width: 190).background(.bar)
    }
}

struct StudioHelp: View {
    @Environment(\.dismiss) private var dismiss
    var body: some View {
        VStack(alignment: .leading, spacing: 15) {
            HStack {
                Label("Studio  /  Quick guide", systemImage: "questionmark.circle").font(.title2.bold())
                Spacer()
                Button("Close") { dismiss() }.keyboardShortcut(.defaultAction)
            }
            Divider()
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    Text("Try the pump summer stop").font(.headline)
                    Text("Choose Projects → Add pump summer stop. Open Testing and give the outdoor temperature the test value 13. Press Step four times. The pump request changes to 1 three seconds after the first sample. Set 17 and press Step. The request returns to zero.")
                    Text("Draw or write").font(.headline)
                    Text("Choose Add block. Click the source's right port and then the target's left port. You can also pick an input in the menu on the right. Arrange lays the blocks out in execution order.")
                    Text("Program opens the same diagram as text. Each line creates one block. The example calculates the control error and limits the output request to 0–100 %.")
                    Text("sp = CONST(36)\nt = SENSOR(34)\ne = SUB(sp, t)\np = GAIN(e, 24)\ny = OUT(p)")
                        .font(.body.monospaced()).textSelection(.enabled).padding(12)
                        .frame(maxWidth: .infinity, alignment: .leading).background(.quaternary, in: RoundedRectangle(cornerRadius: 8))
                    Text("Choose Update diagram and review the changes. A tag keeps the existing block's mappings. Back up the whole project in the Versions view.")
                    Text("Keyboard shortcuts").font(.headline)
                    Text("⇧⌘E  Program      ⌘B  Check      ⌘R  Simulate      ⌘S  Save version\n⌘D  Duplicate      ⌥⌘Z  Undo in diagram      ⇧⌥⌘Z  Redo")
                    Divider()
                    Text("The simulation runs on the Mac. Check point library data against the site's application version. I/O and trends reads the chosen points after you confirm. Service opens a separate Service Pro window, which may also have write functions.")
                        .foregroundStyle(.secondary)
                }.fixedSize(horizontal: false, vertical: true).frame(maxWidth: .infinity, alignment: .leading)
            }
        }.padding(22).frame(width: 640, height: 525)
    }
}
