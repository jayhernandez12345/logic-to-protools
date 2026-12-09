import AppKit
import Foundation

/// What the Python engine reports back when a song is converted.
struct ConversionResult: Decodable {
    struct Tempo: Decodable {
        let bar_tick: Double
        let bpm: Double
    }
    let project: String
    let folder: String
    let aaf: String
    let midi: String
    let report: String
    let tracks: [String]
    let pro_tools_tracks: Int
    let clips: Int
    let sample_rate: Int
    let frame_rate: String
    let frame_rate_guessed: Bool
    let start: String
    let tempo: [Tempo]
    let midi_tracks: [String]
    let missing_files: [String]
    let problems: [String]

    var sampleRateText: String {
        let k = Double(sample_rate) / 1000
        return k == k.rounded() ? String(format: "%.0f kHz", k) : String(format: "%.1f kHz", k)
    }
    var tempoText: String {
        guard let first = tempo.first else { return "" }
        let bpm = first.bpm == first.bpm.rounded() ? String(format: "%.0f", first.bpm) : String(format: "%.2f", first.bpm)
        return tempo.count > 1 ? "\(bpm) BPM (with \(tempo.count - 1) tempo change\(tempo.count > 2 ? "s" : ""))" : "\(bpm) BPM"
    }
    var startText: String {
        // "01:00:00:00.00" -> "01:00:00:00"
        if let dot = start.lastIndex(of: "."), start[start.index(after: dot)...] == "00" {
            return String(start[..<dot])
        }
        return start
    }
}

enum Phase {
    case start
    case working
    case done(ConversionResult)
    case failed(message: String, details: String)
    case needsPython
}

final class Converter: ObservableObject {
    static let shared = Converter()

    @Published var phase: Phase = .start
    @Published var songName = ""
    @Published var fraction: Double = 0
    @Published var status = ""
    @Published var saveFolder: URL? = nil          // nil = next to the song
    @Published var savedToDesktopInstead = false
    @Published var canRetry = false

    private var process: Process?
    private var buffer = Data()
    private var errorText = ""
    private var finished = false
    private var lastSong: URL?

    // MARK: - Finding Python

    private var cachedPython: String?

    func findPython() -> String? {
        if let p = cachedPython { return p }
        var candidates: [String] = []
        let fm = FileManager.default
        let frameworks = "/Library/Frameworks/Python.framework/Versions"
        if let versions = try? fm.contentsOfDirectory(atPath: frameworks) {
            for v in versions.sorted(by: >) where v.first?.isNumber == true {
                candidates.append("\(frameworks)/\(v)/bin/python3")
            }
        }
        candidates += ["/opt/homebrew/bin/python3", "/usr/local/bin/python3"]
        if developerToolsInstalled() { candidates.append("/usr/bin/python3") }
        for c in candidates where fm.isExecutableFile(atPath: c) {
            if run(c, ["-c", "import sys, wave, plistlib; sys.exit(0 if sys.version_info >= (3, 8) else 1)"]) == 0 {
                cachedPython = c
                return c
            }
        }
        return nil
    }

    func developerToolsInstalled() -> Bool {
        run("/usr/bin/xcode-select", ["-p"]) == 0
    }

    func installDeveloperTools() {
        _ = run("/usr/bin/xcode-select", ["--install"])
    }

    func recheckPython() {
        cachedPython = nil
        if findPython() != nil {
            if let s = lastSong { start(song: s) } else { phase = .start }
        }
    }

