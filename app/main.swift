import Cocoa
import Security

private enum Palette {
    static let corvusNavy = NSColor(srgbRed: 0x10 / 255, green: 0x26 / 255, blue: 0x3B / 255, alpha: 1)
    static let champagneGold = NSColor(srgbRed: 0xDA / 255, green: 0xB7 / 255, blue: 0x7F / 255, alpha: 1)
    static let amberGold = NSColor(srgbRed: 0xED / 255, green: 0xBD / 255, blue: 0x78 / 255, alpha: 1)
}

class HoverButton: NSButton {
    override var acceptsFirstResponder: Bool { isEnabled }
    override var canBecomeKeyView: Bool { isEnabled && !isHiddenOrHasHiddenAncestor }

    override var focusRingMaskBounds: NSRect { bounds }
    override func drawFocusRingMask() {
        NSBezierPath(roundedRect: bounds, xRadius: 6, yRadius: 6).fill()
    }

    func faceColor(isOn: Bool = true) -> NSColor {
        let base = isOn ? Palette.champagneGold : NSColor.darkGray
        guard isEnabled else { return base.withAlphaComponent(0.55) }
        if isHighlighted { return base.blended(withFraction: 0.10, of: .black) ?? base }
        guard hovered else { return base }
        return isOn ? Palette.amberGold : .gray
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
        faceColor().setFill()
        NSBezierPath(roundedRect: bounds, xRadius: 6, yRadius: 6).fill()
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
        faceColor(isOn: state == .on).setFill()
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
    var controls = [NSButton]()

    override func sendEvent(_ event: NSEvent) {
        if event.type == .keyDown, event.keyCode == 48,
           event.modifierFlags.intersection([.command, .control, .option]).isEmpty {
            var available = controls.filter { $0.isEnabled && !$0.isHiddenOrHasHiddenAncestor }
            if event.modifierFlags.contains(.shift) { available.reverse() }
            if !available.isEmpty {
                let index = available.firstIndex { $0 === firstResponder } ?? -1
                makeFirstResponder(available[(index + 1) % available.count])
                return
            }
        }
        super.sendEvent(event)
    }
}

final class DropView: NSView {
    override var acceptsFirstResponder: Bool { true }
    override var isFlipped: Bool { true }
    private let quill = Bundle.main.url(forResource: "Quill-Watermark", withExtension: "png").flatMap { NSImage(contentsOf: $0) }

