import Cocoa
import WebKit
import AVFoundation
import Speech

final class VoiceRecognizer {
    private let recognizer = SFSpeechRecognizer(locale: Locale(identifier: "zh-CN"))
    private let audioEngine = AVAudioEngine()
    private var request: SFSpeechAudioBufferRecognitionRequest?
    private var task: SFSpeechRecognitionTask?
    private var latestText = ""
    private var active = false

    func start(onPartial: @escaping (String) -> Void, onError: @escaping (String) -> Void) {
        if active { return }
        SFSpeechRecognizer.requestAuthorization { authStatus in
            guard authStatus == .authorized else {
                DispatchQueue.main.async { onError("请在系统设置中允许 Péliane 使用语音识别。") }
                return
            }
            AVCaptureDevice.requestAccess(for: .audio) { granted in
                guard granted else {
                    DispatchQueue.main.async { onError("请在系统设置中允许 Péliane 访问麦克风。") }
                    return
                }
                DispatchQueue.main.async {
                    self.beginSession(onPartial: onPartial, onError: onError)
                }
            }
        }
    }

    private func beginSession(onPartial: @escaping (String) -> Void, onError: @escaping (String) -> Void) {
        stopInternal()
        guard let rec = recognizer, rec.isAvailable else {
            onError("本机语音识别暂不可用。")
            return
        }
        let req = SFSpeechAudioBufferRecognitionRequest()
        req.shouldReportPartialResults = true
        if #available(macOS 13.0, *), rec.supportsOnDeviceRecognition {
            req.requiresOnDeviceRecognition = true
        }
        request = req
        latestText = ""
        active = true

        let inputNode = audioEngine.inputNode
        let format = inputNode.outputFormat(forBus: 0)
        inputNode.removeTap(onBus: 0)
        inputNode.installTap(onBus: 0, bufferSize: 1024, format: format) { buf, _ in
            req.append(buf)
        }
        audioEngine.prepare()
        do {
            try audioEngine.start()
        } catch {
            stopInternal()
            onError("无法启动麦克风录音。")
            return
        }
        task = rec.recognitionTask(with: req) { [weak self] result, _ in
            guard let self = self, self.active else { return }
            if let r = result {
                self.latestText = r.bestTranscription.formattedString
                DispatchQueue.main.async { onPartial(self.latestText) }
            }
        }
    }

    func stop() -> String {
        let text = latestText.trimmingCharacters(in: .whitespacesAndNewlines)
        stopInternal()
        return text
    }

    func cancel() {
        stopInternal()
    }

    private func stopInternal() {
        active = false
        if audioEngine.isRunning {
            audioEngine.stop()
        }
        audioEngine.inputNode.removeTap(onBus: 0)
        request?.endAudio()
        task?.cancel()
        request = nil
        task = nil
    }
}

final class BridgeDaemon {
    private let scriptPath: String
    private let queue = DispatchQueue(label: "local.peliane.growth.bridge")
    private var proc: Process?
    private var stdinHandle: FileHandle?
    private var stdoutHandle: FileHandle?

    init(scriptPath: String) {
        self.scriptPath = scriptPath
    }

    private static func resolvePythonURL() -> URL {
        let env = ProcessInfo.processInfo.environment
        let fm = FileManager.default
        var candidates: [String] = []
        if let custom = env["PELIANE_PYTHON"], !custom.isEmpty {
            candidates.append((custom as NSString).expandingTildeInPath)
        }
        if let payload = env["HERMES_APP_PAYLOAD"], !payload.isEmpty {
            candidates.append(((payload as NSString).expandingTildeInPath as NSString).appendingPathComponent("venv/bin/python"))
        }
        candidates.append(contentsOf: [
            "/Applications/Hermes Agent.app/Contents/Resources/agent-payload/venv/bin/python",
            (NSHomeDirectory() as NSString).appendingPathComponent("Applications/Hermes Agent.app/Contents/Resources/agent-payload/venv/bin/python"),
            "/opt/homebrew/bin/python3",
            "/usr/local/bin/python3",
            "/usr/bin/python3",
        ])
        for path in candidates where fm.isExecutableFile(atPath: path) {
            return URL(fileURLWithPath: path)
        }
        return URL(fileURLWithPath: "/Applications/Hermes Agent.app/Contents/Resources/agent-payload/venv/bin/python")
    }

