#!/bin/sh
set -eu
cd "$(dirname "$0")"
src="$PWD/measure-output.swift"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"
mkdir -p Tone.app/Contents/MacOS
cat >Tone.app/Contents/Info.plist <<'PL'
<plist version="1.0"><dict><key>CFBundleExecutable</key><string>Tone</string><key>CFBundleIdentifier</key><string>io.lexmount.livearena.control</string><key>CFBundlePackageType</key><string>APPL</string><key>LSUIElement</key><true/></dict></plist>
PL
cat >tone.swift <<'SW'
import AppKit
import AVFoundation
let app = NSApplication.shared
let window = NSWindow(contentRect:NSRect(x:1,y:1,width:4,height:4),styleMask:.borderless,backing:.buffered,defer:false)
window.orderFrontRegardless()
let engine=AVAudioEngine()
let player=AVAudioPlayerNode()
let fmt=AVAudioFormat(standardFormatWithSampleRate:48000,channels:1)!
let tone=AVAudioPCMBuffer(pcmFormat:fmt,frameCapacity:14400)!
tone.frameLength=14400
for i in 0..<14400 { tone.floatChannelData![0][i]=0.025*sin(Float(i)*0.06545)*sin(.pi*Float(i)/14400) }
engine.attach(player)
engine.connect(player,to:engine.mainMixerNode,format:fmt)
try engine.start()
player.play()
Timer.scheduledTimer(withTimeInterval:3,repeats:false){_ in player.scheduleBuffer(tone)}
Timer.scheduledTimer(withTimeInterval:9,repeats:false){_ in app.terminate(nil)}
app.run()
SW
sed 's/com.openai.sky.dive/io.lexmount.livearena.control/' "$src" >meter.swift
swiftc tone.swift -o Tone.app/Contents/MacOS/Tone
swiftc meter.swift -o meter
open -g Tone.app
sleep 1
./meter 6 >levels.csv
awk -F, 'NF==3&&$1!="ready" {if($3>max)max=$3; if($3>0.003162)active++;n++}END{print n,max,active;exit !(active>4&&active<26&&n>200)}' levels.csv