    @discardableResult
    private func run(_ path: String, _ args: [String]) -> Int32 {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: path)
        p.arguments = args
        p.standardOutput = FileHandle.nullDevice
        p.standardError = FileHandle.nullDevice
        do { try p.run() } catch { return -1 }
        p.waitUntilExit()
        return p.terminationStatus
    }

    // MARK: - Choosing a song

    /// Accepts a .logicx song, or a folder that contains one.
    func resolveSong(_ url: URL) -> URL? {
        if url.pathExtension.lowercased() == "logicx" { return url }
        var isDir: ObjCBool = false
        guard FileManager.default.fileExists(atPath: url.path, isDirectory: &isDir), isDir.boolValue else { return nil }
        let keys: [URLResourceKey] = [.contentModificationDateKey]
        guard let e = FileManager.default.enumerator(at: url, includingPropertiesForKeys: keys,
                                                     options: [.skipsHiddenFiles, .skipsPackageDescendants]) else { return nil }
        var found: [URL] = []
        for case let u as URL in e {
            if e.level > 3 { e.skipDescendants() }
            if u.pathExtension.lowercased() == "logicx" { found.append(u) }
        }
        return found.max { a, b in
            let da = (try? a.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast
            let db = (try? b.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? .distantPast
            return da < db
        }
    }

    // MARK: - Converting

    func start(song input: URL) {
        if case .working = phase { return }
        guard let song = resolveSong(input) else {
            lastSong = nil
            canRetry = false
            phase = .failed(message: "“\(input.lastPathComponent)” isn’t a Logic Pro song.\n\nPlease choose a file that ends in “.logicx”. That’s the file you open in Logic.",
                            details: input.path)
            return
        }
        lastSong = song
        canRetry = true
        guard let python = findPython() else {
            phase = .needsPython
            return
        }
        guard let engine = Bundle.main.resourceURL?.appendingPathComponent("engine"),
              FileManager.default.fileExists(atPath: engine.appendingPathComponent("logic2pt").path) else {
            phase = .failed(message: "The app is missing some of its parts. Please download it again.", details: "engine folder not found")
            return
        }

        var parent = saveFolder ?? song.deletingLastPathComponent()
        savedToDesktopInstead = false
        if !FileManager.default.isWritableFile(atPath: parent.path) {
            parent = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Desktop")
            savedToDesktopInstead = true
        }

        songName = song.deletingPathExtension().lastPathComponent
        fraction = 0.02
        status = "Reading your Logic song…"
        buffer = Data()
        errorText = ""
        finished = false
        phase = .working

        let p = Process()
        p.executableURL = URL(fileURLWithPath: python)
        p.arguments = ["-m", "logic2pt", "--app", song.path, parent.path]
        var env = ProcessInfo.processInfo.environment
        env["PYTHONPATH"] = engine.path
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONNOUSERSITE"] = "1"
        env["PYTHONIOENCODING"] = "utf-8"
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
        p.environment = env

        let out = Pipe()
        let err = Pipe()
        p.standardOutput = out
        p.standardError = err
        out.fileHandleForReading.readabilityHandler = { [weak self] h in
            let data = h.availableData
            guard !data.isEmpty else { return }
            DispatchQueue.main.async { self?.receive(data) }
        }
        err.fileHandleForReading.readabilityHandler = { [weak self] h in
            let data = h.availableData
            guard !data.isEmpty, let s = String(data: data, encoding: .utf8) else { return }
            DispatchQueue.main.async { self?.errorText += s }
        }
        p.terminationHandler = { [weak self] proc in
            DispatchQueue.main.async {
                out.fileHandleForReading.readabilityHandler = nil
                err.fileHandleForReading.readabilityHandler = nil
                if let rest = try? out.fileHandleForReading.readToEnd(), !rest.isEmpty { self?.receive(rest) }
                self?.processEnded(status: proc.terminationStatus)
            }
        }
        do {
            try p.run()
            process = p
        } catch {
            phase = .failed(message: "The converter couldn’t start.", details: error.localizedDescription)
        }
    }

    private func receive(_ data: Data) {
        buffer.append(data)
        while let nl = buffer.firstIndex(of: 0x0A) {
            let line = buffer.subdata(in: buffer.startIndex..<nl)
            buffer.removeSubrange(buffer.startIndex...nl)
            handle(line)
        }
    }

    private struct Event: Decodable {
        let event: String
        let stage: String?
        let done: Int?
        let total: Int?
        let message: String?
        let details: String?
        let result: ConversionResult?
    }

    private func handle(_ line: Data) {
        guard let ev = try? JSONDecoder().decode(Event.self, from: line) else { return }
        switch ev.event {
        case "progress":
            let done = Double(ev.done ?? 0), total = Double(max(ev.total ?? 1, 1))
            switch ev.stage ?? "" {
            case "read":
                fraction = 0.03; status = "Reading your Logic song…"
            case "copy", "audio":
                fraction = 0.05 + 0.85 * done / total
                let n = min(Int(done) + 1, Int(total))
                status = "Copying the audio (\(n) of \(Int(total)))…"
            case "session":
                fraction = 0.93; status = "Making the Pro Tools session…"
            case "done":
                fraction = 1; status = "Finished!"
            default: break
            }
        case "done":
            if let r = ev.result {
                finished = true
                phase = .done(r)
            }
        case "error":
            finished = true
            phase = .failed(message: friendly(ev.message ?? "Something went wrong."), details: ev.details ?? "")
        default: break
        }
    }

    private func processEnded(status: Int32) {
        process = nil
        if !finished {
            phase = .failed(message: "The converter stopped unexpectedly.",
                            details: errorText.isEmpty ? "exit status \(status)" : errorText)
        }
    }

    private func friendly(_ message: String) -> String {
        let m = message.lowercased()
        if m.contains("no space") { return "Your disk is full. Free up some space and try again." }
        if m.contains("permission denied") || m.contains("operation not permitted") {
            return "The app wasn’t allowed to save there. Click “Change…” on the first screen and pick another place, like your Desktop."
        }
        if m.contains("not a logic projectdata") || m.contains("alternatives folder") || m.contains("projectdata found") {
            return "This Logic song couldn’t be read. Open it in Logic, save it once, and try again."
        }
        return message
    }

    func reset() {
        phase = .start
        fraction = 0
        status = ""
    }

    func retry() {
        if let s = lastSong { phase = .start; start(song: s) } else { reset() }
    }

    func cancel() {
        process?.terminate()
        finished = true
        reset()
    }
}
