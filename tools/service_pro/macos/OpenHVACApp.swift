import AppKit
import OSLog
import SwiftUI
import WebKit
import UserNotifications

@MainActor
final class LocalService: ObservableObject {
    @Published private(set) var url: URL?
    @Published private(set) var failure: String?
    @Published private(set) var stopping = false
    private var child: Process?
    private var control: FileHandle?
    private var output: FileHandle?
    private var startupOutput = Data()
    private var onStop: (() -> Void)?
    private let logger = Logger(subsystem: "org.openhvac.servicepro", category: "Python")

    func start() {
        guard child == nil, !stopping, let resources = Bundle.main.resourceURL else { return }
        failure = nil
        startupOutput.removeAll()
        let process = Process()
        let input = Pipe()
        let messages = Pipe()
        let runtime = resources.appendingPathComponent("Python")
        let app = resources.appendingPathComponent("Service")
        process.executableURL = runtime.appendingPathComponent("bin/python3.12")
        // Isolated mode ignores Python configuration inherited from the shell.
        process.arguments = ["-I", "-B", app.appendingPathComponent("launch.py").path,
                             "--no-browser", "--watch-parent"]
        process.currentDirectoryURL = app
        var environment = ProcessInfo.processInfo.environment
        environment["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
        environment["PYTHONHOME"] = nil
        environment["PYTHONPATH"] = nil
        process.environment = environment
        process.standardInput = input
        process.standardOutput = messages
        process.standardError = messages
        messages.fileHandleForReading.readabilityHandler = { [weak self] handle in
            let bytes = handle.availableData
            if bytes.isEmpty {
                handle.readabilityHandler = nil
                return
            }
            DispatchQueue.main.async {
                guard let self, self.child === process else { return }
                self.receive(bytes)
            }
        }
        process.terminationHandler = { [weak self] result in
            let status = result.terminationStatus
            DispatchQueue.main.async { self?.exited(process, status: status) }
        }
        do {
            try process.run()
            child = process
            control = input.fileHandleForWriting
            output = messages.fileHandleForReading
        } catch {
            messages.fileHandleForReading.readabilityHandler = nil
            try? input.fileHandleForWriting.close()
            failure = "The local service did not start. \(error.localizedDescription)"
        }
    }

    private func receive(_ bytes: Data) {
        logger.debug("\(String(decoding: bytes, as: UTF8.self), privacy: .private)")
        guard url == nil, !stopping else { return }
        startupOutput.append(bytes)
        let prefix = "Open HVAC Service Pro: "
        while let end = startupOutput.firstIndex(of: 10) {
            let line = String(decoding: startupOutput[..<end], as: UTF8.self)
            startupOutput.removeSubrange(...end)
            guard line.hasPrefix(prefix),
                  let address = URL(string: String(line.dropFirst(prefix.count))),
                  address.scheme == "http", address.host == "127.0.0.1",
                  address.port != nil, address.path == "/" else { continue }
            url = address
            startupOutput.removeAll()
            return
        }
        if startupOutput.count > 16_384 { startupOutput.removeAll() }
    }

    private func exited(_ process: Process, status: Int32) {
        guard child === process else { return }
        output?.readabilityHandler = nil
        output = nil
        try? control?.close()
        control = nil
        child = nil
        url = nil
        if let completion = onStop {
            onStop = nil
            completion()
        } else {
            failure = "The local service stopped (status \(status))."
        }
    }

    func stop(completion: @escaping () -> Void) -> NSApplication.TerminateReply {
        guard child != nil else { return .terminateNow }
        if !stopping {
            stopping = true
            onStop = completion
            // EOF also stops Python if the Swift process exits unexpectedly.
            try? control?.close()
            control = nil
        }
        return .terminateLater
    }
}

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate {
    let service = LocalService()

    let studio = StudioSession()
    let design = DesignSession()

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if let failure = design.draftError {
            let alert = NSAlert()
            alert.messageText = "The recovery draft could not be saved."
            alert.informativeText = "Use Save as… before quitting to keep your design. " + failure
            alert.addButton(withTitle: "Keep editing")
            alert.addButton(withTitle: "Quit anyway")
            if alert.runModal() != .alertSecondButtonReturn { return .terminateCancel }
        }
        if studio.coding, studio.pendingSource != nil {
            let alert = NSAlert()
            alert.messageText = "The program has text changes that are not applied."
            alert.informativeText = "Return to the editor and update the diagram, or export the program to a text file before quitting."
            alert.addButton(withTitle: "Return to editor")
            alert.addButton(withTitle: "Discard text changes and quit")
            if alert.runModal() != .alertSecondButtonReturn { return .terminateCancel }
        }
        studio.stop()
        if studio.dirty {
            do { try studio.save() }
            catch {
                let alert = NSAlert(error: error)
                alert.addButton(withTitle: "Keep editing")
                alert.addButton(withTitle: "Quit without saving")
                if alert.runModal() != .alertSecondButtonReturn { return .terminateCancel }
            }
        }
        return service.stop { sender.reply(toApplicationShouldTerminate: true) }
    }
}