    private func startLocked() -> Bool {
        if let p = proc, p.isRunning { return true }
        stopLocked()
        let p = Process()
        let inPipe = Pipe()
        let outPipe = Pipe()
        p.executableURL = BridgeDaemon.resolvePythonURL()
        p.arguments = ["-IB", scriptPath, "--daemon"]
        var env = ProcessInfo.processInfo.environment
        let homeDir = NSHomeDirectory()
        let extraPath = "\(homeDir)/.local/bin:/opt/homebrew/bin:/usr/local/bin:\(homeDir)/.hermes/venv/bin"
        let currentPath = env["PATH"] ?? "/usr/bin:/bin:/usr/sbin:/sbin"
        env["PATH"] = "\(extraPath):\(currentPath)"
        p.environment = env
        p.standardInput = inPipe
        p.standardOutput = outPipe
        p.standardError = FileHandle.nullDevice
        do {
            try p.run()
            proc = p
            stdinHandle = inPipe.fileHandleForWriting
            stdoutHandle = outPipe.fileHandleForReading
            return true
        } catch {
            return false
        }
    }

    private func stopLocked() {
        try? stdinHandle?.close()
        if let p = proc, p.isRunning {
            p.terminate()
        }
        proc = nil
        stdinHandle = nil
        stdoutHandle = nil
    }

    func stop() {
        queue.sync { stopLocked() }
    }

    func request(_ payload: Data, timeoutSeconds: Double = 8.0, completion: @escaping (Data) -> Void) {
        queue.async {
            guard self.startLocked(), let writer = self.stdinHandle, let reader = self.stdoutHandle else {
                completion(Data())
                return
            }
            var line = payload
            line.append(0x0A)
            do {
                try writer.write(contentsOf: line)
            } catch {
                self.stopLocked()
                completion(Data())
                return
            }

            let sem = DispatchSemaphore(value: 0)
            var response = Data()
            var timedOut = false
            DispatchQueue.global(qos: .userInitiated).async {
                var localBuf = Data()
                while true {
                    let chunk = reader.availableData
                    if chunk.isEmpty { break }
                    if let nl = chunk.firstIndex(of: 0x0A) {
                        localBuf.append(chunk[chunk.startIndex..<nl])
                        response = localBuf
                        break
                    }
                    localBuf.append(chunk)
                }
                sem.signal()
            }
            if sem.wait(timeout: .now() + timeoutSeconds) == .timedOut {
                timedOut = true
                self.stopLocked()
            }
            if timedOut || response.isEmpty {
                if !timedOut { self.stopLocked() }
                completion(Data())
                return
            }
            completion(response)
        }
    }
}

final class PetPanel: NSPanel {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { false }
}

final class App: NSObject, NSApplicationDelegate, NSWindowDelegate, WKScriptMessageHandler, WKNavigationDelegate {
    var window: NSWindow!
    var web: WKWebView!
    var petPanel: PetPanel?
    var petWeb: WKWebView?
    var petPinned = true
    var petClickThrough = false
    let voiceRec = VoiceRecognizer()
    var bridge: BridgeDaemon!
    let smoke = CommandLine.arguments.contains("--smoke")
    var pendingRequests = 0

    func applicationDidFinishLaunching(_ notification: Notification) {
        bridge = BridgeDaemon(scriptPath: Bundle.main.path(forResource: "bridge", ofType: "py")!)
        let cfg = WKWebViewConfiguration()
        cfg.websiteDataStore = .nonPersistent()
        cfg.userContentController.add(self, name: "panel")
        web = WKWebView(frame: .zero, configuration: cfg)
        web.navigationDelegate = self
        window = NSWindow(contentRect: NSMakeRect(0, 0, 1130, 780),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable],
                          backing: .buffered, defer: false)
        window.title = "Péliane · 成长手记"
        window.minSize = NSSize(width: 940, height: 680)
        window.contentView = web
        window.isReleasedWhenClosed = false
        window.center()

