import AppKit
import SwiftUI
import UniformTypeIdentifiers

// Big, calm, one-thing-at-a-time screens.

private let bodySize: CGFloat = 19

struct ContentView: View {
    @EnvironmentObject var converter: Converter

    var body: some View {
        ZStack {
            Color(nsColor: .windowBackgroundColor).ignoresSafeArea()
            switch converter.phase {
            case .start: StartView()
            case .working: WorkingView()
            case .done(let r): DoneView(result: r)
            case .failed(let message, let details): FailedView(message: message, details: details)
            case .needsPython: NeedsPythonView()
            }
        }
        .padding(36)
    }
}

// MARK: - Start

struct StartView: View {
    @EnvironmentObject var converter: Converter
    @State private var targeted = false
    @State private var showHelp = false

    var body: some View {
        VStack(spacing: 22) {
            VStack(spacing: 6) {
                Text("Logic  →  Pro Tools")
                    .font(.system(size: 38, weight: .bold))
                Text("Turn your Logic song into a Pro Tools session.")
                    .font(.system(size: 21))
                    .foregroundStyle(.secondary)
            }

            dropZone

            Button(action: chooseSong) {
                Text("Choose a Logic Song…")
                    .font(.system(size: 22, weight: .semibold))
                    .padding(.horizontal, 26).padding(.vertical, 10)
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.large)
            .keyboardShortcut(.defaultAction)

            Spacer(minLength: 0)

            VStack(spacing: 8) {
                HStack(spacing: 8) {
                    Image(systemName: "folder")
                    if let f = converter.saveFolder {
                        Text("The Pro Tools files will be saved in “\(f.lastPathComponent)”.")
                        Button("Change…", action: chooseFolder)
                        Button("Reset") { converter.saveFolder = nil }
                    } else {
                        Text("The Pro Tools files will be saved next to your Logic song.")
                        Button("Change…", action: chooseFolder)
                    }
                }
                HStack(spacing: 14) {
                    Label("Your Logic song is never changed.", systemImage: "lock")
                    Button("How does this work?") { showHelp = true }
                        .buttonStyle(.link)
                }
                .foregroundStyle(.secondary)
            }
            .font(.system(size: 15))
        }
        .sheet(isPresented: $showHelp) { HelpView() }
    }

    private var dropZone: some View {
        RoundedRectangle(cornerRadius: 22)
            .strokeBorder(style: StrokeStyle(lineWidth: 3, dash: [12, 8]))
            .foregroundStyle(targeted ? Color.accentColor : Color.secondary.opacity(0.5))
            .background(RoundedRectangle(cornerRadius: 22)
                .fill(targeted ? Color.accentColor.opacity(0.12) : Color.secondary.opacity(0.06)))
            .overlay(
                VStack(spacing: 14) {
                    Image(systemName: "arrow.down.doc")
                        .font(.system(size: 64, weight: .light))
                        .foregroundStyle(targeted ? Color.accentColor : .secondary)
                    Text("Drag your Logic song here")
                        .font(.system(size: 26, weight: .semibold))
                    Text("(the file that ends in .logicx)")
                        .font(.system(size: 16))
                        .foregroundStyle(.secondary)
                }
            )
            .frame(height: 250)
            .onDrop(of: [UTType.fileURL], isTargeted: $targeted) { providers in
                guard let p = providers.first else { return false }
                _ = p.loadObject(ofClass: URL.self) { url, _ in
                    if let url = url { DispatchQueue.main.async { converter.start(song: url) } }
                }
                return true
            }
            .onTapGesture(perform: chooseSong)
    }

    private func chooseSong() {
        let panel = NSOpenPanel()
        panel.title = "Choose your Logic song"
        panel.message = "Pick the Logic song you want to open in Pro Tools (it ends in .logicx)."
        panel.prompt = "Use This Song"
        panel.canChooseFiles = true
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = false
        panel.treatsFilePackagesAsDirectories = false
        if let t = UTType(filenameExtension: "logicx") {
            panel.allowedContentTypes = [t, .folder]
        }
        if panel.runModal() == .OK, let url = panel.url {
            converter.start(song: url)
        }
    }

    private func chooseFolder() {
        let panel = NSOpenPanel()
        panel.title = "Where should the Pro Tools files go?"
        panel.prompt = "Save Here"
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.canCreateDirectories = true
        if panel.runModal() == .OK, let url = panel.url {
            converter.saveFolder = url
        }
    }
}

