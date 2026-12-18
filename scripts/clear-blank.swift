// Recover a stray newline left by a stopped native trial on the dedicated desktop.
import AppKit
import ApplicationServices

// Refuse shared hardware before accessing windows or posting input.
var model = [CChar](repeating: 0, count: 256)
var size = model.count
guard sysctlbyname("hw.model", &model, &size, nil, 0) == 0,
  String(cString: model).hasPrefix("VirtualMac") else {
  FileHandle.standardError.write(Data("Requires a dedicated macOS VM\n".utf8))
  exit(78)
}

guard
  let app = NSRunningApplication.runningApplications(withBundleIdentifier: "com.openai.sky.dive")
    .first, AXIsProcessTrusted()
else { exit(2) }
func attr(_ u: AXUIElement, _ k: String) -> CFTypeRef? {
  var v: CFTypeRef?
  AXUIElementCopyAttributeValue(u, k as CFString, &v)
  return v
}
func clear(_ u: AXUIElement, _ depth: Int = 0) {
  guard depth < 12 else { return }
  if attr(u, "AXRole") as? String == "AXTextArea",
    attr(u, "AXDescription") as? String == "Instructions",
    let value = attr(u, "AXValue") as? String
  {
    if value.isEmpty { exit(0) }
    guard value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { exit(3) }
    guard AXUIElementSetAttributeValue(u, "AXValue" as CFString, "" as CFString) == .success else {
      exit(4)
    }
    guard attr(u, "AXValue") as? String == "" else { exit(4) }
    exit(0)
  }
  for child in attr(u, "AXChildren") as? [AXUIElement] ?? [] { clear(child, depth + 1) }
}
let root = AXUIElementCreateApplication(app.processIdentifier)
for w in attr(root, "AXWindows") as? [AXUIElement] ?? []
where attr(w, "AXTitle") as? String == "Skydive Launcher" { clear(w) }
exit(5)
