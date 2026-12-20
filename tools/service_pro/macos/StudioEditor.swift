import SwiftUI
import AppKit

// NSTextView supplies native find, selection, scrolling, clipboard and document undo.
struct SourceEditor: NSViewRepresentable {
    @Binding var source: String
    @Binding var line: Int
    var jump: Int
    var target: Int

    final class Coordinator: NSObject, NSTextViewDelegate {
        var parent: SourceEditor
        var lastJump = 0
        init(_ parent: SourceEditor) { self.parent = parent }

        func textDidChange(_ notification: Notification) {
            guard let editor = notification.object as? NSTextView else { return }
            parent.source = editor.string
            highlight(editor)
        }

        func textViewDidChangeSelection(_ notification: Notification) {
            guard let editor = notification.object as? NSTextView else { return }
            let cursor = editor.selectedRange().location
            guard cursor <= editor.string.utf16.count else { return }
            let n = (editor.string as NSString).substring(to: cursor).reduce(1) { $1.isNewline ? $0 + 1 : $0 }
            DispatchQueue.main.async { [weak self] in self?.parent.line = n }
        }

        func highlight(_ editor: NSTextView) {
            guard let layout = editor.layoutManager else { return }
            let text = editor.string
            let all = NSRange(location: 0, length: text.utf16.count)
            layout.removeTemporaryAttribute(.foregroundColor, forCharacterRange: all)
            guard all.length < 150_000 else { return }
            let colors: [(String, NSColor)] = [
                (#"(?m)^[ \t]*[a-z][a-z0-9_]*"#, .systemTeal),
                (#"\b[A-Za-z]+(?=\()"#, .systemIndigo),
                (#"-?\b[0-9]+(?:\.[0-9]+)?"#, .systemOrange),
                (#"\[.*\]"#, .secondaryLabelColor)
            ]
            for (pattern, color) in colors {
                let regex = try? NSRegularExpression(pattern: pattern)
                regex?.enumerateMatches(in: text, range: all) { match, _, _ in
                    if let match { layout.addTemporaryAttribute(.foregroundColor, value: color, forCharacterRange: match.range) }
                }
            }
        }
    }

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    func makeNSView(context: Context) -> NSScrollView {
        let scroll = NSTextView.scrollableTextView()
        let editor = scroll.documentView as! NSTextView
        editor.isRichText = false
        editor.allowsUndo = true
        editor.isAutomaticQuoteSubstitutionEnabled = false
        editor.isAutomaticDashSubstitutionEnabled = false
        editor.isAutomaticTextReplacementEnabled = false
        editor.isAutomaticSpellingCorrectionEnabled = false
        editor.isContinuousSpellCheckingEnabled = false
        editor.usesFindBar = true
        editor.font = .monospacedSystemFont(ofSize: 14, weight: .regular)
        editor.textContainerInset = NSSize(width: 14, height: 15)
        editor.isHorizontallyResizable = true
        editor.maxSize = NSSize(width: CGFloat.greatestFiniteMagnitude, height: CGFloat.greatestFiniteMagnitude)
        editor.textContainer?.widthTracksTextView = false
        editor.textContainer?.containerSize = editor.maxSize
        scroll.hasHorizontalScroller = true
        editor.string = source
        editor.delegate = context.coordinator
        context.coordinator.highlight(editor)
        return scroll
    }

    func updateNSView(_ scroll: NSScrollView, context: Context) {
        guard let editor = scroll.documentView as? NSTextView else { return }
        context.coordinator.parent = self
        if editor.string != source {
            let all = NSRange(location: 0, length: editor.string.utf16.count)
            if editor.shouldChangeText(in: all, replacementString: source) {
                editor.replaceCharacters(in: all, with: source)
                context.coordinator.highlight(editor)
            }
        }
        if jump != context.coordinator.lastJump {
            context.coordinator.lastJump = jump
            let text = source as NSString
            var start = 0
            for _ in 1..<max(1, target) where start < text.length {
                start = NSMaxRange(text.lineRange(for: NSRange(location: start, length: 0)))
            }
            let range = text.lineRange(for: NSRange(location: start, length: 0))
            editor.window?.makeFirstResponder(editor)
            editor.setSelectedRange(range)
            editor.scrollRangeToVisible(range)
        }
    }
}

struct StudioCode: View {
    @ObservedObject var studio: StudioSession
    @State private var draft = ""
    @State private var original = ""
    @State private var line = 1
    @State private var jump = 0
    @State private var focusLine = 0
    @State private var result: Diagram?
    @State private var issue = ""
    @State private var confirming = false
    @State private var discard = false
    @State private var details = ""
    @State private var filter = ""

    private func check() {
        result = nil
        focusLine = 0
        do {
            let next = try Logic.compile(draft, into: studio.diagram)
            var project = studio.project
            project.diagrams[studio.diagramIndex] = next
            _ = try project.validated()
            result = next
            issue = ""
        } catch {
            focusLine = (error as? Logic.Problem)?.line ?? 0
            issue = error.localizedDescription
        }
    }

    private func review() {
        check()
        guard let result else { return }
        let current = studio.diagram
        let ids = Set(result.blocks.map(\.id))
        let removed = current.blocks.filter { !ids.contains($0.id) }
        let added = result.blocks.count - current.blocks.count + removed.count
        let mapped = removed.filter { $0.mapping != nil || !$0.pins.isEmpty }.count
        details = "Lisäykset \(added)  ·  Poistot \(removed.count)  ·  Poistuvat I/O- tai CSV-sidonnat \(mapped)"
        if !removed.isEmpty { details += "\nPoistetaan " + removed.prefix(6).map(\.name).joined(separator: ", ") }
        if added > 0 { details += "\nLohkot järjestetään kytkentöjen mukaan." }
        details += "\nVoit kumota muutoksen kaaviossa."
        confirming = true
    }

    private func file(load: Bool) {
        do {
            if load {
                let panel = NSOpenPanel()
                panel.allowsMultipleSelection = false
                guard panel.runModal() == .OK, let url = panel.url else { return }
                let data = try studio.files.read(url, maxBytes: 1024*1024)
                guard let text = String(data: data, encoding: .utf8) else { throw StudioError("Valitse UTF-8-tekstitiedosto.") }
                draft = text
            } else {
                let panel = NSSavePanel()
                panel.nameFieldStringValue = "ohjelma.ohlogic"
                guard panel.runModal() == .OK, let url = panel.url else { return }
                try draft.write(to: url, atomically: true, encoding: .utf8)
            }
        } catch { issue = error.localizedDescription }
    }

    private var reference: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Lohkokirjasto").font(.headline)
            TextField("Hae toimintoa", text: $filter).textFieldStyle(.roundedBorder)
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    ForEach(BlockType.groups, id: \.0) { group, kinds in
                        let visible = kinds.filter { filter.isEmpty || ($0.code + $0.rawValue).localizedCaseInsensitiveContains(filter) }
                        if !visible.isEmpty {
                            Text(group.uppercased()).font(.caption.bold()).foregroundStyle(.secondary)
                            ForEach(visible, id: \.self) { kind in
                                Button {
                                    let args = Array(repeating: "?", count: kind.inputs.count)
                                    let numbers = ["1", kind == .pi ? "0.1" : "100"].prefix(kind.parameters.count)
                                    let count = draft.split(whereSeparator: \.isNewline).count + 1
                                    if !draft.isEmpty && !draft.hasSuffix("\n") { draft += "\n" }
                                    draft += "b\(count) = \(kind.code)(\((args + numbers).joined(separator: ", ")))"
                                } label: {
                                    VStack(alignment: .leading, spacing: 4) {
                                        HStack {
                                            Text(kind.code).font(.body.monospaced().bold()).foregroundStyle(kind.tint)
                                            Text(kind.rawValue)
                                            Spacer()
                                            Image(systemName: "plus.circle").foregroundStyle(.secondary)
                                        }
                                        Text((kind.inputs + kind.parameters).joined(separator: ", "))
                                            .font(.caption).foregroundStyle(.secondary)
                                    }.contentShape(Rectangle())
                                }.buttonStyle(.plain).help(kind.hint)
                            }
                            Divider()
                        }
                    }
                }
            }
        }.padding(15).frame(width: 240).background(.bar)
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                Label("Ohjelma", systemImage: "chevron.left.forwardslash.chevron.right").font(.title2.bold())
                Text(studio.diagram.name).foregroundStyle(.secondary).lineLimit(1)
                Spacer()
                Button("Avaa…") { file(load: true) }
                Button("Vie teksti…") { file(load: false) }.keyboardShortcut("s")
            }.padding(16)
            Divider()
            HStack(spacing: 0) {
                VStack(alignment: .leading, spacing: 0) {
                    HStack {
                        Text("tunnus = LOHKO(tulot, arvot)  [\"Nimi\",\"yksikkö\"]").font(.callout.monospaced())
                        Spacer()
                        Text("Rivi \(line)").monospacedDigit().foregroundStyle(.secondary)
                    }.padding(12)
                    Divider()
                    SourceEditor(source: $draft, line: $line, jump: jump, target: focusLine)
                    Divider()
                    HStack {
                        if !issue.isEmpty {
                            Image(systemName: "exclamationmark.triangle.fill").foregroundStyle(.orange)
                            Text(issue).lineLimit(3).textSelection(.enabled)
                            Spacer()
                            if focusLine > 0 { Button("Näytä rivi") { jump += 1 } }
                        } else if let result {
                            Label("Tarkistettu · \(result.blocks.count) lohkoa", systemImage: "checkmark.circle.fill").foregroundStyle(.green)
                            Spacer()
                            Text("Paikallinen simulaatio").foregroundStyle(.secondary)
                        } else { ProgressView().controlSize(.small) }
                    }.padding(12).frame(minHeight: 52)
                    Divider()
                    Text("Käytä desimaalipistettä. Korvaa ? lähtölohkon tunnuksella. Tunnuksen vaihto luo uuden lohkon. Tekstivienti sisältää vain logiikan, nimet ja yksiköt. Käytä koko projektille .ohstudio-varmuuskopiota.")
                        .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true).padding(12)
                }
                Divider()
                reference
            }
            Divider()
            HStack {
                Button("Peruuta") { if draft != original { discard = true } else { studio.coding = false } }
                    .keyboardShortcut(.cancelAction)
                Spacer()
                Button("Tarkista") { check() }.keyboardShortcut("b")
                Button("Päivitä kaavio…") { review() }.keyboardShortcut(.return, modifiers: .command)
                    .buttonStyle(.borderedProminent).disabled(result == nil || draft == original)
            }.padding(15)
        }.frame(minWidth: 880, idealWidth: 1020, minHeight: 540, idealHeight: 645)
            .onAppear {
                do { original = try Logic.source(studio.diagram); draft = original }
                catch { issue = error.localizedDescription }
            }
            .onChange(of: draft) { _, value in studio.pendingSource = value == original ? nil : value }
            .onDisappear { studio.pendingSource = nil }
            .task(id: draft) {
                result = nil
                do { try await Task.sleep(for: .milliseconds(160)) } catch { return }
                check()
            }
            .interactiveDismissDisabled()
            .alert("Päivitetäänkö kaavio?", isPresented: $confirming) {
                Button("Peruuta", role: .cancel) {}
                Button("Päivitä") {
                    do {
                        if let result { try studio.install(result, asNew: false); studio.coding = false }
                    } catch { issue = error.localizedDescription }
                }
            } message: { Text(details) }
            .alert("Hylätäänkö tekstimuutokset?", isPresented: $discard) {
                Button("Jatka muokkausta", role: .cancel) {}
                Button("Hylkää", role: .destructive) { studio.coding = false }
            }
    }
}