// MARK: - Working

struct WorkingView: View {
    @EnvironmentObject var converter: Converter

    var body: some View {
        VStack(spacing: 26) {
            Spacer()
            Image(systemName: "waveform")
                .font(.system(size: 70, weight: .light))
                .foregroundStyle(Color.accentColor)
                .symbolEffectPulseIfAvailable()
            Text("Converting “\(converter.songName)”")
                .font(.system(size: 30, weight: .bold))
                .multilineTextAlignment(.center)
            ProgressView(value: converter.fraction)
                .progressViewStyle(.linear)
                .scaleEffect(x: 1, y: 2.2, anchor: .center)
                .frame(maxWidth: 520)
            Text(converter.status)
                .font(.system(size: bodySize))
            Text("Please wait. This usually takes less than a minute.")
                .font(.system(size: 16))
                .foregroundStyle(.secondary)
            Spacer()
            Button("Cancel") { converter.cancel() }
                .controlSize(.large)
        }
    }
}

private extension View {
    @ViewBuilder func symbolEffectPulseIfAvailable() -> some View {
        if #available(macOS 14.0, *) {
            self.symbolEffect(.pulse)
        } else {
            self
        }
    }
}

// MARK: - Done

struct DoneView: View {
    @EnvironmentObject var converter: Converter
    let result: ConversionResult
    @State private var showSteps = false

    var body: some View {
        VStack(spacing: 18) {
            Image(systemName: "checkmark.circle.fill")
                .font(.system(size: 76))
                .foregroundStyle(.green)
            Text("Done! “\(result.project)” is ready for Pro Tools.")
                .font(.system(size: 28, weight: .bold))
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)

            VStack(alignment: .leading, spacing: 6) {
                fact("music.note.list", result.tracks.count == 1 ? "1 track, with its volume and pan" : "\(result.tracks.count) tracks, with their volume and pan")
                fact("metronome", "Tempo: \(result.tempoText)")
                fact("clock", "Starts at \(result.startText)  ·  \(result.sampleRateText)  ·  \(result.frame_rate) fps")
                if converter.savedToDesktopInstead {
                    fact("info.circle", "Saved on your Desktop (the song’s folder couldn’t be written to).")
                }
            }
            .font(.system(size: bodySize))

            if !notes.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    Label("Good to know", systemImage: "lightbulb")
                        .font(.system(size: 17, weight: .semibold))
                    ForEach(notes, id: \.self) { n in
                        Text("•  " + n).fixedSize(horizontal: false, vertical: true)
                    }
                }
                .font(.system(size: 15))
                .padding(14)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 12).fill(Color.orange.opacity(0.10)))
            }

            Spacer(minLength: 0)

            Button(action: showFiles) {
                Label("Show My Pro Tools Files", systemImage: "folder")
                    .font(.system(size: 22, weight: .semibold))
                    .padding(.horizontal, 24).padding(.vertical, 8)
            }
            .buttonStyle(.borderedProminent)
            .controlSize(.large)
            .keyboardShortcut(.defaultAction)

            HStack(spacing: 16) {
                Button(action: { showSteps = true }) {
                    Label("How to Open It in Pro Tools", systemImage: "list.number")
                        .font(.system(size: 18))
                        .padding(.vertical, 4)
                }
                .controlSize(.large)
                Button(action: { converter.reset() }) {
                    Text("Convert Another Song").font(.system(size: 18)).padding(.vertical, 4)
                }
                .controlSize(.large)
            }
        }
        .sheet(isPresented: $showSteps) { StepsView(result: result) }
        .onAppear {
            // show the steps automatically the first time
            if !UserDefaults.standard.bool(forKey: "shownStepsOnce") {
                UserDefaults.standard.set(true, forKey: "shownStepsOnce")
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) { showSteps = true }
            }
        }
    }

    private var notes: [String] {
        var n: [String] = []
        if !result.midi_tracks.isEmpty {
            n.append("MIDI and instrument tracks can’t come across (\(list(result.midi_tracks))). In Logic, bounce them to audio first, then convert again.")
        }
        if !result.missing_files.isEmpty {
            n.append("Some audio couldn’t be found, so it was left out: \(list(result.missing_files)).")
        }
        if result.frame_rate_guessed {
            n.append("Check the frame rate in Logic (File › Project Settings › Synchronization). It may not be \(result.frame_rate) fps.")
        }
        n.append("Plug-ins, effects and sends don’t come across. Add them again in Pro Tools.")
        return n
    }

    private func list(_ items: [String]) -> String {
        items.count <= 4 ? items.joined(separator: ", ") : items.prefix(4).joined(separator: ", ") + " and \(items.count - 4) more"
    }

    private func fact(_ icon: String, _ text: String) -> some View {
        Label(text, systemImage: icon)
    }

    private func showFiles() {
        NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: result.aaf)])
    }
}