    override func draw(_ dirtyRect: NSRect) {
        Palette.corvusNavy.setFill()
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

struct RecordingPreview: Decodable {
    enum State: String, Decodable {
        case new, recover, complete, uncertain, conflict, busy, mismatch, damaged, unsupported, unwritable, legacy
    }

    let state: State
    let digest: String?
    let seconds: Int?
    let credits: Int?
    let output: String?
    let missing: [String]?

    var metadata: String {
        guard let seconds = seconds else { return "Local recording" }
        let parts = [(seconds / 3600, "hr"), (seconds / 60 % 60, "min"), (seconds % 60, "sec")]
        let time = parts.filter { $0.0 > 0 }.map { "\($0.0) \($0.1)" }.joined(separator: " ")
        return (time.isEmpty ? "Under 1 sec" : time) + " · English"
    }

    var presentation: (title: String, message: String, button: String, icon: String) {
        switch state {
        case .new:
            let estimate = credits.map { "about \($0) credits" } ?? "credits"
            return ("New transcription", "Sending audio to ElevenLabs will use \(estimate).", "Transcribe", "icloud.and.arrow.up")
        case .recover:
            let action: String
            if missing == [".txt"], output?.hasSuffix("_Transcript_Verbatim.txt") == true {
                action = "Generate Verbatim TXT"
            } else {
                action = (missing?.count ?? 3) < 3 ? "Restore Missing Files" : "Regenerate Files"
            }
            return ("Saved transcription available", "Regenerate files on this Mac. No upload or credits needed.", action, "clock.arrow.circlepath")
        case .complete:
            return ("All files are up to date", "The transcript and both caption files match this recording.", "Show in Finder", "checkmark.circle")
        case .busy:
            return ("Recording in use", "Another job is processing this recording.", "Check Again", "clock")
        case .uncertain:
            return ("Previous submission needs review", "The last upload may have used credits. Corvus won’t retry.", "View Details", "exclamationmark.triangle")
        case .mismatch:
            return ("Saved settings differ", "The model, language or speaker settings don’t match.", "View Details", "exclamationmark.triangle")
        case .conflict:
            return ("Existing files need review", "Corvus won’t overwrite different files or start a new upload.", "View Details", "exclamationmark.triangle")
        case .damaged:
            return ("Recovery data needs review", "Corvus can’t verify the saved response.", "View Details", "exclamationmark.triangle")
        case .legacy:
            return ("Older submission found", "Review the original transcription records before continuing.", "View Details", "exclamationmark.triangle")
        case .unwritable:
            return ("Can’t save beside this recording", "Check write access to the folder, then try again.", "Check Again", "exclamationmark.triangle")
        case .unsupported:
            return ("Can’t check this recording", "Choose a readable local file with one audio track.", "View Details", "exclamationmark.triangle")
        }
    }

    var guidance: String {
        switch state {
        case .conflict: return "Compare the transcript and captions with your saved copies. To avoid replacing anything, choose an identical copy of the recording in an empty folder."
        case .unsupported: return "Check that the file is available locally and that ffprobe is installed. Corvus needs one audio track and a known duration."
        case .mismatch: return "The Mac app uses English and speaker detection. Use the original settings to recover from the saved response."
        case .legacy: return "Preserve the original recording and its adjacent job folder. Verify the saved records before importing them."
        default: return "Check ElevenLabs usage before considering another request. Keep the original recording, submission receipt and any saved response."
        }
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
    let heading = NSTextField(labelWithString: "")
    let metadata = NSTextField(labelWithString: "")
    let summary = NSTextField(labelWithString: "")
    let explanation = NSTextField(labelWithString: "")
    let symbol = NSImageView()
    let another = NSButton(title: "Choose Another…", target: nil, action: nil)
    var selection: URL?
    var preview: RecordingPreview?
    var inspection: Process?
    var working = false

    func setHeading(_ text: String) {
        heading.attributedStringValue = NSAttributedString(string: text, attributes: [
            .font: NSFont.systemFont(ofSize: 27, weight: .bold), .kern: -0.53,
            .foregroundColor: NSColor(srgbRed: 0.95, green: 0.96, blue: 0.96, alpha: 1)])
        heading.toolTip = selection?.lastPathComponent
    }

    func setButton(_ text: String) {
        choose.title = text
        choose.attributedTitle = NSAttributedString(string: text, attributes: [
            .foregroundColor: NSColor.black, .font: NSFont.systemFont(ofSize: 14, weight: .semibold)])
        choose.setAccessibilityLabel(text)
        choose.frame = NSRect(x: 32, y: selection == nil ? 117 : 145,
                              width: selection == nil ? 115 : ceil(choose.attributedTitle.size().width) + 24, height: 27)
        another.frame.origin.x = choose.frame.maxX + 10
        choose.needsDisplay = true
    }

    func resetWindow() {
        selection = nil
        preview = nil
        heading.frame = NSRect(x: 30, y: 70, width: 420, height: 36)
        setHeading("Drop an audio or video file")
        setButton("Choose File…")
        for item in [metadata, summary, explanation, symbol, another] as [NSView] { item.isHidden = true }
        choose.isEnabled = true
        clean.isEnabled = true
        window.makeFirstResponder(window.contentView)
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        window.title = "Corvus Scribe"
        let view = DropView()
        view.registerForDraggedTypes([.fileURL])
        view.accept = { [weak self] in self?.inspect($0) }
        window.contentView = view
        window.appearance = NSAppearance(named: .darkAqua)
        window.titlebarAppearsTransparent = true
        window.backgroundColor = Palette.corvusNavy
        func place(_ control: NSView, _ x: CGFloat, _ y: CGFloat, _ w: CGFloat, _ h: CGFloat) {
            control.frame = NSRect(x: x, y: y, width: w, height: h)
            view.addSubview(control)
        }
        func rule(_ x: CGFloat, _ y: CGFloat, _ width: CGFloat) {
            let line = NSBox()
            line.boxType = .separator
            place(line, x, y, width, 1)
        }
        heading.lineBreakMode = .byTruncatingMiddle
        place(heading, 30, 70, 420, 36)
        choose.isBordered = false
        choose.target = self
        choose.action = #selector(performAction)
        place(choose, 32, 117, 115, 27)
        another.isBordered = false
        another.target = self
        another.action = #selector(changeSelection)
        place(another, 170, 145, 130, 27)
        place(metadata, 30, 57, 440, 20)
        place(symbol, 32, 93, 17, 17)
        place(summary, 53, 90, 414, 22)
        place(explanation, 30, 114, 452, 21)
        summary.font = .systemFont(ofSize: 15, weight: .semibold)
        for field in [metadata, explanation] { field.font = .systemFont(ofSize: 13) }
        clean.target = self
        clean.action = #selector(filterChanged)
        resetWindow()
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
        window.controls = [choose, another, clean]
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
        if panel.runModal() == .OK, let url = panel.url { inspect(url) }
    }
    func application(_ application: NSApplication, open urls: [URL]) {
        guard urls.count == 1 else { return }
        DispatchQueue.main.async { self.inspect(urls[0]) }
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { !working }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        window.makeKeyAndOrderFront(nil)
        return true
    }

    @objc func filterChanged() {
        (clean as? FilterSwitch)?.slideThumb()
        if let url = selection { inspect(url) }
    }

    func cancelInspection() {
        if let task = inspection, task.isRunning { task.terminate() }
        inspection = nil
    }

    @objc func changeSelection() {
        guard !working else { return }
        if inspection != nil {
            cancelInspection()
            resetWindow()
        } else {
            pick()
        }
    }

    func present(_ title: String, _ detail: String, _ button: String, _ icon: String) {
        let warning = icon == "exclamationmark.triangle"
        symbol.image = NSImage(systemSymbolName: icon, accessibilityDescription: nil)
        symbol.contentTintColor = warning ? Palette.amberGold : Palette.champagneGold
        summary.textColor = warning ? Palette.amberGold : .white
        summary.stringValue = title
        explanation.stringValue = detail
        explanation.toolTip = detail
        setButton(button)
        another.title = inspection == nil ? "Choose Another…" : "Cancel"
        another.isEnabled = !working
        choose.isEnabled = !working && inspection == nil
        clean.isEnabled = choose.isEnabled
        for item in [metadata, summary, explanation, symbol, another] as [NSView] { item.isHidden = false }
        NSAccessibility.post(element: summary, notification: .valueChanged)
    }

    func run(_ task: Process, _ arguments: [String], completion: @escaping (Bool, Data) -> Void) {
        task.executableURL = Bundle.main.bundleURL.appendingPathComponent("Contents/Resources/transcribe")
        task.arguments = arguments + (clean.state == .on ? [] : ["--verbatim"])
        let pipe = Pipe()
        task.standardOutput = pipe
        task.standardError = pipe
        do {
            try task.run()
        } catch {
            completion(false, Data(error.localizedDescription.utf8))
            return
        }
        DispatchQueue.global(qos: .userInitiated).async {
            let data = pipe.fileHandleForReading.readDataToEndOfFile()
            task.waitUntilExit()
            DispatchQueue.main.async { completion(task.terminationStatus == 0, data) }
        }
    }

    func inspect(_ url: URL) {
        guard !working, url.isFileURL else { NSSound.beep(); return }
        cancelInspection()
        let task = Process()
        inspection = task
        selection = url
        preview = nil
        window.makeFirstResponder(window.contentView)
        heading.frame = NSRect(x: 30, y: 20, width: 442, height: 36)
        setHeading(url.lastPathComponent)
        metadata.stringValue = "Local recording"
        present("Checking recording…", "Looking for a saved transcription on this Mac.", "Checking…", "magnifyingglass")
        run(task, ["preview", url.path]) { [weak self] ok, data in
            guard let self = self, self.inspection === task else { return }
            self.inspection = nil
            guard ok, let result = try? JSONDecoder().decode(RecordingPreview.self, from: data) else {
                self.present("Couldn’t check this recording", "Verify the file and local media tools.", "Try Again", "exclamationmark.triangle")
                return
            }
            self.preview = result
            self.metadata.stringValue = result.metadata
            let info = result.presentation
            self.present(info.title, info.message, info.button, info.icon)
        }
    }

    @objc func performAction() {
        guard !working, inspection == nil else { return }
        guard let url = selection else { pick(); return }
        guard let result = preview else { inspect(url); return }
        switch result.state {
        case .new, .recover:
            guard let digest = result.digest else { inspect(url); return }
            let recovery = result.state == .recover
            working = true
            preview = nil
            window.makeFirstResponder(window.contentView)
            present(recovery ? "Regenerating files…" : "Transcribing…",
                    recovery ? "Working locally without an upload." : "Preparing the transcript and captions.",
                    recovery ? "Regenerating…" : "Transcribing…", "waveform")
            run(Process(), [recovery ? "recover" : "submit", url.path, "--expected-digest", digest]) { [weak self] ok, data in
                guard let self = self else { return }
                self.working = false
                self.inspect(url)
                if !ok {
                    let alert = NSAlert()
                    alert.messageText = "Couldn’t finish processing"
                    alert.informativeText = String(decoding: data.prefix(500), as: UTF8.self)
                    alert.beginSheetModal(for: self.window)
                }
            }
        case .complete:
            if let path = result.output, FileManager.default.fileExists(atPath: path) {
                NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: path)])
            } else {
                inspect(url)
            }
        case .busy, .unwritable:
            inspect(url)
        default:
            let alert = NSAlert()
            alert.messageText = result.presentation.title
            alert.informativeText = result.presentation.message + "\n\n" + result.guidance
            alert.addButton(withTitle: "Done")
            alert.addButton(withTitle: "Check Again")
            alert.beginSheetModal(for: window) { [weak self] response in
                if response == .alertSecondButtonReturn { self?.inspect(url) }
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
