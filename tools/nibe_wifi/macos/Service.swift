import AppKit
import UniformTypeIdentifiers
import WebKit

@main @MainActor
final class Service: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKScriptMessageHandler {
    private let child = Process()
    private let input = Pipe()
    private let output = Pipe()
    private var window: NSWindow!
    private var browser: WKWebView!
    private var port: Int?
    private var stopping = false

    static func main() {
        let app = NSApplication.shared
        let service = Service()
        app.delegate = service
        app.setActivationPolicy(.regular)
        withExtendedLifetime(service) { app.run() }
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let menu = NSMenu()
        let appMenu = NSMenu()
        menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = appMenu
        appMenu.addItem(withTitle: "Lopeta NIBE Service Pro", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let edit = NSMenu(title: "Muokkaa")
        menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = edit
        for (title, action, key) in [("Leikkaa", "cut:", "x"), ("Kopioi", "copy:", "c"),
                                     ("Sijoita", "paste:", "v"), ("Valitse kaikki", "selectAll:", "a")] {
            edit.addItem(withTitle: title, action: Selector(action), keyEquivalent: key)
        }
        let view = NSMenu(title: "Näytä")
        menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = view
        for (title, key, step) in [("Suurenna", "+", 1), ("Pienennä", "-", -1), ("Todellinen koko", "0", 0)] {
            let item = view.addItem(withTitle: title, action: #selector(zoom(_:)), keyEquivalent: key)
            item.target = self
            item.tag = step
        }
        let windowMenu = NSMenu(title: "Ikkuna")
        menu.addItem(withTitle: "", action: nil, keyEquivalent: "").submenu = windowMenu
        windowMenu.addItem(withTitle: "Sulje", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        NSApp.mainMenu = menu

        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.userContentController.add(self, name: "saveCSV")
        browser = WKWebView(frame: .zero, configuration: config)
        browser.navigationDelegate = self
        let screen = NSScreen.main?.visibleFrame.size ?? NSSize(width: 1280, height: 900)
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: min(1320, screen.width - 40),
                                             height: min(880, screen.height - 70)),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "NIBE Service Pro"
        window.contentMinSize = NSSize(width: 760, height: 540)
        window.isReleasedWhenClosed = false
        window.contentView = browser
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        startService()
    }

    @objc private func zoom(_ item: NSMenuItem) {
        let next = browser.pageZoom + CGFloat(item.tag) / 10
        browser.pageZoom = item.tag == 0 ? 1 : min(1.6, max(0.8, next))
    }

    private func startService() {
        guard let script = Bundle.main.url(forResource: "server", withExtension: "py", subdirectory: "service") else {
            return fail("Palvelun tiedostoja puuttuu. Asenna sovellus uudelleen.")
        }
        child.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        child.arguments = ["-B", "-u", script.path, "--app"]
        child.currentDirectoryURL = script.deletingLastPathComponent()
        child.environment = ["HOME": NSHomeDirectory(), "PATH": "/usr/bin:/bin", "PYTHONNOUSERSITE": "1"]
        child.standardInput = input
        child.standardOutput = output
        child.terminationHandler = { [weak self] _ in
            DispatchQueue.main.async { self?.fail("Paikallinen palvelu pysähtyi. Tarkista Macin Python 3 -asennus.") }
        }
        do { try child.run() } catch { return fail(error.localizedDescription) }

        let reader = output.fileHandleForReading
        DispatchQueue.global().async { [weak self] in
            // The first line is a secret launch URL. Do not copy it to a log or to the clipboard.
            var data = Data()
            while data.count <= 512 {
                let part = reader.availableData
                if part.isEmpty { return }
                data.append(part)
                if data.contains(10) { break }
            }
            let line = String(decoding: data.prefix(while: { $0 != 10 }), as: UTF8.self)
            DispatchQueue.main.async { self?.load(line) }
            while !reader.availableData.isEmpty {}  // Keep the child from blocking on stdout.
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 15) { [weak self] in
            if self?.port == nil { self?.fail("Paikallinen palvelu ei käynnistynyt ajoissa.") }
        }
    }

    private func load(_ line: String) {
        guard !stopping else { return }
        guard line.range(of: #"^http://127\.0\.0\.1:[0-9]{1,5}/#[A-Za-z0-9_-]+$"#, options: .regularExpression) != nil,
              let url = URL(string: line), let port = url.port, (1024...65535).contains(port) else {
            return fail("Paikallisen palvelun osoite ei kelpaa.")
        }
        self.port = port
        browser.load(URLRequest(url: url))
    }

    private func isLocal(_ url: URL?) -> Bool {
        guard let url, let port else { return false }
        return url.scheme == "http" && url.host == "127.0.0.1" && url.port == port &&
               url.user == nil && url.password == nil
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        decisionHandler(action.targetFrame?.isMainFrame == true && isLocal(action.request.url) ? .allow : .cancel)
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        if (error as NSError).code != NSURLErrorCancelled { fail("Paikallisen palvelun avaaminen epäonnistui.") }
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        fail("Näkymä sulkeutui odottamatta. Aloita uusi istunto avaamalla sovellus uudelleen.")
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.name == "saveCSV", message.frameInfo.isMainFrame,
              isLocal(message.frameInfo.request.url), let text = message.body as? String else { return }
        let panel = NSSavePanel()
        panel.allowedContentTypes = [.commaSeparatedText]
        panel.nameFieldStringValue = "nibe-registers.csv"
        panel.beginSheetModal(for: window) { response in
            guard response == .OK, let url = panel.url else { return }
            do { try text.write(to: url, atomically: true, encoding: .utf8) }
            catch { NSAlert(error: error).runModal() }
        }
    }

    private func fail(_ message: String) {
        guard !stopping else { return }
        stopping = true
        let alert = NSAlert()
        alert.messageText = "NIBE Service Pro"
        alert.informativeText = message
        alert.runModal()
        NSApp.terminate(nil)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) {
        stopping = true
        // EOF asks the server to finish the current readback and journal before it exits.
        input.fileHandleForWriting.closeFile()
        if port == nil && child.isRunning { child.terminate() }
    }
}