@main
struct OpenHVACApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate

    var body: some Scene {
        Window("OpenHVAC Service Pro · Ouflex Engineering Studio", id: "studio") {
            StudioView(studio: delegate.studio, design: delegate.design) {
                LocalDashboard(service: delegate.service, eh203: true)
                    .onAppear { delegate.service.start() }
            }
                .frame(minWidth: 1050, minHeight: 660)
        }
        .defaultSize(width: 1280, height: 815)
        .restorationBehavior(.disabled)
        Window("OpenHVAC Service Pro", id: "service") {
            ServiceWindow(service: delegate.service)
                .frame(minWidth: 960, minHeight: 620)
                .onAppear { delegate.service.start() }
        }
        .defaultSize(width: 1220, height: 850)
        .defaultLaunchBehavior(.suppressed)
        .restorationBehavior(.disabled)
    }
}

struct ServiceWindow: View {
    @ObservedObject var service: LocalService
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Spacer()
                Button("Ouflex Engineering Studio") { openWindow(id: "studio") }
                    .keyboardShortcut("1", modifiers: [.command, .option])
            }.padding(8)
            Divider()
            LocalDashboard(service: service, eh203: false)
        }
    }
}

struct LocalDashboard: View {
    @ObservedObject var service: LocalService
    let eh203: Bool

    @ViewBuilder var body: some View {
        if service.stopping {
            ProgressView("Ending the local service session…")
        } else if let url = service.url {
            ServiceWebView(url: eh203 ? url.appendingPathComponent("eh203") : url).id(url)
        } else if let failure = service.failure {
            VStack(spacing: 16) {
                Text(failure)
                Button("Restart service", action: service.start)
            }
        } else {
            ProgressView("Starting the local service…")
        }
    }
}

struct ServiceWebView: NSViewRepresentable {
    let url: URL

    func makeCoordinator() -> Coordinator { Coordinator(origin: url) }

    func makeNSView(context: Context) -> WKWebView {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        for name in ["printService", "fullScreen", "detachTrend", "notifyAlarm"] {
            config.userContentController.add(context.coordinator, name: name)
        }
        let web = WKWebView(frame: .zero, configuration: config)
        context.coordinator.web = web
        web.navigationDelegate = context.coordinator
        web.uiDelegate = context.coordinator
        web.load(URLRequest(url: url))
        return web
    }

    func updateNSView(_ web: WKWebView, context: Context) {}

    final class Coordinator: NSObject, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate, WKScriptMessageHandler {
        weak var web: WKWebView?
        private var trendWindow: NSWindow?
        let origin: URL
        private var destinations: [ObjectIdentifier: (folder: URL, file: URL)] = [:]

        init(origin: URL) { self.origin = origin }

        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                     decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            let target = action.request.url
            let isLocal = target?.scheme == origin.scheme && target?.host == origin.host
                && target?.port == origin.port
            let localRoot = URL(string: "/", relativeTo: origin)?.absoluteURL.absoluteString
            let isBlob = localRoot.map { target?.absoluteString.hasPrefix("blob:" + $0) == true } ?? false
            let isLocalDownload = action.shouldPerformDownload && (isLocal || isBlob)
            let sources = ["ouman.fi", "github.com", "www.thermia.fi", "www.geotherma.be",
                           "www.tcmadmin.thermia.se", "www.nibe.eu"]
            if action.navigationType == .linkActivated, let target,
               target.scheme == "https", sources.contains(target.host ?? "") {
                NSWorkspace.shared.open(target)
                decisionHandler(.cancel)
            } else if isLocalDownload {
                decisionHandler(.download)
            } else {
                let isConsole = action.targetFrame?.isMainFrame == false && target?.path == "/eh203"
                decisionHandler(isLocal && (action.targetFrame?.isMainFrame == true || isConsole) ? .allow : .cancel)
            }
        }

