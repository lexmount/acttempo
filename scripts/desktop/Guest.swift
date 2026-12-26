// Runs only in a disposable macOS guest. Never install this helper on the host.
import AppKit
import CoreGraphics
import Foundation

// Refuse shared hardware before accessing windows or posting input.
var model = [CChar](repeating: 0, count: 256)
var size = model.count
guard sysctlbyname("hw.model", &model, &size, nil, 0) == 0,
  String(cString: model).hasPrefix("VirtualMac") else {
  FileHandle.standardError.write(Data("Requires a dedicated macOS VM\n".utf8))
  exit(78)
}

func key(_ code: UInt16, _ flags: CGEventFlags = [], _ value: String = "") {
  for down in [true, false] {
    guard let event = CGEvent(keyboardEventSource: nil, virtualKey: code, keyDown: down)
    else { exit(2) }
    event.flags = flags
    if !value.isEmpty {
      let chars = Array(value.utf16)
      event.keyboardSetUnicodeString(stringLength: chars.count, unicodeString: chars)
    }
    event.post(tap: .cghidEventTap)
  }
  usleep(50000)
}

func picture() throws -> String {
  let temp = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString + ".jpg")
  defer { try? FileManager.default.removeItem(at: temp) }
  let shot = Process()
  shot.executableURL = URL(fileURLWithPath: "/usr/sbin/screencapture")
  shot.arguments = ["-x", "-m", "-t", "jpg", temp.path]
  try shot.run()
  shot.waitUntilExit()
  guard shot.terminationStatus == 0 else { exit(3) }
  let resize = Process()
  resize.executableURL = URL(fileURLWithPath: "/usr/bin/sips")
  resize.arguments = ["-Z", "1024", "-s", "formatOptions", "70", temp.path]
  resize.standardOutput = FileHandle.nullDevice
  try resize.run()
  resize.waitUntilExit()
  guard resize.terminationStatus == 0 else { exit(5) }
  return try Data(contentsOf: temp).base64EncodedString()
}

guard AXIsProcessTrusted(), CGDisplayPixelsWide(CGMainDisplayID()) == 1024,
  CGDisplayPixelsHigh(CGMainDisplayID()) == 768 else { exit(4) }
