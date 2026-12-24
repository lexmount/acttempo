case "state":
  if paused() {
    print("unknown")
  } else if find("Stop Skydive") != nil {
    print("active")
  } else if let field = find("Instructions"), attr(field, "AXValue") as? String == "",
    find("Speak to Skydive") != nil,
    NSWorkspace.shared.frontmostApplication?.bundleIdentifier == "com.google.Chrome"
  {
    print("idle")
  } else {
    print("unknown")
  }
