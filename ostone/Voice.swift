import AVFoundation
import CoreAudio
import Foundation

public final class VoicePlayer {
  let engine = AVAudioEngine()
  let node = AVAudioPlayerNode()
  let format = AVAudioFormat(
    commonFormat: .pcmFormatFloat32, sampleRate: 24_000, channels: 1, interleaved: false)!
  var started = false
  public var onLevel: ((Double) -> Void)?

  public init() {}

  public func play(_ pcm: Data) {
    let n = pcm.count / 2
    guard n > 0, let buf = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(n))
    else { exit(3) }
    buf.frameLength = AVAudioFrameCount(n)
    var samples = [Int16](repeating: 0, count: n)
    _ = samples.withUnsafeMutableBytes { pcm.copyBytes(to: $0) }
    let dst = buf.floatChannelData![0]
    for i in 0..<n { dst[i] = Float(Int16(littleEndian: samples[i])) / 32768 }
    if !started {
      engine.attach(node)
      engine.connect(node, to: engine.mainMixerNode, format: format)
      do { try engine.start() } catch { exit(4) }
      node.play()
      started = true
    }
    node.scheduleBuffer(buf)
  }

  /// Barge-in: drop whatever is still queued.
  public func flush() {
    guard started else { return }
    node.stop()
    node.play()
  }

  public func stop() {
    guard started else { return }
    node.stop()
    engine.stop()
    started = false
  }
}
let player = VoicePlayer()
var address = AudioObjectPropertyAddress(
  mSelector: kAudioHardwarePropertyDefaultInputDevice, mScope: kAudioObjectPropertyScopeGlobal,
  mElement: 0)
var did = AudioDeviceID(0)
var size: UInt32 = 4
precondition(
  AudioObjectGetPropertyData(AudioObjectID(kAudioObjectSystemObject), &address, 0, nil, &size, &did)
    == 0)
address.mSelector = kAudioObjectPropertyName
var name: CFString = "" as CFString
size = UInt32(MemoryLayout<CFString>.size)
precondition(
  AudioObjectGetPropertyData(did, &address, 0, nil, &size, &name) == 0
    && (name as String) == "BlackHole 2ch")
let unit = player.engine.outputNode.audioUnit!
precondition(
  AudioUnitSetProperty(
    unit, kAudioOutputUnitProperty_CurrentDevice, kAudioUnitScope_Global, 0, &did, 4) == 0)
print("ready")
fflush(stdout)
while let line = readLine() {
  if line == "flush" {
    player.flush()
  } else if let data = Data(base64Encoded: line) {
    player.play(data)
  }
}
player.stop()
