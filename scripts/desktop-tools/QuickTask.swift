// Optional macOS shortcut, independent of the packaged application.
// Run with swift scripts/desktop-tools/QuickTask.swift [dashboard-url].
// Ctrl+Option+Command+J opens a draft. No event monitoring or key logging.
import AppKit
import Carbon

private let signature: OSType = 0x43434351
private let discovery = FileManager.default.homeDirectoryForCurrentUser
    .appendingPathComponent(".claude/command-center/port.txt")

private func taskURL() -> URL? {
    let base = CommandLine.arguments.dropFirst().first ?? ProcessInfo.processInfo.environment["CCC_SERVER"]
        ?? (try? String(contentsOf: discovery, encoding: .utf8))
    guard let base, var parts = URLComponents(string: base.trimmingCharacters(in: .whitespacesAndNewlines)),
          let scheme = parts.scheme, let host = parts.host, parts.user == nil, parts.password == nil,
          scheme == "https" || (scheme == "http" && ["localhost", "127.0.0.1", "[::1]"].contains(host)) else { return nil }
    parts.queryItems = [URLQueryItem(name: "quick-task", value: "1")]
    return parts.url
}

guard let initial = taskURL() else {
    fputs("Start CCC or provide its HTTPS or loopback address.\n", stderr)
    exit(1)
}
if ProcessInfo.processInfo.environment["CCC_CHECK_SHORTCUT"] == "1" {
    print(initial.query == "quick-task=1" ? "Shortcut target ready" : "Invalid target")
    exit(0)
}
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
var type = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
let installed = InstallEventHandler(GetApplicationEventTarget(), { _, event, _ in
    var key = EventHotKeyID()
    guard GetEventParameter(event, EventParamName(kEventParamDirectObject), EventParamType(typeEventHotKeyID),
        nil, MemoryLayout<EventHotKeyID>.size, nil, &key) == noErr, key.signature == signature else {
        return OSStatus(eventNotHandledErr)
    }
    if let url = taskURL() { NSWorkspace.shared.open(url) }
    return noErr
}, 1, &type, nil, nil)
var ref: EventHotKeyRef?
guard installed == noErr,
      RegisterEventHotKey(UInt32(kVK_ANSI_J), UInt32(controlKey | optionKey | cmdKey),
                          EventHotKeyID(signature: signature, id: 1), GetApplicationEventTarget(), 0, &ref) == noErr else {
    fputs("Could not register the shortcut. It may already be in use.\n", stderr)
    exit(1)
}
app.run()
