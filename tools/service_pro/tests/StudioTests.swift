import Foundation

func check(_ condition: Bool, _ why: String) throws {
    if !condition { throw StudioError(why) }
}

func mustReject(_ label: String, _ operation: () throws -> Void) throws {
    do { try operation() } catch { return }
    throw StudioError("Expected rejection: " + label)
}

@main
struct Tests {
    static func main() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent("Studio test \(UUID())")
        let fm = FileManager.default
        try fm.createDirectory(at: root, withIntermediateDirectories: true)
        defer { try? fm.removeItem(at: root) }
        let resources = URL(fileURLWithPath: CommandLine.arguments[1])
        let obstacle = CGRect(x: 90, y: 30, width: 120, height: 80)
        let left = CGPoint(x: 10, y: 70), right = CGPoint(x: 290, y: 70)
        let route = WireRoute.points(from: left, to: right, around: [obstacle])
        try check(route.first == left && route.last == right, "Connection endpoints")
        for (a, b) in zip(route, route.dropFirst()) {
            let segment = CGRect(x: min(a.x, b.x), y: min(a.y, b.y),
                                 width: max(0.5, abs(b.x - a.x)), height: max(0.5, abs(b.y - a.y)))
            try check(!segment.intersects(obstacle), "Wire crosses the intervening block")
        }
        let design = DesignSession(resources: resources, folder: root.appendingPathComponent("Designs"))
        try await design.begin()
        try check(design.state?.name == "ThreeCircuits" && design.state?.problems.isEmpty == true &&
                  design.state?.summary?.physical == 0, "Bundled example and isolated outputs")
        try await design.start()
        try await design.advance(2)
        try check(design.snapshot?.elapsed == 2, "Three-circuit simulation through the Python worker")
        await design.halt()
        print("Three-circuit design opened and simulated locally")
        let recovery = root.appendingPathComponent("Recovery")
        try fm.createDirectory(at: recovery, withIntermediateDirectories: true)
        let damaged = Data([0xff, 0x00, 0x7b])
        let draft = recovery.appendingPathComponent("draft.json")
        try damaged.write(to: draft)
        let restored = DesignSession(resources: resources, folder: recovery)
        try await restored.begin()
        let recoveryVersions = recovery.appendingPathComponent("Versions")
        let backups = try fm.contentsOfDirectory(at: recoveryVersions, includingPropertiesForKeys: nil)
        try check(restored.error != nil && backups.count == 1, "Report unreadable draft")
        try check(try Data(contentsOf: backups[0]) == damaged, "Keep original bytes")
        try await restored.open(text: DesignSession.empty)
        try await restored.edit("add_group", ["name": "Second"])
        let before = restored.state?.text
        try fm.moveItem(at: recoveryVersions, to: root.appendingPathComponent("Backups"))
        try damaged.write(to: recoveryVersions)
        var refused = false
        do { try await restored.open(text: DesignSession.empty) } catch { refused = true }
        let worker: DesignState = try await restored.ask("state")
        try check(refused && worker.text == before && restored.state?.text == before, "Failed backup keeps worker and editor in sync")
        try fm.removeItem(at: recoveryVersions)
        try fm.removeItem(at: draft)
        try fm.createDirectory(at: draft, withIntermediateDirectories: false)
        try await restored.edit("add_group", ["name": "Third"])
        try check(restored.draftError != nil, "Report failed autosave")
        try fm.removeItem(at: draft)
        let destination = root.appendingPathComponent("New design.json")
        try damaged.write(to: destination)
        try await restored.save(to: destination)
        let copies = try fm.contentsOfDirectory(at: recoveryVersions, includingPropertiesForKeys: nil)
        try check(try Data(contentsOf: copies[0]) == damaged, "Preserve replaced file even if it is not UTF-8")
        try check(restored.draftError == nil, "Autosave recovers")
        print("Draft recovery, version preservation and failed autosave OK")
        try graph()
        let demoSum = OuflexGraph.example()
        let internalGraph = try OuflexGraph(demoSum)
        try check(internalGraph.variables == ["A": .number(7), "B": .number(11)] &&
                  internalGraph.blocks.first?.inputs == ["A", "B"], "Ouflex graph wiring")
        try check(try demoSum.diagrams[0].simulate(step: 0)[demoSum.diagrams[0].blocks[2].id] == 18,
                  "Ouflex simulation")
        try mustReject("hardware diagram") { _ = try OuflexGraph(.demo()) }
        var incomplete = demoSum
        incomplete.diagrams[0].blocks[2].inputs["B"] = nil
        try mustReject("incomplete Add") { _ = try OuflexGraph(incomplete) }
        let preview = try await StudioWorker(resources: resources).compileOuflex(
            OuflexRequest(action: "simulate", graph: internalGraph, factory: "", ek1: "", output: "",
                          host: "", bench: false, plan: nil, confirmed: nil))
        try check(preview.simulated?["Total"] == 18, "Studio to Python compiler")
        let clockDemo = OuflexGraph.clockExample()
        let clockDiagram = clockDemo.diagrams[0]
        let roundTrip = try Logic.compile(Logic.source(clockDiagram), into: clockDiagram)
        let clockID = roundTrip.blocks[2].id
        for step in [0, 1, 23, 59, 60, 61] {
            try check(try roundTrip.simulate(step: step)[clockID] == Double(step % 60) + 7.25, "Clock scan")
        }
        let clock = try OuflexGraph(clockDemo)
        try check(clock.schema == 2 && clock.variables["Seconds"] == .seconds, "Clock source")
        let minute = try await StudioWorker(resources: resources).compileOuflex(
            OuflexRequest(action: "simulate", graph: clock, factory: "", ek1: "", output: "",
                          host: "", bench: false, plan: nil, confirmed: nil))
        try check(minute.cycle?.count == 60 && minute.cycle?.last?["Total"] == 66.25, "Whole minute")
        var twice = clockDemo
        twice.diagrams[0].blocks[1].kind = .seconds
        try mustReject("duplicate clock") { _ = try OuflexGraph(twice) }
        try transports()
        try programming()
        try editing(root, resources: resources)
        try versions(root)
        try launch(root)
        try await integration(root, resources: resources)
        print("Studio Swift tests passed")
    }

    static func graph() throws {
        let demo = StudioProject.demo()
        var diagram = demo.diagrams[0]
        let t = diagram.blocks[1], output = diagram.blocks[4], alarm = diagram.blocks[5]
        try check(try diagram.simulate(step: 0)[output.id] == 48, "Sensor through gain")
        try check(try diagram.simulate(step: 8)[alarm.id] == 1, "High limit")
        try check(try diagram.simulate(step: 23)[alarm.id] == 0, "Return to normal")
        diagram.blocks[2].inputs["A (+)"] = output.id
        try mustReject("cycle") { _ = try diagram.ordered() }
        diagram = demo.diagrams[0]
        diagram.remove(t.id)
        try check(try diagram.simulate(step: 0)[output.id] == nil, "No synthetic zero on missing link")
        try check(diagram.blocks.allSatisfy { !$0.inputs.values.contains(t.id) }, "Clean edge removal")
        var copy = demo
        copy.diagrams[0].blocks.append(t)
        try mustReject("duplicate") { _ = try copy.validated() }
        copy = demo
        copy.diagrams[0].blocks[0].mapping = Mapping(function: 6)
        try mustReject("write code") { _ = try copy.validated() }
        var legacy = String(decoding: try JSONEncoder().encode(demo), as: UTF8.self)
        for (english, finnish) in [("Sensor", "Mittaus"), ("Setpoint", "Asetusarvo"), ("Difference", "Erotus"),
                                   ("Gain", "Vahvistus"), ("Output", "Lähtö"), ("High limit", "Yläraja")] {
            legacy = legacy.replacingOccurrences(of: "\"kind\":\"\(english)\"", with: "\"kind\":\"\(finnish)\"")
        }
        legacy = legacy.replacingOccurrences(of: "\"Input\":", with: "\"Tulo\":")
        try check(legacy.contains("\"Tulo\"") && legacy.contains("\"Mittaus\""), "Legacy fixture")
        let reopened = try JSONDecoder().decode(StudioProject.self, from: Data(legacy.utf8)).validated()
        try check(reopened == demo, "Finnish project from Studio 0.9-0.11 opens")
        print("Graph, simulation and validation OK")
    }

    static func transports() throws {
        let usb = Mapping(source: "ouflexc", object: 21, property: 85)
        let rpc = Mapping(source: "ouflex", object: 9240594, property: 85)
        let eh = Mapping(address: 8, source: "eh800")
        try check(usb.valid && rpc.valid && eh.valid && Mapping(source: "eh800", property: 131).valid, "Device sources")
        try check(Mapping(source: "modbus").source == nil && Mapping().transport == "modbus", "Modbus stays the default")
        for bad in [Mapping(source: "eh800", property: 402), Mapping(source: "eh800", property: 401),
                    Mapping(address: 64, source: "eh800"), Mapping(source: "ouflexc", object: 0),
                    Mapping(source: "ouflexc"), Mapping(source: "ouflex"), Mapping(source: "bacnet"),
                    Mapping(format: "ek1", divisor: 1, source: "ouflexc", object: 1, property: 85),
                    Mapping(source: "ouflex", object: 1, property: 85).with(divisor: 0)] {
            try check(!bad.valid, "Reject \(bad)")
        }
        let old = Data(#"{"function":3,"address":202,"format":"i32","divisor":10}"#.utf8)
        let decoded = try JSONDecoder().decode(Mapping.self, from: old)
        try check(decoded == Mapping(function: 3, address: 202, format: "i32", divisor: 10), "Old projects open unchanged")
        try check(!String(decoding: try JSONEncoder().encode(decoded), as: UTF8.self).contains("source"), "Old format kept")
        let back = try JSONDecoder().decode(Mapping.self, from: try JSONEncoder().encode(usb))
        try check(back == usb && back.label == "USB 203 · 21/85" && eh.label == "EH-800 USB · measurement 9", "Round-trip and labels")
        var demo = StudioProject.demo()
        demo.diagrams[0].blocks[0].mapping = Mapping(source: "eh800", property: 402)
        try mustReject("EH-800 web password") { _ = try demo.validated() }
        demo.diagrams[0].blocks[0].mapping = usb
        demo.diagrams[0].blocks[1].mapping = rpc
        _ = try demo.validated()
        let points = demo.diagrams[0].blocks.compactMap(LivePoint.init)
        let json = String(decoding: try JSONEncoder().encode(points), as: UTF8.self)
        try check(json.contains(#""source":"ouflexc""#) && json.contains(#""object":9240594"#), "Live request carries the source")
        print("Device transports OK")
    }

    static func programming() throws {
        let demo = StudioProject.demo()
        var diagram = demo.diagrams[0]
        diagram.blocks[1].mapping = Mapping(function: 3, address: 202, format: "i32", divisor: 10)
        diagram.blocks[1].name = "Meno \"vesi\" (E1)\n°C"
        let text = try Logic.source(diagram)
        let result = try Logic.compile(text, into: diagram)
        try check(try Logic.source(result) == text, "Canonical text round-trip")
        try check(result.blocks[1].mapping == diagram.blocks[1].mapping && result.blocks[1].id == diagram.blocks[1].id,
                  "Retain I/O, identity and coordinates")
        try check(try result.simulate(step: 0)[result.blocks[4].id] == 48, "Recompiled graph computes same output")
        for bad in ["x = SUB(x, x)", "a = GAIN(b, 1)\nb = OUT(a)", "a = ADD(b, c)",
                    "a = CONST(1)\na = CONST(1)", "a = CONST(nan)", "a = CSV()", "a = OUT()",
                    "a = CONST(1)\nb = LIMIT(a, 2, 1)", "a = CONST(1)\nb = TON(a, 1.5)",
                    "x = EXEC()", "A = CONST(1)", "b = CONST(0) extra", "a = CONST(1,2)"] {
            try mustReject(bad) { _ = try Logic.compile(bad, into: diagram) }
        }
        let missing = "a = CONST(1)\nb = GAIN(unknown, 2)"
        do { _ = try Logic.compile(missing, into: diagram); throw StudioError("Missing validation") }
        catch let failure as Logic.Problem { try check(failure.line == 2, "Error line") }
        let code = """
        a = CONST(4)
        b = CONST(2)
        c = MUL(a, b)
        d = DIV(c, a)
        e = GT(a, b)
        f = MIN(b, a)
        g = MAX(b, a)
        h = NOT(e)
        i = AND(h, e)
        j = OR(h, e)
        k = SEL(i, g, f)
        l = LIMIT(c, 0, 7)
        m = ADD(b, a)
        """
        let numeric = try Logic.compile(code, into: Diagram(name: "Logic"))
        let values = try numeric.simulate(step: 0)
        try check(numeric.blocks.compactMap { values[$0.id] } == [4,2,8,2,1,2,4,0,0,1,2,7,6], "Arithmetic, logic and routing")
        var runtime = try Simulation(numeric)
        try mustReject("division by zero") { _ = try runtime.evaluate(at: 1, overrides: [numeric.blocks[0].id: 0]) }
        let piDiagram = try Logic.compile("e = CONST(2)\np = PI(e, 3, 0.5)", into: Diagram(name: "PI"))
        var pi = try Simulation(piDiagram)
        let output = piDiagram.blocks[1].id
        try check(try pi.evaluate(at: 0, overrides: [:])[output] == 7, "PI initial scan")
        try check(try pi.evaluate(at: 1, overrides: [:])[output] == 8, "PI integral")
        try check(try pi.evaluate(at: 2, overrides: [piDiagram.blocks[0].id: 100])[output] == 100, "PI limiter")
        try check(try pi.evaluate(at: 3, overrides: [:])[output] == 9, "Anti-windup")
        let pump = try Logic.compile(Logic.pump, into: Diagram(name: "Pump"))
        var motor = try Simulation(pump)
        for (i,t) in [13.0, 14, 15, 15, 17, 15, 13].enumerated() {
            let frame = try motor.evaluate(at: i, overrides: [pump.blocks[0].id: t])
            try check(frame[pump.blocks[3].id] == (i == 3 ? 1 : 0), "Timer at t=\(i)")
            try check(frame[pump.blocks[1].id] == ((i == 4 || i == 5) ? 1 : 0), "Hysteresis at t=\(i)")
        }
        let heating = try Logic.compile(Logic.heating, into: Diagram(name: "Heating"))
        try check(heating.diagnostics.isEmpty && heating.blocks.count == 9, "Heating template")
        var broken = heating
        broken.remove(heating.blocks[0].id)
        try check(broken.diagnostics.contains { !$0.warning }, "Pin diagnostics")
        print("Logic compiler, text round trip, clock, timers and PI OK")
    }

    @MainActor
    static func editing(_ root: URL, resources: URL) throws {
        let files = ProjectFiles(root: root.appendingPathComponent("editing"))
        let original = StudioProject.demo()
        try files.save(original)
        let session = StudioSession(files: files, resources: resources)
        try check(!session.dirty && session.projects.count == 1 && session.project == original, "No phantom project on launch")
        session.addBlock(.pi)
        try check(session.dirty && session.canUndo, "Undo state")
        session.step()
        try check(session.checking && session.mode == .idle, "Incomplete diagram must not run")
        session.checking = false
        session.undo()
        try check(session.project == original && !session.dirty && session.canRedo, "Undo to last save")
        session.undo(redo: true)
        try check(session.diagram.blocks.count == 7 && session.dirty, "Redo block")
        session.undo()
        let example = try Logic.compile(Logic.pump, into: Diagram(name: "Pump"))
        try session.install(example, asNew: true)
        try check(session.diagram == example, "Insert new application")
        session.overrides[example.blocks[0].id] = 12
        session.step()
        try check(session.samples[example.blocks[0].id]?.last?.value == 12, "Preset applies to initial scan")
        try check(session.mode == .paused && session.tick == 1 && !session.canUndo, "Paused initial scan")
        session.overrides[example.blocks[0].id] = 18
        session.step()
        try check(session.samples[example.blocks[1].id]?.last?.value == 1 && session.tick == 2, "Override input")
        session.stop()
        try check(session.overrides.isEmpty, "Release test values")
        session.undo()
        try check(session.project == original && session.samples.isEmpty, "Undo across apps clears stale samples")
        session.undo(redo: true)
        try session.save()
        try check(try files.load(session.revisions[0].id) == session.project, "Program persistence")
        let catalog = try CatalogPoint.load(resources)
        try check(catalog.count >= 42 && Set(catalog.map(\.id)).count == catalog.count, "Valid offline point library")
        let search = CatalogPoint(profile: "Test", name: "Lämpötila", key: "sensor", group: "Supply", unit: "°C", mapping: catalog[0].mapping)
        try check(search.matches(["lämpö", "supply", "°C"]) && !search.matches(["supply", "boiler"]), "Point search across columns")
        let c203 = catalog.filter { $0.profile == "C203 · 1.5.4" } // only in builds made with the C203 map
        if !c203.isEmpty {
            let row = c203.first { $0.mapping.address == 202 }
            try check(row?.mapping.format == "i32" && row?.mapping.divisor == 10, "C203 version 1.5.4 point")
            session.appendBlock(row!.block())
            try check(session.block?.profile == row?.profile, "Profile identity")
            session.duplicate(session.block!)
            try check(session.block?.mapping == nil && session.block?.profile == nil, "Do not duplicate I/O mapping")
        }
        try session.switchProject(.demo(), saved: false)
        try check(!session.canUndo && !session.canRedo && session.overrides.isEmpty, "Project boundary")
        print("Step, override, undo, redo, startup, version storage and \(catalog.count) catalog entries OK")
    }

    static func versions(_ root: URL) throws {
        let files = ProjectFiles(root: root.appendingPathComponent("versions"))
        var p = StudioProject.demo()
        let old = p
        let first = try files.save(p)
        p.diagrams[0].blocks[0].parameter = 38.5
        p.diagrams[0].blocks[1].mapping = Mapping()
        let changes = ProjectFiles.compare(old, p)
        try check(changes.count == 2, "Diff parameter and mapping")
        let backup = try files.encode(p)
        try check(try JSONDecoder().decode(StudioProject.self, from: backup) == p, "Backup round trip")
        let restored = try files.restore(first, current: p)
        let revisions = try files.revisions(p.id)
        try check(restored == old && revisions.count == 3, "Restoration adds two revisions")
        try check(try files.load(revisions[1].id) == p, "Preserved unsaved work")
        try check(try files.load(files.projects()[0].id) == old, "Latest is restored")
        try mustReject("foreign revision") { _ = try files.restore(first, current: .demo()) }
        var copy = p
        copy.schema = 999
        try mustReject("unknown schema") { _ = try files.save(copy) }
        try check(try files.revisions(p.id).count == 3, "Invalid revision not stored")
        print("Snapshot, diff, restore and recovery OK")
    }

    static func launch(_ root: URL) throws {
        let prefix = root.appendingPathComponent("Wine spaces & å")
        let folder = prefix.appendingPathComponent("drive_c/Program Files (x86)/Ouman/Ouflex Tool")
        let fm = FileManager.default
        try fm.createDirectory(at: folder, withIntermediateDirectories: true)
        let manager = folder.appendingPathComponent("ProjectManager.exe")
        try Data("MZ".utf8).write(to: manager)
        try check(!WineTool.validManager(manager.path, prefix: prefix.path), "Incomplete installation")
        for f in ["ApplicationBuilder.exe", "OuFlexDevice.dll", "ProjectManager.exe.config"] {
            try Data().write(to: folder.appendingPathComponent(f))
        }
        let wine = root.appendingPathComponent("wine")
        let script = """
        #!/bin/sh
        if test "$1" = start; then
            test "$#" -eq 3 && test "$2" = /unix && test -f "$3" || exit 7
            exit 0
        fi
        test "$#" -eq 1 || exit 4
        test "$1" -ef "./ProjectManager.exe" || exit 5
        test -d "$WINEPREFIX/drive_c" || exit 6
        """
        try Data(script.utf8).write(to: wine)
        try fm.setAttributes([.posixPermissions: 0o700], ofItemAtPath: wine.path)
        let tool = WineTool.detect(prefix: prefix.path, wine: wine.path)
        try check(tool.manager == manager.path, "Detected correct executable")
        let task = try tool.launch()
        task.waitUntilExit()
        try check(task.terminationStatus == 0, "Wine prefix, argument list and working directory")
        try check(!WineTool.validManager(manager.path, prefix: root.path), "Reject foreign prefix")
        let project = root.appendingPathComponent("User project.flprj")
        try Data().write(to: project)
        let association = try tool.launch(project: project)
        association.waitUntilExit()
        try check(association.terminationStatus == 0, "Wine document launch")
        try mustReject("wrong extension") { _ = try tool.launch(project: manager) }
        print("Launcher contract with a local stub OK")
    }

    @MainActor
    static func integration(_ root: URL, resources: URL) async throws {
        let files = ProjectFiles(root: root.appendingPathComponent("session"))
        let session = StudioSession(files: files, resources: resources)
        let csv = """
        application,period_ms,block,port,type,object,property,index,name
        A,200,Sensor,Out,1,100,85,0,T
        A,200,PID,In,0,100,85,0,
        B,200,Sensor,Out,1,100,85,0,T
        B,200,Sensor,NC,0,0,0,0,
        """
        let pins = try await session.worker.run(StudioRequest(operation: "connections", data: Data(csv.utf8)), as: [Pin].self)
        let imported = try StudioProject.imported(pins, name: "CSV")
        try check(imported.diagrams.count == 2 && imported.diagrams[0].sharedReferences.count == 1, "CSV grouping")
        try check(imported.diagrams[1].sharedReferences.isEmpty, "Unconnected zero references")
        try check(try imported.diagrams[0].simulate(step: 1).isEmpty, "No invented CSV logic")
        var record = Data(repeating: 0, count: 272)
        var object = UInt32(38600714).littleEndian
        withUnsafeBytes(of: &object) { record.replaceSubrange(8..<12, with: $0) }
        record[25] = 65
        let messages = try await session.worker.run(StudioRequest(operation: "messages", data: record), as: [MessageSlot].self)
        try check(messages.first?.text == "A", "EK1 import")
        let port = Int(CommandLine.arguments[2])!
        session.host = "127.0.0.1"
        session.port = port
        session.project.diagrams[0].blocks[1].mapping = Mapping(function: 3, address: 2, format: "i16", divisor: 10)
        let id = session.diagram.blocks[1].id
        session.start(.live)
        for _ in 0..<80 where session.latest == nil {
            try await Task.sleep(nanoseconds: 50_000_000)
        }
        try check(session.samples[id]?.last?.value == -12.3, "Live Swift → bundled Python → loopback")
        session.stop()
        session.start(.simulation)
        try await Task.sleep(nanoseconds: 150_000_000)
        try check(session.samples[id]?.last?.value == 34 && session.samples[id]?.count == 1, "Isolated simulator")
        let alarm = session.diagram.blocks[5].id
        for bit in [1.0, 1, 0] { try session.ingest([alarm: bit], metadata: [:], errors: [:]) }
        try check(try files.events(session.project.id).count == 2, "Persistent alarm state transitions")
        session.stop()
        try session.switchProject(imported, saved: false)
        try check(session.samples.isEmpty && session.events.isEmpty && session.host.isEmpty, "No cross-project state")
        print("Bundled Python, real loopback transport and isolated session state OK")
    }
}

extension Mapping {
    func with(divisor: Double) -> Mapping {
        var copy = self
        copy.divisor = divisor
        return copy
    }
}