// MARK: - Steps for Pro Tools

struct StepsView: View {
    @Environment(\.dismiss) var dismiss
    let result: ConversionResult?

    var body: some View {
        VStack(alignment: .leading, spacing: 18) {
            Text("Opening your song in Pro Tools")
                .font(.system(size: 28, weight: .bold))
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    step(1, "Open Pro Tools and make a **new session**.",
                         result.map { "Set the **Sample Rate to \($0.sampleRateText)** and, in Session Setup, the **Timecode Rate to \($0.frame_rate) fps**." }
                         ?? "Use the same sample rate and frame rate as your Logic song.")
                    step(2, "Click **File › Import › Session Data…**",
                         "Pick **\(result.map { URL(fileURLWithPath: $0.aaf).lastPathComponent } ?? "your song.aaf")**. It’s in the folder named “\(result.map { URL(fileURLWithPath: $0.folder).lastPathComponent } ?? "Song (Pro Tools)")”.")
                    step(3, "A window with options appears.",
                         "If you see choices for **volume** and **pan automation**, tick them. Then click **OK**. Your tracks appear.")
                    step(4, "Click **File › Import › MIDI…**",
                         "Pick **\(result.map { URL(fileURLWithPath: $0.midi).lastPathComponent } ?? "your song tempo map.mid")** and tick **“Import tempo map from MIDI file”**. This gives Pro Tools the same tempo as Logic.")
                    step(5, "Press **Play**. 🎵", "Your song plays like it did in Logic, just without the plug-ins and effects.")
                }
                .padding(.trailing, 8)
            }
            HStack {
                Text("Tip: keep the “Audio Files” folder next to the .aaf file.")
                    .font(.system(size: 14)).foregroundStyle(.secondary)
                Spacer()
                Button(action: { dismiss() }) { Text("Got It").font(.system(size: 17)).padding(.horizontal, 10).padding(.vertical, 3) }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.large)
                    .keyboardShortcut(.defaultAction)
            }
        }
        .padding(32)
        .frame(width: 680, height: 600)
    }

    private func step(_ n: Int, _ title: String, _ detail: String) -> some View {
        HStack(alignment: .top, spacing: 16) {
            Text("\(n)")
                .font(.system(size: 22, weight: .bold))
                .foregroundStyle(.white)
                .frame(width: 42, height: 42)
                .background(Circle().fill(Color.accentColor))
            VStack(alignment: .leading, spacing: 4) {
                Text(.init(title)).font(.system(size: 20, weight: .semibold))
                Text(.init(detail)).font(.system(size: 17)).fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}

// MARK: - Help

struct HelpView: View {
    @Environment(\.dismiss) var dismiss
    @State private var showSteps = false

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            Text("How does this work?").font(.system(size: 28, weight: .bold))
            Text("Give it your Logic song. It makes a folder of files that Pro Tools can open, with your tracks, audio, volume, pan and tempo already in place. Your Logic song is only read, never changed. You don’t need Logic open.")
                .font(.system(size: 18))
                .fixedSize(horizontal: false, vertical: true)
            HStack(alignment: .top, spacing: 24) {
                VStack(alignment: .leading, spacing: 6) {
                    Label("Comes across", systemImage: "checkmark.circle.fill").foregroundStyle(.green)
                        .font(.system(size: 18, weight: .semibold))
                    ForEach(["Every audio track and recording", "Where each part starts and stops", "Volume and pan of each track",
                             "Volume and pan changes (automation)", "Tempo and tempo changes", "The song’s start time"], id: \.self) {
                        Text("•  " + $0).fixedSize(horizontal: false, vertical: true)
                    }
                }
                VStack(alignment: .leading, spacing: 6) {
                    Label("Redo in Pro Tools", systemImage: "arrow.uturn.backward.circle.fill").foregroundStyle(.orange)
                        .font(.system(size: 18, weight: .semibold))
                    ForEach(["Plug-ins and effects", "Sends and buses", "MIDI and instrument tracks (bounce them to audio first)",
                             "Fades", "Markers and colours"], id: \.self) {
                        Text("•  " + $0).fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
            .font(.system(size: 17))
            Text("Stereo tracks arrive as two tracks, “L” and “R”.")
                .font(.system(size: 15)).foregroundStyle(.secondary)
            Spacer()
            HStack {
                Button(action: { showSteps = true }) {
                    Text("How to open it in Pro Tools").font(.system(size: 17)).padding(.vertical, 3)
                }
                .controlSize(.large)
                Spacer()
                Button(action: { dismiss() }) { Text("Close").font(.system(size: 17)).padding(.horizontal, 10).padding(.vertical, 3) }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.large)
                    .keyboardShortcut(.defaultAction)
            }
        }
        .padding(32)
        .frame(width: 680, height: 560)
        .sheet(isPresented: $showSteps) { StepsView(result: nil) }
    }
}

// MARK: - Problems

struct FailedView: View {
    @EnvironmentObject var converter: Converter
    let message: String
    let details: String
    @State private var showDetails = false

    var body: some View {
        VStack(spacing: 20) {
            Spacer(minLength: 0)
            Image(systemName: "exclamationmark.triangle.fill")
                .font(.system(size: 64))
                .foregroundStyle(.orange)
            Text("Sorry, that didn’t work.")
                .font(.system(size: 30, weight: .bold))
            Text(message)
                .font(.system(size: bodySize))
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: 560)
            HStack(spacing: 16) {
                Button(action: { converter.reset() }) {
                    Text("Start Over").font(.system(size: 20, weight: .semibold)).padding(.horizontal, 18).padding(.vertical, 6)
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .keyboardShortcut(.defaultAction)
                if converter.canRetry {
                    Button(action: { converter.retry() }) {
                        Text("Try Again").font(.system(size: 20)).padding(.horizontal, 18).padding(.vertical, 6)
                    }
                    .controlSize(.large)
                }
            }
            Spacer(minLength: 0)
            if !details.isEmpty {
                DisclosureGroup("Technical details (for someone helping you)", isExpanded: $showDetails) {
                    ScrollView {
                        Text(details).font(.system(size: 12, design: .monospaced))
                            .textSelection(.enabled)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .frame(height: 120)
                    Button("Copy Details") {
                        NSPasteboard.general.clearContents()
                        NSPasteboard.general.setString(details, forType: .string)
                    }
                }
                .font(.system(size: 14))
            }
        }
    }
}

struct NeedsPythonView: View {
    @EnvironmentObject var converter: Converter

    var body: some View {
        VStack(spacing: 20) {
            Spacer(minLength: 0)
            Image(systemName: "puzzlepiece.extension.fill")
                .font(.system(size: 64))
                .foregroundStyle(Color.accentColor)
            Text("One more thing is needed")
                .font(.system(size: 30, weight: .bold))
            Text("This app uses a free helper from Apple called the **Command Line Tools**. You only install it once.")
                .font(.system(size: bodySize))
                .multilineTextAlignment(.center)
                .frame(maxWidth: 560)
            VStack(alignment: .leading, spacing: 10) {
                Text("1.  Click **Install the Helper** below.")
                Text("2.  In Apple’s window, click **Install**, then **Agree**.")
                Text("3.  Wait until it says it’s finished (a few minutes).")
                Text("4.  Come back here and click **Check Again**.")
            }
            .font(.system(size: 18))
            HStack(spacing: 16) {
                Button(action: { converter.installDeveloperTools() }) {
                    Text("Install the Helper").font(.system(size: 20, weight: .semibold)).padding(.horizontal, 18).padding(.vertical, 6)
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                Button(action: { converter.recheckPython() }) {
                    Text("Check Again").font(.system(size: 20)).padding(.horizontal, 18).padding(.vertical, 6)
                }
                .controlSize(.large)
            }
            Button("Back") { converter.reset() }.buttonStyle(.link)
            Spacer(minLength: 0)
        }
    }
}
