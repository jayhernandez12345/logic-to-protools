import AppKit
import SwiftUI

final class AppDelegate: NSObject, NSApplicationDelegate {
    /// A song dropped on the app icon, or opened with "Open With".
    func application(_ application: NSApplication, open urls: [URL]) {
        if let url = urls.first {
            Converter.shared.start(song: url)
        }
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        true
    }
}

@main
struct LogicToProToolsApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) var appDelegate
    @StateObject private var converter = Converter.shared

    var body: some Scene {
        Window("Logic to Pro Tools", id: "main") {
            ContentView()
                .environmentObject(converter)
                .frame(width: 760, height: 660)
        }
        .windowResizability(.contentSize)
        .commands {
            CommandGroup(replacing: .newItem) {}
            CommandGroup(replacing: .help) {
                Button("How to Open a Song in Pro Tools") {
                    NSWorkspace.shared.open(URL(string: "https://github.com/jayhernandez12345/logic-to-protools/blob/main/docs/HOW_TO_USE.md")!)
                }
            }
        }
    }
}
