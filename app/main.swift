import Cocoa
import Security

private let gold = NSColor(srgbRed: 0.93, green: 0.74, blue: 0.47, alpha: 1)

class HoverButton: NSButton {
    override var acceptsFirstResponder: Bool { isEnabled }
    override var canBecomeKeyView: Bool { isEnabled && !isHiddenOrHasHiddenAncestor }

    override var focusRingMaskBounds: NSRect { bounds }
    override func drawFocusRingMask() {
        NSBezierPath(roundedRect: bounds, xRadius: 6, yRadius: 6).fill()
    }

    func faceColor(_ base: NSColor) -> NSColor {
        let amount: CGFloat = isHighlighted ? 0.10 : (hovered ? 0.08 : 0)
        let face = base.blended(withFraction: isEnabled ? amount : 0, of: .black) ?? base
        return face.withAlphaComponent(isEnabled ? 1 : 0.55)
    }

    private var hoverArea: NSTrackingArea?
    var hovered = false { didSet { needsDisplay = true } }

    override func updateTrackingAreas() {
        super.updateTrackingAreas()
        if let area = hoverArea { removeTrackingArea(area) }
        let area = NSTrackingArea(rect: .zero, options: [.inVisibleRect, .activeInKeyWindow,
                                  .mouseEnteredAndExited], owner: self, userInfo: nil)
        addTrackingArea(area)
        hoverArea = area
    }
    override func mouseEntered(with event: NSEvent) { hovered = true }
    override func mouseExited(with event: NSEvent) { hovered = false }
}

final class FileButton: HoverButton {
    override func draw(_ dirtyRect: NSRect) {
        let pressed = isEnabled && isHighlighted
        faceColor(gold).setFill()
        let shape = NSBezierPath(roundedRect: bounds, xRadius: 6, yRadius: 6)
        shape.fill()
        if !pressed {
            NSGraphicsContext.saveGraphicsState()
            shape.addClip()
            NSColor.white.withAlphaComponent(0.22).setFill()
            NSRect(x: 0, y: isFlipped ? 0 : bounds.maxY - 1, width: bounds.width, height: 1).fill()
            NSGraphicsContext.restoreGraphicsState()
        }
        let size = attributedTitle.size()
        attributedTitle.draw(at: NSPoint(x: round(bounds.midX - size.width / 2),
                                         y: round(bounds.midY - size.height / 2)))
    }
}

final class FilterSwitch: HoverButton {
    @objc dynamic var thumbPosition: CGFloat = 1 { didSet { needsDisplay = true } }

    override class func defaultAnimation(forKey key: NSAnimatablePropertyKey) -> Any? {
        key == "thumbPosition" ? CABasicAnimation() : super.defaultAnimation(forKey: key)
    }

    @objc func slideThumb() {
        let destination: CGFloat = state == .on ? 1 : 0
        if NSWorkspace.shared.accessibilityDisplayShouldReduceMotion {
            thumbPosition = destination
        } else {
            NSAnimationContext.runAnimationGroup { context in
                context.duration = 0.12
                context.timingFunction = CAMediaTimingFunction(name: .easeOut)
                animator().thumbPosition = destination
            }
        }
    }

    override func draw(_ dirtyRect: NSRect) {
        let track = bounds.insetBy(dx: 1, dy: 1)
        faceColor(state == .on ? gold : .darkGray).setFill()
        NSBezierPath(roundedRect: track, xRadius: 10, yRadius: 10).fill()
        NSGraphicsContext.saveGraphicsState()
        let shadow = NSShadow()
        shadow.shadowColor = NSColor.black.withAlphaComponent(0.32)
        shadow.shadowBlurRadius = 1.5
        shadow.shadowOffset = NSSize(width: 0, height: -0.6)
        shadow.set()
        NSColor.white.setFill()
        let travel = track.width - 19
        NSBezierPath(ovalIn: NSRect(x: track.minX + 2 + travel * thumbPosition,
                                    y: track.midY - 7.5, width: 15, height: 15)).fill()
        NSGraphicsContext.restoreGraphicsState()
    }
}

