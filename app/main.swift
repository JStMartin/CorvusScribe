import Cocoa

final class DropView: NSView {
    private let quill = Bundle.main.url(forResource: "Quill-Watermark", withExtension: "png").flatMap { NSImage(contentsOf: $0) }

    override func draw(_ dirtyRect: NSRect) {
        NSColor(srgbRed: 0.063, green: 0.149, blue: 0.231, alpha: 1).setFill()
        bounds.fill()
        let artwork = NSRect(x: bounds.maxX - 213, y: bounds.maxY - 189, width: 220, height: 220)
        quill?.draw(in: artwork, from: .zero, operation: .sourceOver, fraction: 0.21)
    }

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
    let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 530, height: 248),
                          styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
    let clean: NSButton = {
        let button = NSButton(checkboxWithTitle: "Filler Filter", target: nil, action: nil)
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
        window.appearance = NSAppearance(named: .darkAqua)
        window.titlebarAppearsTransparent = true
        window.backgroundColor = NSColor(srgbRed: 0.063, green: 0.149, blue: 0.231, alpha: 1)
        let title = NSTextField(labelWithString: "Drop an audio or video file")
        title.font = .systemFont(ofSize: 18, weight: .semibold)
        choose.title = "Choose File…"
        choose.bezelStyle = .rounded
        choose.image = NSImage(systemSymbolName: "folder", accessibilityDescription: nil)
        choose.imagePosition = .imageLeading
        choose.bezelColor = NSColor(srgbRed: 0.84, green: 0.65, blue: 0.37, alpha: 1)
        choose.target = self
        choose.action = #selector(pick)
        let hint = NSTextField(labelWithString: "Omit “uh” and “um” from the TXT transcript.")
        hint.font = .systemFont(ofSize: NSFont.smallSystemFontSize)
        hint.textColor = .secondaryLabelColor
        clean.setAccessibilityHelp(hint.stringValue)
        let divider = NSBox()
        divider.boxType = .separator
        status.font = .systemFont(ofSize: NSFont.smallSystemFontSize)
        status.maximumNumberOfLines = 3
        status.isSelectable = true
        for element in [title, choose, divider, clean, hint, status] {
            element.translatesAutoresizingMaskIntoConstraints = false
            view.addSubview(element)
        }
        let leading = view.leadingAnchor
        NSLayoutConstraint.activate([
            title.leadingAnchor.constraint(equalTo: leading, constant: 24),
            title.topAnchor.constraint(equalTo: view.topAnchor, constant: 25),
            choose.leadingAnchor.constraint(equalTo: title.leadingAnchor),
            choose.topAnchor.constraint(equalTo: title.bottomAnchor, constant: 10),
            divider.leadingAnchor.constraint(equalTo: title.leadingAnchor),
            divider.trailingAnchor.constraint(equalTo: view.trailingAnchor, constant: -24),
            divider.topAnchor.constraint(equalTo: choose.bottomAnchor, constant: 22),
            clean.leadingAnchor.constraint(equalTo: title.leadingAnchor),
            clean.topAnchor.constraint(equalTo: divider.bottomAnchor, constant: 16),
            hint.leadingAnchor.constraint(equalTo: clean.leadingAnchor, constant: 20),
            hint.topAnchor.constraint(equalTo: clean.bottomAnchor, constant: 3),
            status.leadingAnchor.constraint(equalTo: title.leadingAnchor),
            status.trailingAnchor.constraint(equalTo: divider.trailingAnchor),
            status.topAnchor.constraint(equalTo: hint.bottomAnchor, constant: 20),
            status.bottomAnchor.constraint(lessThanOrEqualTo: view.bottomAnchor, constant: -8)
        ])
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
