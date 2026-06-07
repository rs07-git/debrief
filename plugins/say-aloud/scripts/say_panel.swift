// say_panel — a floating, always-on-top read-along panel for the /say command.
//
// Input: JSON ({blocks:[String], voice:String, rate:String(wpm), start_block:Int})
// as argv[1]. Audio is produced by the macOS `say` command (so it uses your
// SYSTEM voice, including Siri voices, which AVSpeech can't reach), synthesized
// to an AIFF and played via AVAudioPlayer. The read-along is Apple-Music-style:
// one label per sentence, the current sentence large + bright with the spoken
// word brightened, the others small + dimmed, smooth scroll-centering. Floats
// over fullscreen apps without stealing focus. Keys: space play/pause, left/right
// prev/next sentence, R restart, [ ] slower/faster, esc close. Click a sentence
// to read from there.
//
// Build:  swiftc -O -o say_panel say_panel.swift
import Cocoa
import AVFoundation

func hex(_ s: String, _ a: CGFloat = 1) -> NSColor {
    var h = s; if h.hasPrefix("#") { h.removeFirst() }
    var v: UInt64 = 0; Scanner(string: h).scanHexInt64(&v)
    return NSColor(srgbRed: CGFloat((v >> 16) & 0xff) / 255.0,
                   green: CGFloat((v >> 8) & 0xff) / 255.0,
                   blue: CGFloat(v & 0xff) / 255.0, alpha: a)
}

let ACCENT  = hex("#a47bff")            // deep vibrant purple (the spoken word)
let SUNG    = hex("#ffffff", 0.92)      // already-spoken words in current line
let UPCOMING = hex("#ffffff", 0.55)     // not-yet-spoken words in current line
let OTHER   = hex("#ffffff", 0.30)      // other sentences

let BIG_SIZE: CGFloat = 22
let SMALL_SIZE: CGFloat = 15.5
let SIDE: CGFloat = 24
let GAP: CGFloat = 20
let TOP_PAD: CGFloat = 18

final class KeyPanel: NSPanel {
    override var canBecomeKey: Bool { true }
    override var canBecomeMain: Bool { false }
}
final class FlippedView: NSView { override var isFlipped: Bool { true } }
final class HoldScrollView: NSScrollView {
    var onScroll: (() -> Void)?
    override func scrollWheel(with e: NSEvent) { onScroll?(); super.scrollWheel(with: e) }
}

struct Sent { let text: String; let block: Int; let words: [NSRange]; let label: NSTextField }

final class Controller: NSObject, NSWindowDelegate, AVAudioPlayerDelegate {
    var panel: KeyPanel!
    var scroll: HoldScrollView!
    var docView: FlippedView!
    var metaLabel: NSTextField!
    var hintLabel: NSTextField!
    var progressFill: NSView!
    var progressTrack: NSView!

    var sents: [Sent] = []
    var voiceName = ""
    var wpm = 180
    var cur = -1
    var lastWordIdx = -1
    var startSentence = 0
    var intendPlaying = false
    var userScrolling = false
    var gen = 0

    var player: AVAudioPlayer?
    var timer: Timer?
    var scrollClear: Timer?
    var hintFade: Timer?
    var prefetched: [Int: (String, Int)] = [:]   // index -> (aiff path, wpm it was synthesized at)
    var prefetching: Set<Int> = []
    var prefetchGen = 0