while let line = readLine() {
  switch line {
  case "reset":
    let names: Set<String> = ["Chess","Dictionary","Maps","Activity Monitor","Voice Memos",
                             "Stickies","System Information","Font Book","System Settings","ColorSync Utility",
                             "TextEdit","Preview","Archive Utility"]
    for app in NSWorkspace.shared.runningApplications where names.contains(app.localizedName ?? "") {
      app.terminate()
    }
    usleep(500000)
    guard let finder = NSRunningApplication.runningApplications(withBundleIdentifier:"com.apple.finder").first,
      finder.activate(options:[]) else { exit(6) }
    usleep(400000)
    key(4,[.maskCommand,.maskAlternate]) // Finder → Hide Others
    usleep(300000)
    key(13,[.maskCommand,.maskAlternate])
    usleep(500000)
  case "close-playback-menu":
    // QuickTime blocks Apple events while a popup or its submenu is tracking.
    for _ in 0..<2 {
      guard let app = NSWorkspace.shared.frontmostApplication,
        app.bundleIdentifier == "com.apple.QuickTimePlayerX",
        let windows = CGWindowListCopyWindowInfo(.optionOnScreenOnly, kCGNullWindowID) as? [[String: Any]],
        windows.contains(where: {
          $0[kCGWindowOwnerPID as String] as? Int32 == app.processIdentifier &&
            $0[kCGWindowLayer as String] as? Int32 == CGWindowLevelForKey(.popUpMenuWindow)
        }) else { break }
      key(53)
      usleep(250000)
    }
  case "focus":
    let sys = AXUIElementCreateSystemWide()
    var elem: CFTypeRef?
    var role: CFTypeRef?
    if let app = NSWorkspace.shared.frontmostApplication?.bundleIdentifier,
       AXUIElementCopyAttributeValue(sys,kAXFocusedUIElementAttribute as CFString,&elem) == .success,
       let el = elem, CFGetTypeID(el) == AXUIElementGetTypeID(),
       AXUIElementCopyAttributeValue(el as! AXUIElement,kAXRoleAttribute as CFString,&role) == .success,
       let name = role as? String {
      print(app + " " + name)
    } else { print("unknown") }
    fflush(stdout)
    continue
  case "screen": print(try picture()); fflush(stdout); continue
  case "apps", "utilities":
    NSWorkspace.shared.runningApplications.first(where: { $0.bundleIdentifier == "com.apple.finder" })?.activate(options: [])
    usleep(300000)
    key(line == "apps" ? 0 : 32, [.maskCommand, .maskShift])
  case "open": key(31, .maskCommand)
  case "spotlight": key(49, .maskCommand)
  case "settings": key(43, .maskCommand)
  case "return": key(36)
  case "esc": key(53)
  case "select": key(0, .maskCommand)
  case "delete": key(51)
  case "note-copy", "note-paste":
    guard let app = NSWorkspace.shared.frontmostApplication?.bundleIdentifier,
      ["com.apple.Safari", "com.apple.Notes", "com.apple.iWork.Keynote", "com.apple.iWork.Pages", "com.apple.iWork.Numbers", "com.apple.dt.Xcode", "com.apple.Preview", "com.apple.TextEdit"].contains(app) else {
      print("unavailable"); fflush(stdout); continue
    }
    key(line == "note-copy" ? 8 : 9, .maskCommand)
  case "preview", "trash", "folder", "copy", "paste":
    guard NSWorkspace.shared.frontmostApplication?.bundleIdentifier == "com.apple.finder" else {
      print("unavailable"); fflush(stdout); continue
    }
    switch line {
    case "preview": key(49)
    case "trash": key(51,.maskCommand)
    case "folder": key(45,[.maskCommand,.maskShift])
    case "copy": key(8,.maskCommand)
    default: key(9,.maskCommand)
    }
  default:
    let args = line.split(separator: " ")
    if args.count == 5, args[0] == "drag" {
      let coords = args.dropFirst().compactMap { Int($0) }
      guard coords.count == 4, coords.enumerated().allSatisfy({ i, v in
        (0..<(i % 2 == 0 ? 1024 : 768)).contains(v)
      }) else { print("denied"); fflush(stdout); continue }
      func mouse(_ kind: CGEventType, _ step: Int) {
        let point = CGPoint(x: coords[0] + (coords[2] - coords[0]) * step / 30,
                            y: coords[1] + (coords[3] - coords[1]) * step / 30)
        guard let event = CGEvent(mouseEventSource:nil, mouseType:kind,
                                  mouseCursorPosition:point, mouseButton:.left) else {exit(7)}
        event.flags = []
        event.setIntegerValueField(.mouseEventClickState, value: 1)
        event.post(tap:.cghidEventTap)
      }
      mouse(.mouseMoved, 0)
      usleep(120000)
      mouse(.leftMouseDown, 0)
      usleep(70000)
      for step in 1...30 {
        mouse(.leftMouseDragged, step)
        usleep(20000)
      }
      usleep(400000)
      mouse(.leftMouseUp, 30)
    } else if line.hasPrefix("url "), (5...260).contains(line.count),
      line.dropFirst(4).allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber || " .:/%+_=*()^-".contains($0)) })
    {
      for ch in line.dropFirst(4) {
        guard NSWorkspace.shared.frontmostApplication?.bundleIdentifier == "com.apple.Safari" else { exit(8) }
        key(0, [], String(ch))
      }
    } else if line.hasPrefix("math "), (6...105).contains(line.count),
      line.dropFirst(5).allSatisfy({ "0123456789.+*/()=^-".contains($0) })
    {
      for ch in line.dropFirst(5) {
        guard NSWorkspace.shared.frontmostApplication?.bundleIdentifier == "com.apple.calculator"
        else { exit(8) }
        if ch == "=" { key(36) } else { key(0, [], String(ch)) }
      }
    } else if line.hasPrefix("source "), let data = Data(base64Encoded: String(line.dropFirst(7))),
       let value = String(data:data, encoding:.utf8), (1...512).contains(value.count),
       value.allSatisfy({ $0 == "\n" || ($0.isASCII && !$0.isNewline && $0 >= " " && $0 <= "~") }) {
      for ch in value {
        guard let app = NSWorkspace.shared.frontmostApplication?.bundleIdentifier,
              ["com.apple.ScriptEditor2","com.apple.Automator","com.apple.iWork.Pages","com.apple.iWork.Keynote","com.apple.iWork.Numbers","com.apple.dt.Xcode"].contains(app)
        else { exit(8) }
        if ch == "\n" { key(36) } else { key(0,[],String(ch)) }
      }
    } else if line.hasPrefix("text "), line.count <= 53,
      line.dropFirst(5).allSatisfy({ $0.isASCII && ($0.isLetter || $0.isNumber || " .:-".contains($0)) })
    {
      for ch in line.dropFirst(5) { key(0, [], String(ch)) }
    } else if args.count == 3, ["click","double","up","down","right","move"].contains(args[0]), let x = Int(args[1]), let y = Int(args[2]),
      (0..<1024).contains(x), (0..<768).contains(y)
    {
      let pt = CGPoint(x:x,y:y)
      if args[0]=="move" || args[0]=="right" {
        let events: [CGEventType] = args[0]=="move" ? [.mouseMoved] : [.rightMouseDown,.rightMouseUp]
        for kind in events {
          guard let e = CGEvent(mouseEventSource:nil,mouseType:kind,mouseCursorPosition:pt,mouseButton:.right) else {exit(7)}
          e.post(tap:.cghidEventTap)
        }
      } else if args[0]=="up" || args[0]=="down" {
        CGEvent(mouseEventSource:nil,mouseType:.mouseMoved,mouseCursorPosition:pt,mouseButton:.left)?.post(tap:.cghidEventTap)
        usleep(50000)
        CGEvent(scrollWheelEvent2Source:nil,units:.pixel,wheelCount:1,wheel1:args[0]=="up" ? 300 : -300,wheel2:0,wheel3:0)?.post(tap:.cghidEventTap)
      } else { for n in 1...(args[0] == "double" ? 2 : 1) {
        for kind in [CGEventType.leftMouseDown,CGEventType.leftMouseUp] {
          guard let event = CGEvent(mouseEventSource:nil,mouseType:kind,mouseCursorPosition:pt,mouseButton:.left) else {exit(7)}
          event.setIntegerValueField(.mouseEventClickState,value:Int64(n))
          event.post(tap:.cghidEventTap)
          usleep(35000)
        }
      }
    } } else { print("denied"); fflush(stdout); continue }
  }
  print("ok"); fflush(stdout)
}