        func userContentController(_ userContentController: WKUserContentController,
                                   didReceive message: WKScriptMessage) {
            guard message.frameInfo.isMainFrame, let web, let window = web.window else { return }
            if message.name == "notifyAlarm", let info = message.body as? [String: Any] {
                let center = UNUserNotificationCenter.current()
                if info["request"] as? Bool == true {
                    center.requestAuthorization(options: [.alert, .sound]) { _, _ in }
                } else if let id = info["id"] as? String, let title = info["title"] as? String {
                    let content = UNMutableNotificationContent()
                    content.title = "OpenHVAC · " + String(title.prefix(100))
                    content.sound = .default
                    center.add(UNNotificationRequest(identifier: "openhvac-alarm-" + id,
                                                     content: content, trigger: nil)) { _ in }
                }
                return
            }
            if message.name == "fullScreen" {
                window.toggleFullScreen(nil)
                return
            }
            if message.name == "detachTrend" {
                if let trendWindow {
                    trendWindow.makeKeyAndOrderFront(nil)
                    return
                }
                var address = URLComponents(url: origin, resolvingAgainstBaseURL: false)
                address?.fragment = "trend"
                guard let url = address?.url else { return }
                let detached = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1280, height: 820),
                                        styleMask: [.titled, .closable, .resizable, .miniaturizable],
                                        backing: .buffered, defer: false)
                detached.isReleasedWhenClosed = false
                detached.title = "OpenHVAC · Trend Analyzer"
                detached.contentView = NSHostingView(rootView: ServiceWebView(url: url))
                detached.center()
                trendWindow = detached
                detached.makeKeyAndOrderFront(nil)
                return
            }
            guard message.name == "printService" else { return }
            let info = NSPrintInfo.shared.copy() as! NSPrintInfo
            info.orientation = .landscape
            web.printOperation(with: info).runModal(for: window, delegate: nil,
                                                    didRun: nil, contextInfo: nil)
        }

        func webView(_ webView: WKWebView, navigationAction: WKNavigationAction,
                     didBecome download: WKDownload) {
            download.delegate = self
        }

        func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                     initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
            guard let window = webView.window else { completionHandler(false); return }
            let alert = NSAlert()
            alert.messageText = message
            alert.addButton(withTitle: "Continue")
            alert.addButton(withTitle: "Cancel")
            alert.beginSheetModal(for: window) { completionHandler($0 == .alertFirstButtonReturn) }
        }

        // Without these two, WebKit ignores alert() and answers every prompt() with Cancel.
        func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                     initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
            guard let window = webView.window else { completionHandler(); return }
            let alert = NSAlert()
            alert.messageText = "OpenHVAC Service Pro"
            alert.informativeText = message
            alert.beginSheetModal(for: window) { _ in completionHandler() }
        }

        func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String,
                     defaultText: String?, initiatedByFrame frame: WKFrameInfo,
                     completionHandler: @escaping (String?) -> Void) {
            guard let window = webView.window else { completionHandler(nil); return }
            let field = NSTextField(string: defaultText ?? "")
            field.frame = NSRect(x: 0, y: 0, width: 280, height: 24)
            let alert = NSAlert()
            alert.messageText = prompt
            alert.accessoryView = field
            alert.addButton(withTitle: "Continue")
            alert.addButton(withTitle: "Cancel")
            alert.window.initialFirstResponder = field
            alert.beginSheetModal(for: window) {
                completionHandler($0 == .alertFirstButtonReturn ? field.stringValue : nil)
            }
        }

        func download(_ download: WKDownload, decideDestinationUsing response: URLResponse,
                      suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
            let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            do {
                try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
                let filename = URL(fileURLWithPath: suggestedFilename).lastPathComponent
                let file = folder.appendingPathComponent(filename.isEmpty ? "openhvac-export" : filename)
                destinations[ObjectIdentifier(download)] = (folder, file)
                completionHandler(file)
            } catch {
                completionHandler(nil)
                NSApp.presentError(error)
            }
        }

        func downloadDidFinish(_ download: WKDownload) {
            guard let destination = destinations.removeValue(forKey: ObjectIdentifier(download)) else { return }
            let save = NSSavePanel()
            save.nameFieldStringValue = destination.file.lastPathComponent
            save.begin { result in
                defer { try? FileManager.default.removeItem(at: destination.folder) }
                guard result == .OK, let url = save.url else { return }
                do {
                    try Data(contentsOf: destination.file, options: .mappedIfSafe).write(to: url, options: .atomic)
                } catch {
                    NSApp.presentError(error)
                }
            }
        }

        func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
            if let destination = destinations.removeValue(forKey: ObjectIdentifier(download)) {
                try? FileManager.default.removeItem(at: destination.folder)
            }
            NSApp.presentError(error)
        }
    }
}