final class ScribeWindow: NSWindow {
    weak var fileControl: NSButton?
    weak var filterControl: NSButton?

    override func sendEvent(_ event: NSEvent) {
        if event.type == .keyDown, event.keyCode == 48,
           event.modifierFlags.intersection([.command, .control, .option]).isEmpty,
           let file = fileControl, let filter = filterControl, file.isEnabled, filter.isEnabled {
            let reverse = event.modifierFlags.contains(.shift)
            let target = firstResponder === file ? filter :
                (firstResponder === filter || !reverse ? file : filter)
            makeFirstResponder(target)
            return
        }
        super.sendEvent(event)
    }
}

final class DropView: NSView {
    override var acceptsFirstResponder: Bool { true }
    override var isFlipped: Bool { true }
    private let quill = Bundle.main.url(forResource: "Quill-Watermark", withExtension: "png").flatMap { NSImage(contentsOf: $0) }

    override func draw(_ dirtyRect: NSRect) {
        NSColor(srgbRed: 0.063, green: 0.149, blue: 0.231, alpha: 1).setFill()
        bounds.fill()
        NSGraphicsContext.saveGraphicsState()
        NSRect(x: 0, y: 0, width: bounds.width, height: 208).clip()
        let artwork = NSRect(x: bounds.maxX - 310, y: -44, width: 320, height: 320)
        quill?.draw(in: artwork, from: .zero, operation: .sourceOver, fraction: 0.21,
                    respectFlipped: true, hints: nil)
        NSGraphicsContext.restoreGraphicsState()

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
    let window = ScribeWindow(contentRect: NSRect(x: 0, y: 0, width: 760, height: 322),
                          styleMask: [.titled, .closable, .miniaturizable], backing: .buffered, defer: false)
    let clean: NSButton = {
        let button = FilterSwitch(checkboxWithTitle: "Filler Filter", target: nil, action: nil)
        button.setAccessibilityLabel("Filler Filter")
        button.target = button
        button.action = #selector(FilterSwitch.slideThumb)
        button.state = .on
        return button
    }()
    private static let providerName = "ElevenLabs"
    let status = NSTextField(wrappingLabelWithString: "Using \(Controller.providerName) API")
    let outputs = NSTextField(labelWithString: "TXT · SRT · VTT")
    let choose = FileButton()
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
        // Coordinates follow the fixed-size Midnight Quill window from the top left.
        func place(_ control: NSView, _ x: CGFloat, _ y: CGFloat, _ w: CGFloat, _ h: CGFloat) {
            control.frame = NSRect(x: x, y: y, width: w, height: h)
            view.addSubview(control)
        }
        func rule(_ x: CGFloat, _ y: CGFloat, _ width: CGFloat) {
            let line = NSBox()
            line.boxType = .separator
            place(line, x, y, width, 1)
        }
        let title = NSTextField(labelWithString: "")
        title.attributedStringValue = NSAttributedString(string: "Drop an audio or video file", attributes: [
            .font: NSFont.systemFont(ofSize: 27, weight: .bold), .kern: -0.53,
            .foregroundColor: NSColor(srgbRed: 0.95, green: 0.96, blue: 0.96, alpha: 1)])
        place(title, 30, 70, 420, 36)
        choose.title = "Choose File…"
        choose.isBordered = false
        choose.attributedTitle = NSAttributedString(string: choose.title, attributes: [
            .foregroundColor: NSColor.black, .font: NSFont.systemFont(ofSize: 14, weight: .semibold)])
        choose.target = self
        choose.action = #selector(pick)
        place(choose, 32, 117, 115, 27)
        rule(32, 208, 696)
        let label = NSTextField(labelWithString: "Filler Filter")
        label.font = .systemFont(ofSize: 15, weight: .semibold)
        label.textColor = .white
        place(label, 30, 225, 240, 21)
        let hint = NSTextField(labelWithString: "Omit “uh” and “um” from the TXT transcript.")
        hint.font = .systemFont(ofSize: 13)
        clean.setAccessibilityHelp(hint.stringValue)
        place(hint, 30, 248, 410, 20)
        place(clean, 696, 234, 33, 20)
        rule(0, 281, 760)
        let release = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String
        let version = NSTextField(labelWithString: release.map { "v\($0)" } ?? "")
        for field in [status, outputs, version] {
            field.font = .systemFont(ofSize: 12)
            field.textColor = .labelColor
        }
        status.isSelectable = true
        outputs.alignment = .center
        version.alignment = .right
        place(status, 30, 293, 280, 25)
        place(outputs, 320, 293, 120, 25)
        place(version, 630, 293, 100, 25)
        window.autorecalculatesKeyViewLoop = false
        choose.focusRingType = .exterior
        clean.focusRingType = .exterior
        window.fileControl = choose
        window.filterControl = clean
        choose.nextKeyView = clean
        clean.nextKeyView = choose
        window.initialFirstResponder = view
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        window.makeFirstResponder(view)
        submenu.insertItem(withTitle: "ElevenLabs API Key…", action: #selector(configureKey),
                           keyEquivalent: ",", at: 0).target = self
        let env = ProcessInfo.processInfo.environment
        if !UserDefaults.standard.bool(forKey: "OfferedKeySetup"),
           (env["ELEVENLABS_API_KEY"] ?? "").isEmpty,
           (env["CORVUS_ELEVENLABS_API_KEY"] ?? "").isEmpty {
            UserDefaults.standard.set(true, forKey: "OfferedKeySetup")
            DispatchQueue.main.async { self.configureKey() }
        }
    }