        let menu = NSMenu()
        let primary = NSMenu()
        primary.addItem(withTitle: "显示/隐藏悬浮桌宠", action: #selector(togglePetMenu(_:)), keyEquivalent: "p")
        primary.addItem(withTitle: "切换桌宠点击穿透", action: #selector(togglePetClickThroughMenu(_:)), keyEquivalent: "t")
        primary.addItem(withTitle: "显示成长手记主窗", action: #selector(showMainMenu(_:)), keyEquivalent: "m")
        primary.addItem(NSMenuItem.separator())
        primary.addItem(withTitle: "关闭成长手记", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let primaryItem = NSMenuItem()
        menu.addItem(primaryItem)
        primaryItem.submenu = primary
        let edit = NSMenu(title: "编辑")
        for (name, key, action) in [("剪切", "x", "cut:"), ("复制", "c", "copy:"), ("粘贴", "v", "paste:"), ("全选", "a", "selectAll:")] {
            edit.addItem(withTitle: name, action: Selector(action), keyEquivalent: key)
        }
        let editItem = NSMenuItem()
        menu.addItem(editItem)
        editItem.submenu = edit
        NSApp.mainMenu = menu

        if !smoke {
            window.makeKeyAndOrderFront(nil)
            NSApp.activate(ignoringOtherApps: true)
        } else {
            DispatchQueue.main.asyncAfter(deadline: .now() + 15) { exit(3) }
        }
        let file = Bundle.main.url(forResource: "index", withExtension: "html")!
        web.loadHTMLString(try! String(contentsOf: file, encoding: .utf8), baseURL: nil)
    }

    @objc func togglePetMenu(_ sender: Any?) {
        togglePetPanel()
    }

    @objc func togglePetClickThroughMenu(_ sender: Any?) {
        setPetClickThrough(!petClickThrough)
    }

    func setPetClickThrough(_ enabled: Bool) {
        petClickThrough = enabled
        petPanel?.ignoresMouseEvents = enabled
        petPanel?.alphaValue = enabled ? 0.88 : 1.0
    }

    func windowDidMove(_ notification: Notification) {
        guard let p = notification.object as? PetPanel,
              let screen = p.screen?.visibleFrame ?? NSScreen.main?.visibleFrame else { return }
        let snapDist: CGFloat = 26
        var f = p.frame
        var snapped = false
        if abs(f.minX - screen.minX) < snapDist {
            f.origin.x = screen.minX + 8
            snapped = true
        } else if abs(screen.maxX - f.maxX) < snapDist {
            f.origin.x = screen.maxX - f.width - 8
            snapped = true
        }
        if abs(f.minY - screen.minY) < snapDist {
            f.origin.y = screen.minY + 8
            snapped = true
        }
        if snapped {
            p.setFrame(f, display: true, animate: false)
        }
    }

    @objc func showMainMenu(_ sender: Any?) {
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func togglePetPanel() {
        if let p = petPanel, p.isVisible {
            p.orderOut(nil)
            return
        }
        if petPanel == nil {
            let cfg = WKWebViewConfiguration()
            cfg.websiteDataStore = .nonPersistent()
            let script = WKUserScript(source: "window.__pelianePetMode = true;", injectionTime: .atDocumentStart, forMainFrameOnly: true)
            cfg.userContentController.addUserScript(script)
            cfg.userContentController.add(self, name: "panel")
            let pw = WKWebView(frame: .zero, configuration: cfg)
            pw.navigationDelegate = self
            pw.setValue(false, forKey: "drawsBackground")
            let screen = NSScreen.main?.visibleFrame ?? NSMakeRect(0, 0, 1440, 900)
            let w: CGFloat = 360, h: CGFloat = 640
            let rect = NSMakeRect(screen.maxX - w - 20, screen.minY + 20, w, h)
            let panel = PetPanel(
                contentRect: rect,
                styleMask: [.borderless, .nonactivatingPanel],
                backing: .buffered,
                defer: false
            )
            panel.isOpaque = false
            panel.backgroundColor = .clear
            panel.hasShadow = false
            panel.level = petPinned ? .floating : .normal
            panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]
            panel.isMovableByWindowBackground = true
            panel.isReleasedWhenClosed = false
            panel.delegate = self
            panel.contentView = pw
            petPanel = panel
            petWeb = pw
            let file = Bundle.main.url(forResource: "index", withExtension: "html")!
            pw.loadHTMLString(try! String(contentsOf: file, encoding: .utf8), baseURL: nil)
        }
        petPanel?.orderFrontRegardless()
    }

    func resizePetPanel(chatExpanded: Bool) {
        guard let p = petPanel else { return }
        let targetSize = NSSize(width: 360, height: 640)
        var frame = p.frame
        if frame.size != targetSize {
            frame.size = targetSize
            p.setFrame(frame, display: true, animate: true)
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        return !(petPanel?.isVisible ?? false)
    }

    func applicationWillTerminate(_ notification: Notification) {
        voiceRec.cancel()
        bridge?.stop()
    }

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        decisionHandler(action.request.url?.absoluteString == "about:blank" ? .allow : .cancel)
    }

    func userContentController(_ controller: WKUserContentController, didReceive msg: WKScriptMessage) {
        guard msg.frameInfo.isMainFrame, let req = msg.body as? [String: String] else { return }
        let reqType = req["type"] ?? ""

        // Native macOS window commands (instant, no Python roundtrip)
        if reqType == "pet_toggle" {
            DispatchQueue.main.async { self.togglePetPanel() }
            return
        }
        if reqType == "pet_pin" {
            DispatchQueue.main.async {
                self.petPinned = (req["pinned"] != "0")
                self.petPanel?.level = self.petPinned ? .floating : .normal
            }
            return
        }
        if reqType == "pet_open_main" {
            DispatchQueue.main.async {
                self.window.makeKeyAndOrderFront(nil)
                NSApp.activate(ignoringOtherApps: true)
            }
            return
        }
        if reqType == "pet_resize" {
            DispatchQueue.main.async {
                self.resizePetPanel(chatExpanded: req["mode"] == "chat")
            }
            return
        }
        if reqType == "pet_clickthrough" {
            DispatchQueue.main.async {
                self.setPetClickThrough(req["enabled"] == "1")
            }
            return
        }
        if reqType == "stt_start" {
            let targetWeb = msg.webView ?? self.web!
            DispatchQueue.main.async {
                self.voiceRec.start(
                    onPartial: { text in
                        if let d = try? JSONSerialization.data(withJSONObject: ["type": "stt_partial", "text": text]) {
                            targetWeb.evaluateJavaScript("receive('\(d.base64EncodedString())')")
                        }
                    },
                    onError: { err in
                        if let d = try? JSONSerialization.data(withJSONObject: ["type": "stt_error", "error": err]) {
                            targetWeb.evaluateJavaScript("receive('\(d.base64EncodedString())')")
                        }
                    }
                )
            }
            return
        }
        if reqType == "stt_stop" {
            let targetWeb = msg.webView ?? self.web!
            DispatchQueue.main.async {
                let finalText = self.voiceRec.stop()
                if let d = try? JSONSerialization.data(withJSONObject: ["type": "stt_final", "text": finalText]) {
                    targetWeb.evaluateJavaScript("receive('\(d.base64EncodedString())')")
                }
            }
            return
        }
        if reqType == "stt_cancel" {
            DispatchQueue.main.async { self.voiceRec.cancel() }
            return
        }

        guard pendingRequests < 16, let data = try? JSONSerialization.data(withJSONObject: req), data.count <= 8192 else { return }
        let targetWeb = msg.webView ?? self.web!
        pendingRequests += 1
        let timeout: Double = reqType == "chat_send" ? 75.0 : ((reqType == "avatar_load" || reqType == "tts_speak" || reqType == "pet_backchannel") ? 30.0 : 8.0)
        bridge.request(data, timeoutSeconds: timeout) { result in
            let payload = result.base64EncodedString()
            DispatchQueue.main.async {
                self.pendingRequests = max(0, self.pendingRequests - 1)
                targetWeb.evaluateJavaScript("receive('\(payload)')") { value, error in
                    if self.smoke && targetWeb === self.web {
                        guard value as? Bool == true, error == nil else { exit(2) }
                        self.web.evaluateJavaScript("smokeTest()") { ok, _ in
                            guard ok as? Bool == true else { exit(4) }
                            self.web.takeSnapshot(with: nil) { image, _ in
                                guard let tiff = image?.tiffRepresentation,
                                      let png = NSBitmapImageRep(data: tiff)?.representation(using: .png, properties: [:])
                                else { exit(5) }
                                FileHandle.standardOutput.write(png)
                                self.bridge.stop()
                                exit(0)
                            }
                        }
                    }
                }
            }
        }
    }
}

let app = NSApplication.shared
let delegate = App()
app.delegate = delegate
app.setActivationPolicy(delegate.smoke ? .accessory : .regular)
app.run()