    init(jsonPath: String) {
        super.init()
        let (blocks, voice, rate, startBlock) = Controller.load(jsonPath)
        voiceName = voice
        if let n = Int(rate.trimmingCharacters(in: .whitespaces)), n > 0 { wpm = n }
        buildUI()
        buildLabels(blocks: blocks, startBlock: startBlock)
        relayout(animated: false)
        prefetchAll()  // warm every sentence in the background so skips are instant
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.18) { [weak self] in
            guard let self = self else { return }
            self.speak(self.startSentence)
        }
    }

    static func load(_ path: String) -> ([String], String, String, Int) {
        guard let data = try? Data(contentsOf: URL(fileURLWithPath: path)),
              let obj = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
        else { return ([], "", "", 0) }
        return ((obj["blocks"] as? [String]) ?? [], (obj["voice"] as? String) ?? "",
                (obj["rate"] as? String) ?? "", (obj["start_block"] as? Int) ?? 0)
    }

    func splitSentences(_ text: String) -> [String] {
        var out: [String] = []; var cur = ""
        let chars = Array(text)
        for (i, c) in chars.enumerated() {
            if c == "\n" {
                let t = cur.trimmingCharacters(in: .whitespaces)
                if !t.isEmpty { out.append(t) }; cur = ""; continue
            }
            cur.append(c)
            if c == "." || c == "!" || c == "?" {
                let next: Character = (i + 1 < chars.count) ? chars[i + 1] : " "
                if next == " " || i + 1 == chars.count {
                    let t = cur.trimmingCharacters(in: .whitespaces)
                    if !t.isEmpty { out.append(t) }; cur = ""
                }
            }
        }
        let t = cur.trimmingCharacters(in: .whitespaces)
        if !t.isEmpty { out.append(t) }
        return out
    }

    func wordRanges(_ text: String) -> [NSRange] {
        let ns = text as NSString
        var ranges: [NSRange] = []; var k = 0
        while k < ns.length {
            while k < ns.length && ns.character(at: k) == 32 { k += 1 }
            let start = k
            while k < ns.length && ns.character(at: k) != 32 { k += 1 }
            if k > start { ranges.append(NSRange(location: start, length: k - start)) }
        }
        return ranges
    }

    func buildLabels(blocks: [String], startBlock: Int) {
        var firstOfStart = -1
        for (bi, block) in blocks.enumerated() {
            for sent in splitSentences(block) {
                let lbl = NSTextField(wrappingLabelWithString: sent)
                lbl.isEditable = false; lbl.isSelectable = false
                lbl.drawsBackground = false; lbl.isBordered = false
                lbl.maximumNumberOfLines = 0; lbl.lineBreakMode = .byWordWrapping
                lbl.translatesAutoresizingMaskIntoConstraints = true
                lbl.tag = sents.count
                lbl.addGestureRecognizer(NSClickGestureRecognizer(target: self, action: #selector(labelClicked(_:))))
                docView.addSubview(lbl)
                if firstOfStart < 0 && bi >= startBlock { firstOfStart = sents.count }
                sents.append(Sent(text: sent, block: bi, words: wordRanges(sent), label: lbl))
            }
        }
        startSentence = max(0, firstOfStart)
    }

    func attr(_ s: String, font: NSFont, color: NSColor) -> NSAttributedString {
        let p = NSMutableParagraphStyle(); p.lineHeightMultiple = 1.18; p.lineBreakMode = .byWordWrapping
        return NSAttributedString(string: s, attributes: [.font: font, .foregroundColor: color, .paragraphStyle: p])
    }

    func renderCurrent(_ wordIdx: Int) {
        guard cur >= 0, cur < sents.count else { return }
        let s = sents[cur]
        let font = NSFont.monospacedSystemFont(ofSize: BIG_SIZE, weight: .semibold)
        let m = NSMutableAttributedString(attributedString: attr(s.text, font: font, color: UPCOMING))
        for (k, r) in s.words.enumerated() {
            let color = k < wordIdx ? SUNG : (k == wordIdx ? ACCENT : UPCOMING)
            m.addAttribute(.foregroundColor, value: color, range: r)
        }
        s.label.attributedStringValue = m
    }

    func boundingHeight(_ a: NSAttributedString, width: CGFloat) -> CGFloat {
        let r = a.boundingRect(with: NSSize(width: width, height: .greatestFiniteMagnitude),
                               options: [.usesLineFragmentOrigin, .usesFontLeading])
        return ceil(r.height)
    }

    func relayout(animated: Bool) {
        let vw = scroll.contentSize.width
        let avail = max(80, vw - SIDE * 2)
        let big = NSFont.monospacedSystemFont(ofSize: BIG_SIZE, weight: .semibold)
        let small = NSFont.monospacedSystemFont(ofSize: SMALL_SIZE, weight: .regular)
        var y = TOP_PAD
        var frames: [NSRect] = []
        for (i, s) in sents.enumerated() {
            if i == cur { renderCurrent(max(0, lastWordIdx)) }
            else { s.label.attributedStringValue = attr(s.text, font: small, color: OTHER) }
            let used = i == cur ? big : small
            let h = boundingHeight(s.label.attributedStringValue, width: avail) + (used == big ? 4 : 0)
            frames.append(NSRect(x: SIDE, y: y, width: avail, height: h))
            y += h + GAP
        }
        let viewport = scroll.contentSize.height
        let docH = max(viewport, y + viewport * 0.5)
        docView.frame = NSRect(x: 0, y: 0, width: vw, height: docH)
        for (i, s) in sents.enumerated() {
            let target = frames[i]; let op: CGFloat = (i == cur) ? 1.0 : 0.5
            if animated {
                s.label.animator().frame = target; s.label.animator().alphaValue = op
            } else {
                s.label.frame = target; s.label.alphaValue = op
            }
        }
        centerCurrent(animated: animated, frames: frames)
    }

    func centerCurrent(animated: Bool, frames: [NSRect]) {
        guard cur >= 0, cur < frames.count, !userScrolling else { return }
        let f = frames[cur]
        let vh = scroll.contentSize.height
        var oy = f.midY - vh / 2
        oy = max(0, min(oy, max(0, docView.frame.height - vh)))
        let cv = scroll.contentView
        if animated {
            NSAnimationContext.runAnimationGroup { ctx in
                ctx.duration = 0.45; ctx.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
                cv.animator().setBoundsOrigin(NSPoint(x: 0, y: oy))
            }
        } else {
            cv.setBoundsOrigin(NSPoint(x: 0, y: oy))
        }
        scroll.reflectScrolledClipView(cv)
    }

    func buildUI() {
        let w: CGFloat = 680, h: CGFloat = 330
        panel = KeyPanel(contentRect: NSRect(x: 0, y: 0, width: w, height: h),
                         styleMask: [.titled, .closable, .resizable, .nonactivatingPanel, .fullSizeContentView],
                         backing: .buffered, defer: false)
        panel.titlebarAppearsTransparent = true
        panel.titleVisibility = .hidden
        panel.isMovableByWindowBackground = true
        panel.isOpaque = false
        panel.backgroundColor = .clear
        panel.isFloatingPanel = true
        panel.hidesOnDeactivate = false
        panel.level = .floating
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary]
        panel.delegate = self
        panel.standardWindowButton(.miniaturizeButton)?.isHidden = true
        panel.standardWindowButton(.zoomButton)?.isHidden = true
        panel.minSize = NSSize(width: 440, height: 220)

        let fx = NSVisualEffectView(frame: NSRect(x: 0, y: 0, width: w, height: h))
        fx.autoresizingMask = [.width, .height]
        fx.material = .hudWindow; fx.blendingMode = .behindWindow; fx.state = .active
        fx.wantsLayer = true
        panel.contentView = fx
        let content = fx

        let titleLabel = NSTextField(labelWithString: "say")
        titleLabel.font = NSFont.monospacedSystemFont(ofSize: 11, weight: .bold)
        titleLabel.textColor = ACCENT
        titleLabel.translatesAutoresizingMaskIntoConstraints = false
        metaLabel = NSTextField(labelWithString: "")
        metaLabel.font = NSFont.monospacedSystemFont(ofSize: 11, weight: .regular)
        metaLabel.textColor = hex("#ffffff", 0.45)
        metaLabel.alignment = .right
        metaLabel.translatesAutoresizingMaskIntoConstraints = false
        content.addSubview(titleLabel); content.addSubview(metaLabel)

        scroll = HoldScrollView()
        scroll.translatesAutoresizingMaskIntoConstraints = false
        scroll.hasVerticalScroller = false
        scroll.drawsBackground = false
        scroll.onScroll = { [weak self] in self?.userDidScroll() }
        docView = FlippedView(frame: NSRect(x: 0, y: 0, width: w, height: h))
        scroll.documentView = docView
        content.addSubview(scroll)

        progressTrack = NSView(); progressTrack.wantsLayer = true
        progressTrack.layer?.backgroundColor = hex("#ffffff", 0.08).cgColor
        progressTrack.translatesAutoresizingMaskIntoConstraints = false
        progressFill = NSView(frame: .zero); progressFill.wantsLayer = true
        progressFill.layer?.backgroundColor = ACCENT.cgColor
        progressTrack.addSubview(progressFill)
        content.addSubview(progressTrack)

        hintLabel = NSTextField(labelWithString: "space play/pause   \u{2190}\u{2192} sentence   R top   [ ] speed   esc close")
        hintLabel.font = NSFont.monospacedSystemFont(ofSize: 10, weight: .regular)
        hintLabel.textColor = hex("#ffffff", 0.40)
        hintLabel.alignment = .center
        hintLabel.translatesAutoresizingMaskIntoConstraints = false
        content.addSubview(hintLabel)

        NSLayoutConstraint.activate([
            metaLabel.trailingAnchor.constraint(equalTo: content.trailingAnchor, constant: -16),
            metaLabel.centerYAnchor.constraint(equalTo: titleLabel.centerYAnchor),

            scroll.topAnchor.constraint(equalTo: content.topAnchor, constant: 44),
            scroll.leadingAnchor.constraint(equalTo: content.leadingAnchor),
            scroll.trailingAnchor.constraint(equalTo: content.trailingAnchor),
            scroll.bottomAnchor.constraint(equalTo: hintLabel.topAnchor, constant: -8),

            hintLabel.centerXAnchor.constraint(equalTo: content.centerXAnchor),
            hintLabel.bottomAnchor.constraint(equalTo: progressTrack.topAnchor, constant: -8),
            progressTrack.leadingAnchor.constraint(equalTo: content.leadingAnchor),
            progressTrack.trailingAnchor.constraint(equalTo: content.trailingAnchor),
            progressTrack.bottomAnchor.constraint(equalTo: content.bottomAnchor),
            progressTrack.heightAnchor.constraint(equalToConstant: 3),
        ])

        // Align the "say" title to the traffic-light close button (top-left).
        if let cb = panel.standardWindowButton(.closeButton) {
            NSLayoutConstraint.activate([
                titleLabel.leadingAnchor.constraint(equalTo: cb.trailingAnchor, constant: 14),
                titleLabel.centerYAnchor.constraint(equalTo: cb.centerYAnchor),
            ])
        } else {
            NSLayoutConstraint.activate([
                titleLabel.leadingAnchor.constraint(equalTo: content.leadingAnchor, constant: 82),
                titleLabel.topAnchor.constraint(equalTo: content.topAnchor, constant: 9),
            ])
        }

        if let screen = NSScreen.main {
            let vf = screen.visibleFrame
            panel.setFrameOrigin(NSPoint(x: vf.maxX - w - 24, y: vf.minY + 24))
        }
        panel.alphaValue = 0
        panel.orderFrontRegardless()
        NSAnimationContext.runAnimationGroup { ctx in ctx.duration = 0.3; panel.animator().alphaValue = 1 }
        scheduleHintFade()

        NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak self] e in
            guard let self = self, self.panel.isKeyWindow else { return e }
            switch e.keyCode {
            case 49: self.toggle(); return nil
            case 124: self.nextS(); return nil
            case 123: self.prevS(); return nil
            case 15: self.restartTop(); return nil
            case 33: self.bumpSpeed(-15); return nil
            case 30: self.bumpSpeed(15); return nil
            case 53: self.close(); return nil
            default: return e
            }
        }
    }

    func scheduleHintFade() {
        hintLabel.alphaValue = 1
        hintFade?.invalidate()
        hintFade = Timer.scheduledTimer(withTimeInterval: 4.0, repeats: false) { [weak self] _ in
            NSAnimationContext.runAnimationGroup { ctx in ctx.duration = 0.6; self?.hintLabel.animator().alphaValue = 0 }
        }
    }

    // MARK: audio (say -> AIFF -> AVAudioPlayer). Every sentence is warmed up
    // front on a SERIAL background queue (one `say` at a time, light even for
    // long reads), so skipping anywhere is instant once warmed.
    let synthQ = DispatchQueue(label: "say.panel.synth")
    func aiffPath(_ i: Int) -> String { NSTemporaryDirectory() + "say_panel_\(i).aiff" }
    func stopPlayback() { timer?.invalidate(); timer = nil; player?.stop(); player = nil }

    func synth(_ i: Int, rate: Int, _ done: @escaping (String?) -> Void) {
        let path = aiffPath(i), text = sents[i].text, voice = voiceName
        DispatchQueue.global(qos: .userInitiated).async {
            let t = Process(); t.executableURL = URL(fileURLWithPath: "/usr/bin/say")
            var a = ["-o", path, "-r", String(rate)]; if !voice.isEmpty { a += ["-v", voice] }
            a.append(text); t.arguments = a
            do { try t.run(); t.waitUntilExit() } catch { DispatchQueue.main.async { done(nil) }; return }
            let ok = FileManager.default.fileExists(atPath: path)
            DispatchQueue.main.async { done(ok ? path : nil) }
        }
    }

    func prefetchAll() {
        prefetchGen += 1
        let pg = prefetchGen, rate = wpm, voice = voiceName
        for i in 0..<sents.count {
            let text = sents[i].text, path = aiffPath(i)
            synthQ.async { [weak self] in
                guard let self = self else { return }
                var skip = false
                DispatchQueue.main.sync {
                    if self.prefetchGen != pg || self.prefetching.contains(i) { skip = true }
                    else if let e = self.prefetched[i], e.1 == rate { skip = true }
                    else { self.prefetching.insert(i) }
                }
                if skip { return }
                let t = Process(); t.executableURL = URL(fileURLWithPath: "/usr/bin/say")
                var a = ["-o", path, "-r", String(rate)]; if !voice.isEmpty { a += ["-v", voice] }
                a.append(text); t.arguments = a
                do { try t.run(); t.waitUntilExit() }
                catch { DispatchQueue.main.async { self.prefetching.remove(i) }; return }
                let ok = FileManager.default.fileExists(atPath: path)
                DispatchQueue.main.async {
                    self.prefetching.remove(i)
                    if ok && self.prefetchGen == pg { self.prefetched[i] = (path, rate) }
                }
            }
        }
    }

    func speak(_ i: Int) {
        stopPlayback()
        if i < 0 || i >= sents.count { intendPlaying = false; return }
        cur = i; lastWordIdx = 0; intendPlaying = true
        relayout(animated: true); updateMeta()
        gen += 1; let g = gen
        if let (p, r) = prefetched[i], r == wpm {
            playFile(p, g)
        } else {
            synth(i, rate: wpm) { [weak self] p in
                guard let self = self, self.gen == g, self.intendPlaying else { return }
                if let p = p { self.prefetched[i] = (p, self.wpm); self.playFile(p, g) }
                else { self.speak(i + 1) }
            }
        }
    }

    func playFile(_ path: String, _ g: Int) {
        guard let pl = try? AVAudioPlayer(contentsOf: URL(fileURLWithPath: path)) else {
            if intendPlaying { speak(cur + 1) }; return
        }
        pl.delegate = self; player = pl; pl.play()
        timer?.invalidate()
        timer = Timer.scheduledTimer(withTimeInterval: 1.0 / 60.0, repeats: true) { [weak self] _ in
            guard let self = self, self.gen == g, let p = self.player, p.isPlaying else { return }
            let frac = p.duration > 0 ? p.currentTime / p.duration : 0
            self.updateWord(fraction: frac)
        }
    }

    func recenter(animated: Bool) {
        guard cur >= 0, cur < sents.count, !userScrolling else { return }
        let f = sents[cur].label.frame
        let vh = scroll.contentSize.height
        var oy = f.midY - vh / 2; oy = max(0, min(oy, max(0, docView.frame.height - vh)))
        let cv = scroll.contentView
        if animated {
            NSAnimationContext.runAnimationGroup { ctx in
                ctx.duration = 0.4; ctx.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
                cv.animator().setBoundsOrigin(NSPoint(x: 0, y: oy))
            }
        } else { cv.setBoundsOrigin(NSPoint(x: 0, y: oy)) }
        scroll.reflectScrolledClipView(cv)
    }

    func updateWord(fraction: Double) {
        guard cur >= 0, cur < sents.count else { return }
        let words = sents[cur].words
        if words.isEmpty { return }
        let total = Double((sents[cur].text as NSString).length)
        let target = fraction * total
        var idx = words.count - 1
        for (k, r) in words.enumerated() where Double(r.location + r.length) >= target { idx = k; break }
        if idx != lastWordIdx { lastWordIdx = idx; renderCurrent(idx) }
    }

    func updateMeta() {
        guard cur >= 0, cur < sents.count, !sents.isEmpty else { return }
        metaLabel.stringValue = "\(cur + 1)/\(sents.count)   \(wpm)wpm"
        let frac = CGFloat(cur + 1) / CGFloat(sents.count)
        NSAnimationContext.runAnimationGroup { ctx in
            ctx.duration = 0.25
            progressFill.animator().frame = NSRect(x: 0, y: 0, width: progressTrack.bounds.width * frac, height: 3)
        }
    }

    func toggle() {
        if let p = player, p.isPlaying { p.pause(); intendPlaying = false }
        else if let p = player { p.play(); intendPlaying = true }
        else { speak(cur < 0 ? startSentence : cur) }
    }
    func nextS() { speak(min(sents.count - 1, (cur < 0 ? startSentence : cur) + 1)) }
    func prevS() { speak(max(0, (cur < 0 ? startSentence : cur) - 1)) }
    func restartTop() { speak(0) }
    func bumpSpeed(_ d: Int) {
        wpm = min(300, max(100, wpm + d)); updateMeta()
        prefetchAll()  // re-warm all sentences at the new rate (old-rate clips are ignored)
        if intendPlaying { speak(cur < 0 ? startSentence : cur) }
    }
    @objc func labelClicked(_ g: NSClickGestureRecognizer) { if let v = g.view { speak(v.tag) } }
    @objc func close() { stopPlayback(); NSApp.terminate(nil) }

    func userDidScroll() {
        userScrolling = true; scheduleHintFade()
        scrollClear?.invalidate()
        // After a couple of idle seconds (no scrolling), glide back to the line
        // currently being read.
        scrollClear = Timer.scheduledTimer(withTimeInterval: 2.0, repeats: false) { [weak self] _ in
            guard let self = self else { return }
            self.userScrolling = false
            self.recenter(animated: true)
        }
    }

    func audioPlayerDidFinishPlaying(_ player: AVAudioPlayer, successfully flag: Bool) {
        if intendPlaying { speak(cur + 1) }
    }
    func windowWillClose(_ notification: Notification) { NSApp.terminate(nil) }
    func windowDidResize(_ notification: Notification) {
        DispatchQueue.main.async { [weak self] in self?.relayout(animated: false) }
    }
}

let args = CommandLine.arguments
guard args.count >= 2 else { FileHandle.standardError.write("usage: say_panel <json>\n".data(using: .utf8)!); exit(2) }
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let controller = Controller(jsonPath: args[1])
app.run()
_ = controller
