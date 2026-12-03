import Cocoa

final class DropView: NSView {
    var accept: ((URL) -> Void)?
    override func draggingEntered(_ sender: NSDraggingInfo) -> NSDragOperation { .copy }
    override func performDragOperation(_ sender: NSDraggingInfo) -> Bool {
        guard let urls = sender.draggingPasteboard.readObjects(forClasses: [NSURL.self],
                    options: [.urlReadingFileURLsOnly: true]) as? [URL], urls.count == 1 else { return false }
        accept?(urls[0])
        return true
    }
}

final class Controller: NSObject, NSApplicationDelegate {
    let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 460, height: 210),
                          styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
    let clean: NSButton = {
        let button = NSButton(checkboxWithTitle: "Remove uh and um from transcript", target: nil, action: nil)
        button.state = .on
        return button
    }()
    let status = NSTextField(wrappingLabelWithString: "Uses ElevenLabs credits. Saves TXT, SRT and VTT beside your file.")
    let choose = NSButton()
    var working = false

    func applicationDidFinishLaunching(_ notification: Notification) {
        window.title = "Corvus Scribe"
        let view = DropView()
        view.registerForDraggedTypes([.fileURL])
        view.accept = { [weak self] in self?.start($0) }
        window.contentView = view
        let title = NSTextField(labelWithString: "Drop an audio or video file")
        title.font = .systemFont(ofSize: 23, weight: .semibold)
        choose.title = "Choose File…"
        choose.bezelStyle = .rounded
        choose.target = self
        choose.action = #selector(pick)
        status.alignment = .center
        status.maximumNumberOfLines = 3
        let stack = NSStackView(views: [title, clean, choose, status])
        stack.orientation = .vertical
        stack.spacing = 14
        stack.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(stack)
        NSLayoutConstraint.activate([stack.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            stack.centerYAnchor.constraint(equalTo: view.centerYAnchor), status.widthAnchor.constraint(equalToConstant: 410)])
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }
    @objc func pick() {
        let panel = NSOpenPanel()
        if panel.runModal() == .OK, let url = panel.url { start(url) }
    }
    func application(_ application: NSApplication, open urls: [URL]) {
        if urls.count == 1 { start(urls[0]) }
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { !working }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        window.makeKeyAndOrderFront(nil)
        return true
    }
    func start(_ url: URL) {
        guard !working else { NSSound.beep(); return }
        working = true
        let arguments = ["file", url.path] + (clean.state == .on ? [] : ["--verbatim"])
        clean.isEnabled = false
        choose.isEnabled = false
        status.stringValue = "Transcribing " + url.lastPathComponent + "…"
        DispatchQueue.global(qos: .userInitiated).async {
            let process = Process()
            process.executableURL = Bundle.main.bundleURL.appendingPathComponent("Contents/Resources/transcribe")
            process.arguments = arguments
            let pipe = Pipe()
            process.standardOutput = pipe
            process.standardError = pipe
            let message: String
            do {
                try process.run()
                let output = String(decoding: pipe.fileHandleForReading.readDataToEndOfFile(), as: UTF8.self)
                process.waitUntilExit()
                message = process.terminationStatus == 0 ? "Saved transcript and captions beside " + url.lastPathComponent : output.trimmingCharacters(in: .whitespacesAndNewlines)
            } catch { message = error.localizedDescription }
            DispatchQueue.main.async {
                self.working = false
                self.clean.isEnabled = true
                self.choose.isEnabled = true
                self.status.stringValue = message
            }
        }
    }
}
let app = NSApplication.shared
app.setActivationPolicy(.regular)
let menu = NSMenu()
let item = NSMenuItem()
menu.addItem(item)
let submenu = NSMenu()
submenu.addItem(withTitle: "Quit Corvus Scribe", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
item.submenu = submenu
app.mainMenu = menu
let controller = Controller()
app.delegate = controller
app.run()