    @objc func configureKey() {
        guard !working else { NSSound.beep(); return }
        let prompt = NSAlert()
        prompt.messageText = "Connect to ElevenLabs"
        prompt.informativeText = "Save your API key in macOS Keychain. New transcriptions send audio to ElevenLabs and use credits. You can skip setup for local recovery."
        let field = NSSecureTextField(frame: NSRect(x: 0, y: 0, width: 320, height: 24))
        field.placeholderString = "ElevenLabs API key"
        prompt.accessoryView = field
        prompt.addButton(withTitle: "Save Key")
        prompt.addButton(withTitle: "Cancel")
        prompt.window.initialFirstResponder = field
        defer { field.stringValue = "" }
        guard prompt.runModal() == .alertFirstButtonReturn else { return }
        let key = field.stringValue
        guard !key.isEmpty, key.utf8.allSatisfy({ (33...126).contains($0) }) else {
            status.stringValue = "Enter a key without spaces. Retry with ⌘,."
            return
        }
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: "Corvus Scribe",
            kSecAttrAccount as String: "ElevenLabs"
        ]
        let value = [kSecValueData as String: Data(key.utf8)]
        var result = SecItemAdd(query.merging(value) { _, new in new } as CFDictionary, nil)
        if result == errSecDuplicateItem {
            let confirm = NSAlert()
            confirm.messageText = "Replace the existing Corvus Scribe API key?"
            confirm.addButton(withTitle: "Cancel")
            confirm.addButton(withTitle: "Replace")
            guard confirm.runModal() == .alertSecondButtonReturn else { return }
            result = SecItemUpdate(query as CFDictionary, value as CFDictionary)
        }
        status.stringValue = result == errSecSuccess ? "Saved to Keychain • Using \(Self.providerName) API" :
            "Keychain error \(result). Retry with ⌘,."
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
        outputs.isHidden = true
        status.frame.size.width = 590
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
                self.status.toolTip = message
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
let edit = NSMenuItem()
menu.addItem(edit)
let edits = NSMenu(title: "Edit")
edits.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
edits.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
edit.submenu = edits
app.mainMenu = menu
let controller = Controller()
app.delegate = controller
app.run()
