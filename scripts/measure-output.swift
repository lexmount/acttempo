import AVFoundation
// Receive only Skydive's audio. Persist peak levels and host timestamps, samples only in explicit recording mode.
import CoreMedia
import Foundation
import ScreenCaptureKit

final class Meter: NSObject, SCStreamOutput, SCStreamDelegate {
  func stream(_ stream: SCStream, didStopWithError error: Error) { exit(3) }
  func stream(
    _ stream: SCStream, didOutputSampleBuffer sampleBuffer: CMSampleBuffer,
    of type: SCStreamOutputType
  ) {
    guard type == .audio, sampleBuffer.isValid, let desc = sampleBuffer.formatDescription,
      let fmt = CMAudioFormatDescriptionGetStreamBasicDescription(desc)?.pointee,
      fmt.mFormatID == kAudioFormatLinearPCM, fmt.mBitsPerChannel == 32,
      fmt.mFormatFlags & kAudioFormatFlagIsFloat != 0, fmt.mChannelsPerFrame == 1,
      let data = sampleBuffer.dataBuffer
    else { exit(4) }
    let n = sampleBuffer.numSamples
    var signal = [Float](repeating: 0, count: n)
    guard n > 0,
      signal.withUnsafeMutableBytes({
        CMBlockBufferCopyDataBytes(
          data, atOffset: 0, dataLength: n * 4, destination: $0.baseAddress!)
      }) == noErr
    else { exit(5) }
    if CommandLine.arguments.last == "--pcm" {
      let chunk = signal.withUnsafeBytes { Data($0).base64EncodedString() }
      print("pcm,\(sampleBuffer.presentationTimeStamp.seconds),\(chunk)")
      fflush(stdout)
      return
    }
    let peak = signal.reduce(Float.zero) { max($0, abs($1)) }
    print("\(sampleBuffer.presentationTimeStamp.seconds),\(Double(n)/fmt.mSampleRate),\(peak)")
  }
}
func measure(_ seconds: Int) async throws {
  let shareable = try await SCShareableContent.excludingDesktopWindows(
    true, onScreenWindowsOnly: false)
  let apps = shareable.applications.filter { $0.bundleIdentifier == "com.openai.sky.dive" }
  guard apps.count == 1, let display = shareable.displays.first else { exit(2) }
  let filter = SCContentFilter(display: display, including: apps, exceptingWindows: [])
  let config = SCStreamConfiguration()
  config.capturesAudio = true
  config.channelCount = 1
  config.sampleRate = 48000
  config.excludesCurrentProcessAudio = true
  config.width = 8
  config.height = 8
  config.minimumFrameInterval = CMTime(value: 1, timescale: 1)
  let meter = Meter()
  let queue = DispatchQueue(label: "livestage.audio")
  let stream = SCStream(filter: filter, configuration: config, delegate: meter)
  try stream.addStreamOutput(meter, type: .audio, sampleHandlerQueue: queue)
  try await stream.startCapture()
  print("ready,\(Date().timeIntervalSince1970),\(CMClockGetTime(CMClockGetHostTimeClock()).seconds)")
  fflush(stdout)
  try await Task.sleep(nanoseconds: UInt64(seconds) * 1_000_000_000)
  try await stream.stopCapture()
  queue.sync {
    print("end")
    fflush(stdout)
  }
}
guard (CommandLine.arguments.count == 2 || (CommandLine.arguments.count == 3 && CommandLine.arguments.last == "--pcm")), let seconds = Int(CommandLine.arguments[1]),
  (1...180).contains(seconds)
else { exit(1) }
// Stop capture even if the controlling worker dies while the stream is starting.
let parent = getppid()
DispatchQueue.global().async {
  for _ in 0..<(seconds + 18) {
    if parent <= 1 || getppid() != parent { exit(7) }
    sleep(1)
  }
  exit(8)
}
do { try await measure(seconds) } catch {
  FileHandle.standardError.write(Data((error.localizedDescription + "\n").utf8))
  exit(6)
}
