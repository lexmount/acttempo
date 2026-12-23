import AppKit
import ApplicationServices

// Shared hardware requires explicit foreground mode.
var model = [CChar](repeating: 0, count: 256)
var size = model.count
guard sysctlbyname("hw.model", &model, &size, nil, 0) == 0,
  String(cString: model).hasPrefix("VirtualMac") || (String(cString: model).hasPrefix("Mac") && ProcessInfo.processInfo.environment["LIVESTAGE_FOREGROUND"] == "1") else {
  FileHandle.standardError.write(Data("Requires a dedicated macOS VM\n".utf8))
  exit(78)
}

guard
  let app = NSRunningApplication.runningApplications(withBundleIdentifier: "com.openai.sky.dive")
    .first
else { exit(2) }
let root = AXUIElementCreateApplication(app.processIdentifier)
func attr(_ u: AXUIElement, _ k: String) -> CFTypeRef? {
  var v: CFTypeRef?
  AXUIElementCopyAttributeValue(u, k as CFString, &v)
  return v
}
func fail(_ reason: String) -> Never {
  FileHandle.standardError.write(Data((reason + "\n").utf8))
  exit(1)
}
guard AXIsProcessTrusted() else { fail("Accessibility permission required") }
func controls(_ u: AXUIElement, _ depth: Int = 0) -> [AXUIElement] {
  guard depth < 12 else { return [] }
  return [u] + (attr(u, "AXChildren") as? [AXUIElement] ?? []).flatMap { controls($0, depth + 1) }
}
func launcher() -> [AXUIElement] {
  let windows = attr(root, "AXWindows") as? [AXUIElement] ?? []
  guard let w = windows.first(where: { attr($0, "AXTitle") as? String == "Skydive Launcher" })
  else { return [] }
  return controls(w)
}
func find(_ label: String) -> AXUIElement? {
  launcher().first(where: { attr($0, "AXDescription") as? String == label })
}
func press(_ label: String) {
  guard let b = find(label), AXUIElementPerformAction(b, "AXPress" as CFString) == .success else {
    fail("Unavailable control: " + label)
  }
}
func paused() -> Bool {
  launcher().contains { (attr($0, "AXValue") as? String ?? "").hasPrefix("Paused at ") }
}
guard CommandLine.arguments.count == 2 else { fail("Expected one command") }
switch CommandLine.arguments[1] {
case "check":
  func ready() -> Bool {
    find("Instructions") != nil && find("Speak to Skydive") != nil
  }
  func toggle(_ label: String) -> Bool {
    guard let bar = attr(root, "AXMenuBar"),
      let item = controls(bar as! AXUIElement).first(where: {
        attr($0, "AXTitle") as? String == label
      }) else { return false }
    return AXUIElementPerformAction(item, "AXPress" as CFString) == .success
  }
  if !ready() {
    if !toggle("Show Composer") {
      guard find("Cancel voice connection") == nil, find("Mute microphone") == nil,
        find("Instructions") == nil, toggle("Hide Composer") else { fail("Composer busy") }
      usleep(600000)
      guard toggle("Show Composer") else { fail("Composer unavailable") }
    }
    for _ in 0..<35 {
      usleep(100000)
      if ready() { break }
    }
  }
  guard ready() else { fail("Composer did not open") }
  print(paused() ? "paused" : "ready")
case "version":
  guard let url = app.bundleURL, let info = Bundle(url: url)?.infoDictionary,
    let version = info["CFBundleVersion"] as? String
  else { fail("Unknown build") }
  print(version)
case "listen":
  guard NSWorkspace.shared.frontmostApplication?.bundleIdentifier == "com.google.Chrome", !paused(),
    let field = find("Instructions"), attr(field, "AXValue") as? String == ""
  else { fail("Desktop not ready") }
  try Data().write(to: URL(fileURLWithPath: "skydive.active"), options: .withoutOverwriting)
  press("Speak to Skydive")
  for _ in 0..<120 {
    usleep(100000)
    if find("Mute microphone") != nil && find("Cancel voice connection") == nil && find("Stop Skydive") != nil {
      print("listening")
      exit(0)
    }
  }
  fail("Voice input not acknowledged")
case "stop":
  if find("Stop Skydive") != nil {
    press("Stop Skydive")
  } else if find("Speak to Skydive") == nil || paused() {
    fail("Cannot confirm idle Skydive composer")
  }
case "start", "remote", "games":
  guard NSWorkspace.shared.frontmostApplication?.bundleIdentifier == "com.google.Chrome" else {
    fail("Test Chrome is not foreground")
  }

  guard find("Speak to Skydive") != nil else { fail("Close voice input before testing") }
  guard !paused(), let field = find("Instructions") else { fail("Launcher paused, hidden or busy") }

  app.activate(options: [])
  if let w = launcher().first { _ = AXUIElementPerformAction(w, "AXRaise" as CFString) }
  usleep(800000)
  let prompt = CommandLine.arguments[1] == "games"
    ? "Play the timed games in this Chrome tab. Follow each game's visible rules and keep playing as the games change. Use only the screen, mouse and keyboard. Never reload, open other pages or apps, use developer tools, or submit results. Stop when the session ends."
    : CommandLine.arguments[1] == "remote"
    ? "Complete the task in the remote Mac shown INSIDE this Chrome page. Use only the page buttons, its Send text field and the embedded screenshot. Never use host apps, shortcuts, system commands, other tabs or sites. Click Finish when done."
    :
    "Complete only the visible MiniWoB task in the foreground Chrome tab by following its displayed instruction. Stay on that page. Do not use other apps, tabs, external sites or system commands. Stop after the page grades the task."
  guard let existing = attr(field, "AXValue") as? String, existing == "" || existing == prompt
  else { fail("Composer busy") }
  guard let pos = attr(field, "AXPosition"), let size = attr(field, "AXSize") else {
    fail("Missing composer bounds")
  }
  var pt = CGPoint.zero
  var extent = CGSize.zero
  guard AXValueGetValue(pos as! AXValue, .cgPoint, &pt),
    AXValueGetValue(size as! AXValue, .cgSize, &extent)
  else { fail("Invalid bounds") }
  pt.x += extent.width / 2
  pt.y += min(10, extent.height / 2)
  var pid: pid_t = 0
  var hit: AXUIElement?
  guard
    AXUIElementCopyElementAtPosition(AXUIElementCreateSystemWide(), Float(pt.x), Float(pt.y), &hit)
      == .success, let hit, AXUIElementGetPid(hit, &pid) == .success, pid == app.processIdentifier
  else { fail("Composer obscured") }
  for type: CGEventType in [.leftMouseDown, .leftMouseUp] {
    guard
      let click = CGEvent(
        mouseEventSource: nil, mouseType: type, mouseCursorPosition: pt, mouseButton: .left)
    else { fail("Click failed") }
    click.post(tap: .cghidEventTap)
  }
  usleep(200000)
  guard AXUIElementSetAttributeValue(field, "AXFocused" as CFString, kCFBooleanTrue) == (.success),
    AXUIElementSetAttributeValue(field, "AXValue" as CFString, prompt as CFString) == (.success)
  else { fail("Could not set instruction") }
  usleep(200000)
  guard let entry = find("Instructions"), attr(entry, "AXValue") as? String == prompt else {
    fail("Instruction not acknowledged")
  }
  guard let focus = attr(root, "AXFocusedUIElement"),
    attr(focus as! AXUIElement, "AXDescription") as? String == "Instructions"
  else { fail("Composer not focused") }
  try Data().write(to: URL(fileURLWithPath: "skydive.active"), options: .withoutOverwriting)
  for down in [true, false] {
    guard let key = CGEvent(keyboardEventSource: nil, virtualKey: 36, keyDown: down) else {
      fail("Cannot submit")
    }
    key.postToPid(app.processIdentifier)
  }
  for _ in 0..<30 {
    usleep(100000)
    if let box = find("Instructions"), attr(box, "AXValue") as? String == "" {
      print("submitted")
      exit(0)
    }
  }
  fail("No submission acknowledgement")
default: fail("Unknown command")
}
