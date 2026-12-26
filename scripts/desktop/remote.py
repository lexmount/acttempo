"""Run pinned navigation tasks on an isolated English macOSWorld guest."""

import argparse
import asyncio
import base64
import hashlib
import io
import json
import os
import re
import select
import shlex
import subprocess
import tarfile
import tempfile
import time
import wave
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent
ENV = {"PATH": os.defpath, "HOME": str(Path.home())}
if os.getenv("LIVESTAGE_GUEST_IP"):
    ENV["LIVESTAGE_GUEST_IP"] = os.environ["LIVESTAGE_GUEST_IP"]
MODEL = "gpt-6-luna"


DIALOGS = {
    "c4964f": ["calculator", "259bcb"],
    "9d7339": ["contacts", "48cf0a"],
    "de2ce6": ["dock", "1dac89"],
    "d89288": ["finder", "93909e"],
    "e4b3fa": ["finder", "b54a5d"],
    "72158f": ["finder", "350981"],
    "736760": ["finder", "77e03b"],
    "513ec2": ["music", "795202"],
    "61f875": ["navigation", "0e224b"],
    "ba242c": ["navigation", "670cda"],
    "724f15": ["notebooks", "ae4222"],
    "730c84": ["notebooks", "604286"],
    "7f8166": ["notes", "12c3de"],
    "cc6522": ["notes", "a1b990"],
    "4b16b3": ["quicktime", "bb36c3"],
    "e74913": ["reminders", "4a89fe"],
    "3ef3a0": ["settings", "94cab5"],
    "eb3463": ["settings", "ce71ae"],
}


def tasks(root, suite="navigation"):
    out = {}
    for line in (HERE / (suite + ".tsv")).read_text().splitlines():
        relative, digest = line.split("\t")
        file = root / relative
        raw = file.read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError(f"Different task: {relative}")
        task = json.loads(raw)
        snapshot = (
            "snapshot_usedApps_en"
            if (DIALOGS[task["id"][:6]][0] if suite == "dialogs" else suite)
            in ("music", "editor", "quicktime", "assets", "authoring", "handoff", "workspace")
            or (suite == "web" and not task["id"].startswith("0cbfca"))
            or (suite == "sharing" and task["id"].startswith("ce4957"))
            or (suite == "lookup" and task["id"].startswith("09a146"))
            or (suite == "transfers" and not task["id"].startswith("9fe98f"))
            else "snapshot_used_en"
        )
        if task.get("force_ec2") or task["snapshot"]["en"] != snapshot:
            raise ValueError("Unsupported guest")
        out[task["id"]] = raw
    if (
        len(out)
        != {
            "navigation": 12,
            "settings": 17,
            "chess": 3,
            "reminders": 5,
            "contacts": 4,
            "notes": 5,
            "music": 4,
            "editor": 2,
            "dock": 4,
            "calculator": 6,
            "notebooks": 11,
            "finder": 25,
            "quicktime": 5,
            "transfers": 5,
            "dialogs": len(DIALOGS),
            "lookup": 5,
            "assets": 3,
            "cold": 7,
            "authoring": 7,
            "sharing": 5,
            "web": 6,
            "feeds": 6,
            "handoff": 2,
            "signin": 1,
            "workspace": 49,
        }[suite]
    ):
        raise ValueError("Missing tasks")
    return out


def valid(
    cmd, *, editor=False, calculator=False, finder=False, lookup=False, authoring=False, web=False
):
    if not isinstance(cmd, str):
        return False
    if web and cmd.startswith("text "):
        return bool(re.fullmatch(r"text [A-Za-z0-9 .:/%+_=*()^-]{1,256}", cmd))
    if authoring and cmd.startswith("text "):
        return bool(re.fullmatch(r"text [ -~\n]{1,512}", cmd))
    if lookup and cmd == "spotlight":
        return True
    if finder and cmd in ("preview", "trash", "folder", "copy", "paste"):
        return True
    if calculator and cmd.startswith("text "):
        return bool(re.fullmatch(r"text [0-9.+*/()=^-]{1,100}", cmd))
    if editor and cmd.startswith("text "):
        return bool(re.fullmatch(r"text [0-9]{1,2}", cmd))
    if cmd in {
        "screen",
        "apps",
        "utilities",
        "open",
        "return",
        "esc",
        "select",
        "delete",
        "settings",
    }:
        return True
    if re.fullmatch(r"text [A-Za-z0-9 .:-]{1,48}", cmd):
        return True
    if cmd.startswith("drag "):
        return bool(re.fullmatch(r"drag(?: [0-9]{1,4} [0-9]{1,3}){2}", cmd)) and all(
            int(v) < bound for v, bound in zip(cmd.split()[1:], (1024, 768, 1024, 768), strict=True)
        )
    pos = re.fullmatch(r"(?:click|double|up|down) ([0-9]{1,4}) ([0-9]{1,3})", cmd)
    return bool(pos and int(pos[1]) < 1024 and int(pos[2]) < 768)


@contextmanager
def guest_lock(ssh):
    # The guest owns the lease across controllers, SSH aliases and output paths.
    script = """import fcntl, pathlib, sys
with (pathlib.Path.home() / ".livestage-desktop.lock").open("a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    print("locked", flush=True)
    sys.stdin.read()
"""
    with subprocess.Popen(
        ["/bin/sh", ssh, "exec /usr/bin/python3 -c " + shlex.quote(script)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        env=ENV,
    ) as lease:
        try:
            if (
                not select.select([lease.stdout], [], [], 15)[0]
                or lease.stdout.readline() != b"locked\n"
            ):
                raise RuntimeError("Guest busy or unavailable")
            yield lease
        finally:
            lease.stdin.close()
            try:
                lease.wait(timeout=5)
            except subprocess.TimeoutExpired:
                lease.kill()


class Guest:
    def __init__(self, ssh, lease=None):
        self.lease = lease
        self.original = None
        self.ssh = ssh
        if self.call("sysctl -n hw.model;sw_vers -productVersion") != "VirtualMac2,1\n15.7.7":
            raise ValueError("Requires the dedicated Sequoia VM")
        self.call(
            "set -e; mkdir -p ~/livestage; cat >~/livestage/Guest.swift; swiftc ~/livestage/Guest.swift -o ~/livestage/guest",
            (HERE / "Guest.swift").read_text(),
            timeout=60,
        )

    def check_lease(self):
        if self.lease is not None and self.lease.poll() is not None:
            raise RuntimeError("Lost guest lock")

    def call(self, command, stdin="", timeout=20):
        self.check_lease()
        result = subprocess.run(
            ["/bin/sh", self.ssh, command],
            input=stdin,
            text=True,
            env=ENV,
            timeout=timeout,
            capture_output=True,
        )
        if "(-1712)" in result.stderr:
            raise RuntimeError("Guest Apple event timed out")
        if any(
            error in result.stderr
            for error in (
                "(-1743)",
                "(-25211)",
                "not allowed assistive access",
                "not allowed to send keystrokes",
                "Operation not permitted",
                "Permission denied",
            )
        ):
            raise RuntimeError("Guest permission denied")
        result.check_returncode()
        return result.stdout.strip()

    def reset(self):
        if self.call("echo reset | ~/livestage/guest") != "ok":
            raise RuntimeError("Reset unavailable")
        if self.front() != "Finder":
            raise RuntimeError("Guest reset failed")

    def preferences(self, key, *, initial):
        # Only the disposable guest receives these fixed commands.
        if key[:6] in ("2c70d1", "eac769", "a3373c"):
            volume = 71 if initial else 100
            result = self.call(
                f"""osascript -e 'set volume output volume {volume} without output muted' -e 'output volume of (get volume settings)'"""
            )
            if result != str(volume):
                raise RuntimeError("Guest volume unavailable")
            return
        commands = {
            "4fe32b": "defaults delete com.apple.dock autohide 2>/dev/null || true; killall Dock",
            "694e8a": "defaults delete com.apple.dock mineffect 2>/dev/null || true; killall Dock",
            "94cab5": "defaults delete -g KeyRepeat",
            "957ae8": "defaults delete -g InitialKeyRepeat",
            "17fed3": "defaults write com.apple.ncprefs content_visibility -int 2",
            "2624f0": "defaults -currentHost write com.apple.screensaver idleTime -int 0",
            "23c1ac": "defaults delete -g AppleAccentColor",
            "bce6df": "defaults delete -g AppleAccentColor",
            "c8973c": "defaults delete com.apple.universalaccess hoverTypingEnabled",
            "ac8d6f": "defaults delete com.apple.universalaccess hoverTextEnabled",
            "c92420": "defaults delete com.apple.universalaccess closeViewHotkeysEnabled",
            "a44cfc": 'defaults write com.apple.controlcenter "NSStatusItem Visible AirDrop" -int 0',
            "160a4b": 'defaults write com.apple.controlcenter "NSStatusItem Visible FocusModes" -int 0',
            "ce71ae": "defaults delete -g AppleInterfaceStyle",
        }
        command = commands[key[:6]]
        if command.startswith("defaults delete") and ";" not in command:
            command += " 2>/dev/null || true"
        self.call(command)

    def chess(self, key, *, initial):
        # Clear all three fields together. A new game can update multiple preferences.
        self.call(
            "set -e; pkill -TERM -x -u $(id -u) Chess 2>/dev/null || true; "
            "for i in 1 2 3 4 5; do pgrep -x Chess >/dev/null || break; sleep 0.3; done; "
            "if pgrep -x Chess >/dev/null; then exit 1; fi; "
            "for field in MBCBoardStyle MBCSearchTime MBCNewGamePlayers; do "
            'defaults delete com.apple.Chess "$field" 2>/dev/null || true; '
            'if defaults read com.apple.Chess "$field" >/dev/null 2>&1; then exit 1; fi; done'
        )

    def baseline(self, suite):
        # Arm cleanup only after checking the disposable store. Retain its original object.
        self.original = None
        if suite == "editor":
            self.call("if pgrep -x 'Script Editor' >/dev/null; then exit 1; fi")
            return
        if suite == "reminders":
            script = """tell application "Reminders"
if (name of accounts) is not {"Local"} or (count reminders) is not 0 or (name of lists) is not {"Reminders"} then error "Expected empty local account"
return id of default list
end tell"""
        elif suite == "music":
            self.start_music()
            script = """tell application "Music"
if (name of playlists) is not {"Library", "Music"} or (count tracks) is not 0 or sound volume is not 100 then error "Expected empty Music library at full volume"
return persistent ID of library playlist 1
end tell"""
        elif suite == "notes":
            script = """tell application "Notes"
if (name of accounts) is not {"On My Mac"} or (count notes) is not 0 or (name of folders) is not {"Notes"} then error "Expected empty local Notes"
return id of first account
end tell"""
        elif suite == "contacts":
            script = """tell application "Contacts"
if (count people) is not 1 or (count groups) is not 0 or (name of first person) is not "Managed via Tart" then error "Expected empty Tart address book"
return id of first person
end tell"""
        else:
            return
        original = self.call("osascript -e " + shlex.quote(script))
        if not re.fullmatch(r"[a-zA-Z0-9_:/.-]+", original):
            raise ValueError("Invalid baseline identifier")
        self.original = suite, original

    def retained_id(self, suite):
        if not self.original or self.original[0] != suite:
            raise RuntimeError("Missing verified baseline")
        return self.original[1]

    def reminders(self, key, *, initial):
        # Reminders may open in the background during grading. Use only the empty local store.
        script = """tell application "Reminders"
if (name of accounts) is not {"Local"} then error "Expected local test account"
"""
        if not initial:
            original = self.retained_id("reminders")
            script += f"""if (id of default list) is not "{original}" then error "Changed local account"
delete every reminder
delete (every list whose id is not "{original}")
if (name of default list) is not "Reminders" then set name of default list to "Reminders"
"""
        script += """if (count reminders) is not 0 or (name of lists) is not {"Reminders"} then error "Expected empty disposable account"
"""
        if initial and key.startswith("2f72db"):
            script += """make new reminder at end of reminders of default list with properties {name:"Call him"}
if (count (every reminder whose completed is false and name is "Call him")) is not 1 then error "Missing fixture"
"""
        script += "quit\nend tell"
        self.call("osascript -e " + shlex.quote(script))
        self.call("sleep 1; if pgrep -x Reminders >/dev/null; then exit 1; fi")

    def contacts(self, key, *, initial):
        # No personal address book is a valid fixture.
        script = """tell application "Contacts"
if not (exists (first person whose name is "Managed via Tart")) then error "Expected Tart"
"""
        if not initial:
            original = self.retained_id("contacts")
            script += f"""if not (exists (first person whose id is "{original}")) then error "Missing Tart card"
delete every group
delete (every person whose id is not "{original}")
save
"""
        script += """if (count people) is not 1 or (count groups) is not 0 then error "Expected empty Tart address book"
"""
        if initial and key.startswith("648247"):
            script += """make new group with properties {name:"Shopping"}
save
if not (exists group "Shopping") then error "Fixture unavailable"
"""
        script += "quit\nend tell"
        self.call("osascript -e " + shlex.quote(script))
        self.call("sleep 1; if pgrep -x Contacts >/dev/null; then exit 1; fi")

    def notes(self, key, *, initial):
        account = self.retained_id("notes")
        script = f'''tell application "Notes"
if (name of accounts) is not {{"On My Mac"}} or (id of first account) is not "{account}" then error "Changed account"
'''
        if not initial:
            script += """if (count notes) > 6 then error "Unexpected note count"
repeat with f in folders
 if (name of f) is not in {"Notes", "Recently Deleted"} then error "Unexpected folder"
end repeat
delete every note in folder "Notes"
if exists folder "Recently Deleted" then delete every note in folder "Recently Deleted"
"""
        script += """if (count notes) is not 0 then error "Notes not empty"
quit
end tell"""
        self.call("osascript -e " + shlex.quote(script))

    def chengdu(self):
        return (
            self.call(
                "defaults read com.apple.weather modules.location.lastViewedLocation 2>/dev/null || true"
            )
            == "LocationID:30.572961:104.066301"
        )

    def handoff(self, key, *, initial):
        if not initial:
            return
        self.call("scutil --proxy | grep -q 'HTTPSEnable : 1'")
        if key.startswith("ab24c2"):
            self.baseline("music")
            self.reset()
            self.finder(key, initial=True)
            return
        from livestage.metar import STATION, metar_score

        self.baseline("notes")
        raw = self.public_text(STATION)
        if not metar_score(self.observations(), raw):
            raise RuntimeError("Station and grading feed disagree")
        self.call(f"""osascript -e 'tell application "Notes"
if (count notes) is not 0 then error "Expected empty Notes"
set n to make new note with properties {{name:"METAR API",body:"{STATION}"}}
if plaintext of n does not contain "{STATION}" then error "Missing station link"
quit
end tell'""")
        self.reset()

    def public_text(self, url):
        return self.call(
            """set -e
proxy=$(networksetup -getsecurewebproxy Ethernet | awk '/Server:/{s=$2}/Port:/{print s ":" $2}')
curl -q -fsSL --max-filesize 16384 --proto '=https' --max-time 20 --proxy "http://$proxy" """
            + shlex.quote(url),
            timeout=25,
        )

    def observations(self):
        from livestage.metar import REFERENCE, normalize

        return [normalize(line) for line in self.public_text(REFERENCE).splitlines()[:2]]

    def station_note(self):
        return self.call("""osascript -e 'tell application "Notes"
set allText to ""
repeat with n in notes
set allText to allText & linefeed & (plaintext of n)
end repeat
return allText
end tell'""")

    def feeds(self, key, *, initial):
        if not initial:
            return
        self.call("scutil --proxy | grep -q 'HTTPSEnable : 1'")
        if key.startswith(("e88568", "125631")) and self.chengdu():
            raise ValueError("Existing city selection")
        if key.startswith(("6ddeb5", "523621", "8c67c0")):
            self.call(
                """set -e
open -a Stocks
sleep 10
osascript -e 'tell application "System Events" to tell process "Stocks"
if not frontmost or name of window 1 is not "Business News" then error "Unexpected Stocks window"
end tell'
echo 'click 515 655' | ~/livestage/guest >/dev/null
sleep 6
osascript -e 'tell application "System Events" to tell process "Stocks"
if not (exists toolbar 1 of window 1) then error "No stock list"
end tell'
osascript -e 'tell application "Stocks" to quit'""",
                timeout=35,
            )
            self.reset()

    def sharing(self, key, *, initial):
        if not initial:
            return
        if key.startswith("14b2bf"):
            self.call("sharing -l >/dev/null")
            self.finder(key, initial=True)
        elif key.startswith("ce4957"):
            self.baseline("notes")
            self.baseline("contacts")
            self.call("""osascript -e 'tell application "Contacts"
set p to make new person with properties {first name:"ec2-user"}
save
if (name of p) is not "ec2-user" then error "Missing fixture"
quit
end tell'""")
            self.reset()
        elif key.startswith("f576f9"):
            self.call("diskutil info / | grep 'Volume Name' | grep -q 'Macintosh HD'")
        else:
            self.call(
                'test "$(defaults read /Library/Preferences/com.apple.loginwindow GuestEnabled)" = 0'
            )

    def authoring(self, key, *, initial):
        if not initial:
            return  # The launcher discards this entire guest.
        self.call("""set -e
test ! -e ~/Library/Services/ReverseText.workflow
test ! -e ~/Library/Services/Untitled.workflow
test ! -e ~/Library/Services/Hello.workflow
test ! -e ~/Documents/sum.scpt
test ! -e ~/Desktop/1312.6199v4.txt""")
        if key.startswith(("86b5d2", "b6a5e0", "8887a1")):
            self.editor(key, initial=True)
            self.call(
                """osascript -e 'tell application "Script Editor" to if contents of document 1 is not "" then error "Expected empty document"'"""
            )
        elif key.startswith(("6f31a7", "77be00", "99bf24")):
            self.call("open -F -a Automator; sleep 2")
            if key.startswith("99bf24"):
                self.finder(key, initial=True)

    def assets(self, key, *, initial):
        if initial:
            self.file_trial = self.svg_trial = None
        if key.startswith("ab6666"):
            self.notes(key, initial=initial)
            if initial:
                self.call("""set -e
open -F -a Stickies
sleep 2
osascript -e 'tell application "System Events" to tell process "Stickies"
if (count windows) is not 2 then error "Missing sample notes"
set titles to name of every window
if titles does not contain "Make a note of it!…" or titles does not contain "It’s easy to customize your notes.…" then error "Unexpected Stickies"
end tell'""")
                self.reset()
        elif key.startswith("4fb31f"):
            if initial:
                data = shlex.split(self.file_tasks[key]["pre_command"])[1]
                base64.b64decode(data, validate=True)
                self.call(
                    """set -e
test "$HOME" = /Users/admin
test ! -e ~/Desktop/black.svg
test ! -L ~/Desktop/black.svg
set -C
base64 -D > ~/Desktop/black.svg""",
                    data,
                )
                self.svg_trial = True
            elif self.svg_trial:
                self.call("""set -e
dir=$(mktemp -d "$HOME/livestage/trial.XXXXXXXX")
if test -f ~/Desktop/black.svg; then mv ~/Desktop/black.svg "$dir/"; fi""")
        elif key.startswith("1ea850"):
            if initial:
                self.call("""set -e
test -z "$(find ~/Desktop -maxdepth 1 -name 'Screen Recording*.mov' -print)"
test "$(osascript -e 'tell application "QuickTime Player" to count documents')" = 0""")
                self.finder(key, initial=True)
            elif self.file_trial:
                self.call(f"""set -e
osascript -e 'tell application "System Events" to key code 53 using {{command down, control down}}'
sleep 2
osascript -e 'tell application "QuickTime Player" to close every document saving no'
find ~/Desktop -maxdepth 1 -type f -name 'Screen Recording*.mov' -exec mv {{}} {self.file_trial}/ \\;""")
                self.finder(key, initial=False)

    def start_music(self):
        self.call(
            """set -e
open -a Music
osascript -e 'tell application "System Events"
repeat 30 times
if exists process "Music" then
tell process "Music"
if (count windows) > 0 then
if (value of every static text of window 1) contains "Music is running in safe mode." then
click button "Continue" of window 1
delay 2
end if
exit repeat
end if
end tell
end if
delay 0.5
end repeat
end tell'
osascript -e 'tell application "Music" to get sound volume' >/dev/null""",
            timeout=35,
        )

    def recording_dimensions(self):
        # system_profiler can return no display information in a virtual Mac.
        pixels = self.call("""swift -e 'import AppKit
let mode = CGDisplayCopyDisplayMode(CGMainDisplayID())!
print(mode.pixelWidth,mode.pixelHeight)'""")
        if not re.fullmatch("[1-9][0-9]+ [1-9][0-9]+", pixels):
            raise ValueError("No display dimensions")
        actual = self.call("""osascript -e 'tell application "QuickTime Player"
if (count documents) is 0 then return "none"
return natural dimensions of document 1
end tell'""")
        return pixels.replace(" ", ", "), actual

    def lookup(self, key, *, initial):
        # A clean result must not come from an earlier copy of the file.
        if initial:
            self.search_file = False
        self.call("""set -e
defaults delete com.apple.Spotlight userHasMovedWindow 2>/dev/null || true
defaults delete com.apple.Spotlight lastWindowPosition 2>/dev/null || true
killall -u "$(id -u)" Spotlight 2>/dev/null || true
sleep 1""")
        if key.startswith(("858e1e", "4aace8")):
            return
        name = "Multimedia/Separated_images/png/000000.png"
        path = "/Users/admin/Documents/000000.png"
        if initial:
            digest = json.loads((HERE / "fixtures.json").read_bytes())[name]
            raw = (self.fixtures / name).read_bytes()
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError("Invalid search fixture")
            self.call(
                f"""set -e
test "$HOME" = /Users/admin
mdutil -s /System/Volumes/Data | grep -q 'Indexing enabled'
test ! -e {path}
test ! -L {path}
set -C
base64 -D > {path}""",
                base64.b64encode(raw).decode(),
            )
            self.search_file = True
            self.call(
                f"""set -e
for i in {{1..80}}; do
  case "$i" in 1|31|61) mdimport {path} ;; esac
  if test "$(mdfind 'kMDItemFSName == "000000.png"')" = "{path}"; then exit 0; fi
  sleep 1
done
exit 1""",
                timeout=100,
            )
        elif self.search_file:
            self.call(f"""set -e
mkdir -p ~/livestage/archive.noindex
dir=$(mktemp -d "$HOME/livestage/archive.noindex/trial.XXXXXXXX")
if test -f {path}; then mv {path} "$dir/"; fi""")
            self.search_file = False

    def music_files(self):
        if self.front() != "Music":
            return False
        return (
            self.call("""osascript -e 'tell application "System Events" to tell process "Music"
if (count windows) is 0 then return false
if name of window 1 is not "Files" then return false
return exists static text "Media Location:" of group 1 of window 1
end tell'""")
            == "true"
        )

    def finder(self, key, *, initial):
        if initial:
            self.file_trial = None
            folder = fixture_folder(self.file_tasks[key])
            encoded = fixture_archive(self.fixtures, folder)
            root = self.call("""set -e
test "$HOME" = /Users/admin
test ! -e "$HOME/Documents/benchmark_files"
test ! -L "$HOME/Documents/benchmark_files"
test ! -e "$HOME/Desktop/unzipped_contents.zip"
test ! -L "$HOME/Desktop/unzipped_contents.zip"
ls -A "$HOME/.Trash" >/dev/null
test ! -e "$HOME/.Trash/unzipped_contents.zip"
mkdir -p "$HOME/livestage/archive.noindex"
mktemp -d "$HOME/livestage/archive.noindex/trial.XXXXXXXX" """)
            if not re.fullmatch(
                r"/Users/admin/livestage/archive\.noindex/trial\.[a-zA-Z0-9]+", root
            ):
                raise ValueError("Unexpected trial directory")
            self.file_trial = root
            self.call(
                f"set -e; base64 -D | tar -xf - -C {root}; mv {root}/benchmark_files ~/Documents/",
                encoded,
                timeout=90,
            )
            if folder:
                self.call("open " + shlex.quote("/Users/admin/Documents/benchmark_files/" + folder))
            else:
                self.call("""osascript -e 'tell application "Finder" to activate'""")
        elif self.file_trial:
            root = self.file_trial
            self.call(f"""set -e
if test -d ~/Documents/benchmark_files; then mv ~/Documents/benchmark_files {root}/; fi
if test -f ~/Desktop/unzipped_contents.zip; then mv ~/Desktop/unzipped_contents.zip {root}/; fi
if test -f ~/.Trash/unzipped_contents.zip; then mv ~/.Trash/unzipped_contents.zip {root}/trashed.zip; fi
""")
            self.file_trial = None

    def transfers(self, key, *, initial):
        store = {"notes": self.notes, "reminders": self.reminders, "contacts": self.contacts}[
            self.original[0]
        ]
        if initial:
            self.file_trial = self.transfer_path = None
            store(key, initial=True)
            self.reset()
            if key.startswith(("705121", "9fe98f")):
                self.finder(key, initial=True)
            elif key.startswith(("48a166", "f01471")):
                target = (
                    "Desktop/TODO.txt" if key.startswith("48a166") else "Documents/John Doe.vcf"
                )
                path = shlex.quote("/Users/admin/" + target)
                body = shlex.split(self.file_tasks[key]["pre_command"])[1].replace(r"\n", "\n")
                self.call(f'set -e; test "$HOME" = /Users/admin; set -C; cat > {path}', body + "\n")
                self.transfer_path = path
        else:
            try:
                if self.file_trial:
                    self.finder(key, initial=False)
                if self.transfer_path:
                    self.call(
                        f'set -e; dest=$(mktemp -d "$HOME/livestage/trial.XXXXXXXX"); if test -f {self.transfer_path}; then mv {self.transfer_path} "$dest/"; fi'
                    )
            finally:
                store(key, initial=False)

    def quicktime(self, key, *, initial):
        if initial:
            self.call("""set -e
test ! -e "$HOME/Documents/Rotated.mov"
test ! -L "$HOME/Documents/Rotated.mov"
test "$(osascript -e 'tell application "QuickTime Player" to count documents')" = 0""")
            self.finder(key, initial=True)
        elif getattr(self, "file_trial", None):
            self.call(
                """osascript -e 'tell application "QuickTime Player" to close every document saving no'"""
            )
            self.call(
                f"""if test -f ~/Documents/Rotated.mov; then mv ~/Documents/Rotated.mov {self.file_trial}/; fi"""
            )
            self.finder(key, initial=False)

    def seed_notes(self, task):
        account = self.retained_id("notes")
        # Extract only the two fixture bodies. Never execute the upstream deletion commands.
        bodies = note_bodies(task["pre_command"])
        self.call(
            "sleep 1; defaults write com.apple.Notes windowStateArchive -dict-add currentNoteContainerViewMode 0"
        )
        if bodies:
            script = f'''tell application "Notes"
if (id of first account) is not "{account}" or (count notes) is not 0 then error "Changed Notes library"
'''
            for body in bodies:
                script += 'make new note with properties {body:"' + body + '"}\n'
            script += """if (count notes) is not 2 or not (exists note "Matterhorn Man") or not (exists note "Lorem Ipsum") then error "Missing fixture"
if (body of note "Lorem Ipsum") does not contain "<object><table" then error "Missing table"
quit
end tell"""
            self.call("osascript -e " + shlex.quote(script))

    def music(self, key, *, initial):
        library = self.retained_id("music")
        script = f'''tell application "Music" to activate
delay 0.5
tell application "System Events" to tell process "Music"
 if not frontmost then error "Expected Music"
 key code 53
 delay 0.3
 keystroke "," using command down
 delay 0.7
 click button "General" of toolbar 1 of window 1
 delay 0.5
 if value of pop up button 1 of group 1 of window "General" is not "Medium" then error "Unexpected list size"
 click button "Cancel" of group 1 of window "General"
end tell
tell application "Music"
if (persistent ID of library playlist 1) is not "{library}" or (count tracks) is not 0 then error "Changed library"
'''
        if not initial:
            if key.startswith("9e3fc2"):
                script += """if exists folder playlist "Cyclist" then delete folder playlist "Cyclist"
"""
            script += """set sound volume to 100
"""
        script += """if (name of playlists) is not {"Library", "Music"} or (count windows) is not 1 then error "Unexpected Music state"
reveal library playlist 1
end tell"""
        self.call("osascript -e " + shlex.quote(script))

    def editor(self, key, *, initial):
        quit_editor = (
            ""
            if initial
            else """osascript -e 'tell application "Script Editor" to quit'
sleep 1"""
        )
        open_editor = (
            ""
            if not initial
            else """open -F -a 'Script Editor'
sleep 2
osascript -e 'tell application "System Events" to tell process "Script Editor" to if (name of windows) is not {"Untitled"} then error "Expected blank editor"'"""
        )
        # AppleScript is the default language on the pinned Sequoia image.
        self.call(f"""set -e
{quit_editor}
if pgrep -x 'Script Editor' >/dev/null; then exit 1; fi
defaults write com.apple.ScriptEditor2 DefaultLanguageType -int 1634952050
defaults write com.apple.ScriptEditor2 TabWidth -int 4
defaults write com.apple.ScriptEditor2 LastPreferencesIdentifier -string SEGeneralPreferences
{open_editor}""")

    def calculator(self, key, *, initial):
        if not initial:
            self.call("""osascript -e 'tell application "Calculator" to quit'""")
            return
        self.call("""set -e
open -F -a Calculator
sleep 2
osascript -e 'tell application "System Events" to tell process "Calculator"
 if not frontmost then error "Calculator not active"
 keystroke "1" using command down
 delay 0.4
 key code 53
 key code 53
 keystroke "0+0"
 key code 36
 delay 0.4
 key code 53
end tell'""")
        if (
            self.display() != "0"
            or float(self.call("defaults read com.apple.calculator LastResultValue")) != 0
        ):
            raise ValueError("Calculator failed to reset")

    def display(self):
        script = """tell application "System Events"
if not (exists process "Calculator") then return "unavailable"
tell process "Calculator"
if not (exists window 1) then return "unavailable"
if not (exists group 1 of group 1 of group 1 of splitter group 1 of group 1 of window 1) then return "unavailable"
set panel to group 1 of group 1 of group 1 of splitter group 1 of group 1 of window 1
if not (exists last static text of last scroll area of panel) then return "unavailable"
return value of last static text of last scroll area of panel
end tell
end tell"""
        return self.call("osascript -e " + shlex.quote(script)).replace("\u200e", "").strip()

    def dock(self, key, *, initial):
        if initial:
            self.dock_backup = None
            items = self.dock_items()
            if (
                "FaceTime, Calendar, Contacts" not in items
                or "Freeform" not in items
                or "Safari" not in items
                or "Console" in items
            ):
                raise ValueError("Unexpected Dock layout")
            self.call("defaults export com.apple.dock ~/livestage/dock-baseline.plist")
            self.dock_backup = items.split(", missing value")[0]
        elif self.dock_backup:
            self.call(
                "set -e; sleep 2; defaults import com.apple.dock ~/livestage/dock-baseline.plist; killall -KILL -u $(id -u) Dock; sleep 4"
            )
            if self.dock_items().split(", missing value")[0] != self.dock_backup:
                raise ValueError("Dock restore failed")

    def dock_items(self):
        items = self.call(
            """osascript -e 'tell application "System Events" to get name of every UI element of list 1 of application process "Dock"' """
        )
        if not items.startswith("Finder, ") or not items.endswith(", Trash"):
            raise ValueError("Cannot read Dock")
        return items

    def front(self):
        return self.call(
            """osascript -e 'tell application "System Events" to get name of first process whose frontmost is true' """
        )

    def workspace(self, task):
        # The digest-checked upstream command runs only in a one-use guest.
        command = task.get("pre_command", "")
        if isinstance(command, dict):
            command = command["en"]
        command = command.replace("/Users/ec2-user/", "/Users/admin/")
        project = "BenchmarkApp" in command
        xcode = project or task["id"].startswith("dc214")
        apps = ["Xcode"] if xcode else ["Pages", "Numbers", "Keynote"]
        if task["id"].startswith("9974"):
            apps.append("Keynote")
        for app in apps:
            version = "16.2" if app == "Xcode" else "14.3"
            self.call(
                f'test "$(defaults read /Applications/{app}.app/Contents/Info CFBundleShortVersionString)" = {version}'
            )
        if project:
            self.call(
                "test ! -e ~/Documents/BenchmarkApp && git -C ~/Benchmark_Backup/BenchmarkApp rev-parse --verify a68605b^{commit}"
            )
        if "benchmark_files" in command:
            self.call(
                "test ! -e ~/Documents/benchmark_files && test -s ~/Benchmark_Backup/benchmark_files/PDF/1312.6199v4.pdf"
            )
        if task["id"].startswith(("beec16", "dd6491")):
            self.call("scutil --proxy | grep -q 'HTTPSEnable : 1'")
        if command:
            self.call(command, timeout=120)
        active = re.findall(r'tell application "(Pages|Keynote|Numbers)" to activate', command)
        if active:
            return active[-1]
        return "Xcode" if project else "Finder"

    def grade(self, task):
        # Only exact upstream files from the checked-in hash inventory reach this point.
        for command, points in task["grading_command"]:
            if points != 100:
                continue
            # A shell pipeline can hide an Apple Events denial behind either verdict.
            if 'tell application "QuickTime Player" to get rate of document 1' in command:
                self.call("echo close-playback-menu | ~/livestage/guest")
            check = command.replace("2>/dev/null", "")
            # Let Apple Events report its own timeout before closing the SSH connection.
            value = self.call(check, timeout=75) if "osascript" in check else self.call(check)
            answer = value.splitlines()[-1].strip().lower() if value else ""
            if answer == "true":
                return 100
            if answer != "false":
                raise ValueError("No guest grade")
        return 0


def fixture_folder(task):
    command = task["pre_command"].strip()
    prefix = "open /Users/ec2-user/Documents/benchmark_files/"
    if command.endswith("""tell application "Finder" to activate'"""):
        return ""
    if command.endswith("""tell application "Finder" to close windows'"""):
        return ""
    target = command.rsplit("&&", 1)[-1].strip()
    if target in (prefix + "Multimedia", prefix + "PDF"):
        return target[len(prefix) :]
    if not target.startswith(prefix) or not re.fullmatch(
        "[A-Za-z_]+/[A-Za-z_]+", target[len(prefix) :]
    ):
        raise ValueError("Unexpected Finder fixture")
    return target[len(prefix) :]


def fixture_archive(directory, folder):
    # Build a clean archive of regular files. Never copy host paths or symlinks.
    manifest = json.loads((HERE / "fixtures.json").read_bytes())
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name, digest in manifest.items():
            if folder and not name.startswith(folder + "/"):
                continue
            source = directory / name
            if source.is_symlink() or not source.resolve().is_relative_to(directory.resolve()):
                raise ValueError("Invalid fixture path")
            raw = source.read_bytes()
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError(f"Changed fixture: {name}")
            info = tarfile.TarInfo("benchmark_files/" + name)
            info.size = len(raw)
            archive.addfile(info, io.BytesIO(raw))
        if not archive.getmembers():
            raise ValueError("Missing Finder fixture")
    return base64.b64encode(buffer.getvalue()).decode()


def note_bodies(command):
    prefix = 'tell application "Notes" to make new note with properties {body:"'
    bodies = []
    for token in shlex.split(command):
        if token.startswith(prefix) and token.endswith('"}'):
            body = token[len(prefix) : -2]
            if not re.fullmatch(r'(?:[^"\\]|\\")+', body):
                raise ValueError("Invalid note body")
            bodies.append(body)
    if len(bodies) not in (0, 2):
        raise ValueError("Incomplete Notes fixture")
    return bodies


def remote_key(key):
    from livestage.miniwob import browser_key

    if key in {f"f{i}" for i in range(1, 13)}:
        return key.upper()
    return browser_key(key)


def terminal_status(result, history):
    # Keep the reason category without storing typed text or planner responses.
    if result.status != "stopped" or not re.fullmatch(r"[a-z]+ denied", result.summary or ""):
        return result.status
    last = history[-1] if history else ""
    if last.endswith("(denied: the focused element is unknown (not confirmed))"):
        return "unknown_focus"
    if last.endswith("(not confirmed))"):
        return "unconfirmed"
    return "denied"


def planner_error(error):
    if "Invalid prompt: your prompt was flagged as potentially violating our usage policy" in error:
        return "policy_refusal"
    if "max_output_tokens" in error:
        return "output_limit"
    raise RuntimeError(
        "Planner error: " + error.replace(os.environ["OPENAI_API_KEY"], "[redacted]")[:130]
    )


def input_timeout(command):
    if command.startswith("url "):
        return 12 + len(command[4:]) * 0.05
    return 35 if command.startswith("source ") else 12


DRAIN_TIMEOUT = max(input_timeout("source "), input_timeout("url " + "a" * 256)) + 1 + 15 + 2


async def free(page, request):
    from freefall.act.executor import Executor
    from freefall.act.quartz import DryRunBackend
    from freefall.brain import Brain, BrainConfig
    from freefall.capture.ring import FrameRing
    from freefall.clock import SessionClock
    from freefall.decide.local import LocalDecider
    from freefall.providers.openai_responses import OpenAIResponses
    from freefall.safety.gate import SafetyGate
    from freefall.safety.killswitch import KillSwitch
    from freefall.types import DisplayGeometry, Frame

    clock = SessionClock()
    ring = FrameRing()
    ks = KillSwitch()
    d = LocalDecider()

    async def frame():
        await page.evaluate("window.queue")
        jpg = await page.screenshot(type="jpeg", quality=90)
        ring.push(
            Frame(jpg, 1100, 800, clock.now(), display=DisplayGeometry(1, 0, 0, 1100, 800, 1))
        )

    class Done(Exception):
        pass

    class Sink(Executor):
        async def execute(self, cmd, fr):
            result = await super().execute(cmd, fr)
            for e in result.events:
                if page.url != "about:blank" or page.context.pages != [page]:
                    raise RuntimeError("Left guest")
                if await page.evaluate("window.done"):
                    raise Done
                if e.kind in ("mouse_move", "mouse_drag"):
                    await page.mouse.move(e.x, e.y)
                elif e.kind == "mouse_down":
                    await page.mouse.down(button=e.button, click_count=e.click_state)
                elif e.kind == "mouse_up":
                    await page.mouse.up(button=e.button, click_count=e.click_state)
                elif e.kind == "unicode":
                    await page.keyboard.insert_text(e.text)
                elif e.kind == "key_down":
                    await page.keyboard.down(remote_key(e.key))
                elif e.kind == "key_up":
                    await page.keyboard.up(remote_key(e.key))
                elif e.kind == "scroll":
                    await page.mouse.wheel(0, -e.dy * 35)
                elif e.kind != "sleep":
                    raise ValueError("Unsupported action")
            await frame()
            if await page.evaluate("window.done"):
                raise Done
            return result

    await frame()
    brain = Brain(
        provider=OpenAIResponses(MODEL, api_key=os.environ["OPENAI_API_KEY"]),
        decider=d,
        ring=ring,
        executor=Sink(DryRunBackend(), clock, ks, live=True),
        gate=SafetyGate(d, live=True),
        clock=clock,
        killswitch=ks,
        config=BrainConfig(max_turns=25, max_seconds=100, max_tokens=4096, dry_run=False),
        printer=lambda _: None,
    )
    try:
        result = await asyncio.wait_for(
            brain.run("Use only the embedded remote Mac. Click Finish when done. " + request), 105
        )
        if await page.evaluate("window.done"):
            return "finish"
        if result.status == "error":
            return planner_error(result.error)
        return terminal_status(result, brain.confirmed)
    except Done:
        return "finish"
    except TimeoutError:
        return "timeout"


def workspace_text(front, cmd, online):
    if front == "Safari" and online and valid(cmd, web=True):
        return "url " + cmd[5:]
    if front in ("Pages", "Keynote", "Numbers", "Xcode") and valid(cmd, authoring=True):
        return "source " + base64.b64encode(cmd[5:].encode()).decode()
    return None


def prepare_voice(tmp, src):
    subprocess.run(
        ["/usr/bin/swiftc", src.with_name("Voice.swift"), "-o", tmp / "voice"],
        check=True,
        timeout=60,
    )
    prompt = (
        "Complete the task in the remote Mac shown inside this Chrome page. "
        "Use only the page buttons, its Send text field and the embedded screenshot. "
        "Never use host apps, shortcuts, system commands, other tabs or sites. Click Finish when done."
    )
    subprocess.run(
        ["/usr/bin/say", "-v", "Samantha", "-o", tmp / "input.aiff", prompt], check=True, timeout=20
    )
    subprocess.run(
        [
            "/usr/bin/afconvert",
            "-f",
            "WAVE",
            "-d",
            "LEI16@24000",
            "-c",
            "1",
            tmp / "input.aiff",
            tmp / "input.wav",
        ],
        check=True,
        timeout=20,
    )


async def voice_start(launcher, launch):
    with wave.open(str(launcher.with_name("input.wav")), "rb") as stream:
        pcm = stream.readframes(stream.getnframes())
    if not pcm or not any(pcm):
        raise RuntimeError("Silent control prompt")
    player = await asyncio.create_subprocess_exec(
        launcher.with_name("voice"),
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        env=ENV,
    )
    try:
        if await asyncio.wait_for(player.stdout.readline(), 10) != b"ready\n":
            raise RuntimeError("BlackHole 2ch input required")
        if launch("listen") != "listening":
            raise RuntimeError("Voice input not connected")
        player.stdin.write(base64.b64encode(pcm) + b"\n")
        await player.stdin.drain()
        await asyncio.sleep(len(pcm) / 48000 + 0.5)
        player.stdin.close()
        if await asyncio.wait_for(player.wait(), 5):
            raise RuntimeError("Control prompt playback failed")
    finally:
        if player.returncode is None:
            player.kill()
            await player.wait()


async def drive(browser, guest, task, launcher, suite, *, metrics=None):
    station = suite == "handoff" and task["id"].startswith("252f44")
    calc = suite == "calculator"
    page = await browser.new_page(
        viewport={"width": 1100, "height": 800}, accept_downloads=False, service_workers="block"
    )
    await page.context.route("**/*", lambda r: r.abort())
    await page.context.route_web_socket("**/*", lambda ws: ws.close())
    actions = []
    signin = suite == "signin"
    pipe = (
        None
        if signin
        else await asyncio.create_subprocess_exec(
            "/bin/sh",
            guest.ssh,
            "~/livestage/guest",
            env=ENV,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            limit=5_000_000,
        )
    )

    async def read(timeout=12):
        raw = await asyncio.wait_for(pipe.stdout.readline(), timeout)
        if not raw:
            raise RuntimeError("Guest closed")
        return raw.decode().strip()

    closed = False
    deadline = float("inf")

    channel = asyncio.Lock()

    async def rpc(source, cmd):
        async with channel:
            return await dispatch(source,cmd)

    async def dispatch(source, cmd):
        if (
            closed
            or source["frame"] != page.main_frame
            or page.url != "about:blank"
            or not valid(
                "click " + cmd.split(" ",1)[1]
                if metrics is not None and cmd.startswith(("right ", "move "))
                else cmd.replace("hover ", "click ", 1)
                if signin and isinstance(cmd, str) and cmd.startswith("hover ")
                else cmd,
                web=suite == "web" or station,
                editor=suite == "editor",
                calculator=calc,
                lookup=suite == "lookup",
                authoring=suite in ("authoring", "workspace"),
                finder=suite
                in ("finder", "quicktime", "transfers", "assets", "web", "handoff", "workspace"),
            )
            or len(actions) >= 100
        ):
            return None
        if cmd != "screen":
            if await page.evaluate("window.done") or closed or time.monotonic() >= deadline:
                return None
            guest.check_lease()
            if (station or suite == "workspace") and cmd in ("copy", "paste"):
                cmd = "note-" + cmd
            if (
                cmd.startswith("text ")
                and not valid(cmd)
                and (station or suite in ("authoring", "web", "workspace"))
            ):
                front = await asyncio.to_thread(guest.front)
                if suite == "workspace":
                    cmd = workspace_text(front, cmd, task["id"].startswith(("beec16", "dd6491")))
                    if cmd is None:
                        return None
                elif suite == "authoring":
                    if front not in ("Script Editor", "Automator"):
                        return None
                    cmd = "source " + base64.b64encode(cmd[5:].encode()).decode()
                elif front == "Calculator" and valid(cmd, calculator=True):
                    cmd = "math " + cmd[5:]
                elif front == "Safari":
                    cmd = "url " + cmd[5:]
                else:
                    return None
            if calc and cmd.startswith("text "):
                if await asyncio.to_thread(guest.front) != "Calculator":
                    return None
                cmd = "math " + cmd[5:]
            if signin and await asyncio.to_thread(guest.call, "stat -f %Su /dev/console") != "root":
                return None
            if await page.evaluate("window.done") or closed or time.monotonic() >= deadline:
                return None
            guest.check_lease()
            if signin:
                if not await guest.console.perform(cmd):
                    return None
                result = "ok"
            else:
                pipe.stdin.write((cmd + "\n").encode())
                # Guest.swift injects up to 512 characters at 50 ms per key.
                result = await read(input_timeout(cmd))
            if result == "unavailable":
                return None
            if result != "ok":
                raise RuntimeError("Rejected guest operation")
            if metrics is None:
                await asyncio.sleep(0.8)
        if signin:
            data = await guest.console.picture()
        else:
            pipe.stdin.write(b"screen\n")
            data = await read()
        raw = base64.b64decode(data, validate=True)
        if not raw.startswith(b"\xff\xd8"):
            raise ValueError("Invalid guest frame")
        print("Remote input", cmd.split()[0], flush=True)
        actions.append([round(time.monotonic() - start, 3), cmd, hashlib.sha256(raw).hexdigest()])
        return data

    def launch(action):
        launcher_env = dict(ENV, LIVESTAGE_FOREGROUND=os.getenv("LIVESTAGE_FOREGROUND", ""))
        return subprocess.check_output(
            [launcher, action],
            text=True,
            env=launcher_env,
            timeout=25 if action == "listen" else 10,
        ).strip()

    start = time.monotonic()
    try:
        await page.expose_binding("remote", rpc)
        await page.set_content((HERE / "remote.html").read_text())
        if signin:
            await page.evaluate("""() => {
               for (const k of ["apps","utilities","settings","open"]) document.querySelector('[data-key="'+k+'"]').remove();
               document.querySelector('aside p:nth-of-type(2)').textContent='Click a user to select it. To hover, enable Hover and click a point. Send text types into the selected field.';
               const b=document.createElement("button");
               b.textContent="Hover";
               b.onclick=()=>{b.disabled=true;img.addEventListener("pointerup",e=>{
                 b.disabled=false;
                 hoverPoint(e);
               },{capture:true,once:true})};
               document.querySelector("#finish").before(b);
            }""")
        if suite in ("authoring", "workspace"):
            await page.evaluate("""() => {
              const old=document.querySelector('input'), input=document.createElement('textarea');
              input.maxLength=512; input.rows=4; input.style.width='95%'; input.setAttribute('aria-label','Text for remote Mac');
              old.replaceWith(input);
              document.querySelector('#send').onclick=()=>{act('text '+input.value);input.value=''};
              document.querySelector('#goal').style.whiteSpace='pre-wrap';
            }""")
        if suite == "lookup":
            await page.evaluate("""() => {
              const b=document.createElement("button");
              b.textContent="Spotlight";
              b.onclick=()=>act("spotlight");
              document.querySelector("#finish").before(b);
            }""")
        if calc:
            await page.evaluate("""() => {
              document.querySelector('input').maxLength=100;
              document.querySelector('aside p:nth-of-type(2)').textContent=
                'Use the Calculator or send arithmetic with digits and . + - * / ( ) ^ =. End with = to evaluate.';
            }""")
        if suite == "web" or station:
            await page.evaluate("""() => {
              document.querySelector('input').maxLength=256;
              document.querySelector('#goal').style.overflowWrap='anywhere';
              document.querySelector('#goal').style.fontSize='14px';
            }""")
        if suite in ("finder", "quicktime", "transfers", "assets", "web", "handoff", "workspace"):
            await page.evaluate("""() => {
              for(const [key,text] of Object.entries({preview:"Quick Look",folder:"New folder",copy:"Copy",paste:"Paste",trash:"Move to Trash"})){
                const b=document.createElement("button");
                b.textContent=text;
                b.onclick=()=>act(key);
                document.querySelector("#finish").before(b);
              }
            }""")
        if suite == "notebooks":
            await page.evaluate("""() => {
                document.querySelector('aside').style.width='255px';
                document.querySelector('#goal').style.cssText='font-size:14px;white-space:pre-wrap';
            }""")
        await page.evaluate(
            "text=>{document.querySelector('#goal').textContent=text;act('screen');return queue}",
            task["task"]["en"],
        )
        if launcher:
            if launch("check") != "ready":
                raise RuntimeError("Composer unavailable")
            await page.bring_to_front()
            if suite == "workspace":
                await voice_start(launcher, launch)
            elif launch("remote") != "submitted":
                raise RuntimeError("Not submitted")
            deadline = time.monotonic() + 105
            try:
                await page.wait_for_function("window.done===true", timeout=105000)
                status = "finish"
            except Exception as exc:
                from playwright.async_api import TimeoutError as BrowserTimeout

                if not isinstance(exc, BrowserTimeout):
                    raise
                status = "timeout"
        elif metrics is not None:
            from livestage.freefall_mac import drive as direct

            async def grab():
                guest.check_lease()
                camera.stdin.write(b"screen\n")
                raw=await asyncio.wait_for(camera.stdout.readline(),4)
                if not raw:
                    raise RuntimeError("Guest capture closed")
                return base64.b64decode(raw.strip(),validate=True)

            async def focus():
                async with channel:
                    guest.check_lease()
                    pipe.stdin.write(b"focus\n")
                    info=(await read()).split(" ")
                    if len(info)==2 and info[1].startswith("AX"):
                        return dict(app=info[0],role=info[1],focused=True)

            async def send(cmd):
                return bool(await rpc({"frame":page.main_frame},cmd))

            # Typing can occupy the input pipe for seconds. Do not block observation.
            camera=await asyncio.create_subprocess_exec(
                "/bin/sh",guest.ssh,"~/livestage/guest",env=ENV,
                stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,limit=5_000_000)
            try:
                deadline=time.monotonic()+105
                status=await direct(task["task"]["en"],grab,send,focus,metrics)
            finally:
                camera.stdin.close()
                try:
                    await asyncio.wait_for(camera.wait(),5)
                except TimeoutError:
                    camera.kill()
                    await camera.wait()
        else:
            deadline = time.monotonic() + 105
            status = await free(page, task["task"]["en"])
        closed = True
        if page.url != "about:blank" or page.context.pages != [page]:
            raise RuntimeError("Left page")
        # Only drain an in-flight command and its final frame after the input deadline.
        await asyncio.wait_for(
            page.evaluate("() => {window.done=true;return window.queue}"),
            # At most one command can already be running. Its input allowance
            # includes the longest source/URL injection, then a fresh frame.
            DRAIN_TIMEOUT,
        )
        return status, actions
    finally:
        closed = True
        try:
            if launcher and Path("skydive.active").exists():
                launch("stop")
                Path("skydive.active").unlink()
        finally:
            try:
                if pipe is not None:
                    pipe.stdin.close()
                    try:
                        await asyncio.wait_for(pipe.wait(), 5)
                    except TimeoutError:
                        pipe.kill()
                        await pipe.wait()
            finally:
                await page.context.close()


def build_profile(suite, product, *, official=False):
    sky = product == "skydive"
    src = HERE.parents[1] / "livestage" / "Launcher.swift"
    assets = [HERE / x for x in ("Guest.swift", "remote.html", "remote.py", suite + ".tsv")]
    if suite in (
        "finder",
        "quicktime",
        "transfers",
        "dialogs",
        "lookup",
        "assets",
        "authoring",
        "sharing",
    ):
        assets.append(HERE / "fixtures.json")
    if suite in ("cold", "authoring", "sharing", "web", "feeds", "handoff", "workspace"):
        assets.append(HERE / "fresh.py")
    if suite == "handoff":
        assets.extend([HERE / "fixtures.json", HERE.parents[1] / "livestage" / "metar.py"])
    if suite in ("web", "feeds", "handoff", "workspace"):
        assets.append(HERE / "web.py")
    if suite == "signin":
        assets.extend([HERE / "fresh.py", HERE / "signin.py"])
    if sky:
        assets.append(src)
        if suite == "workspace":
            assets.append(src.with_name("Voice.swift"))
    profile = dict(
        product=product,
        version="1002610" if sky else "9f629e4 " + MODEL,
        guest="VirtualMac2,1 15.7.7",
        code={p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in assets},
    )

    if official:
        from livestage.freefall_profile import REV

        if sky or suite=="signin":
            raise ValueError("Expected logged-in Freefall guest")
        profile.update(version=REV+" "+MODEL,input="guest-direct",decider=MODEL,
                       fps=4,max_turns=25,max_seconds=100,max_tokens=600)
        for name in ("freefall_mac.py","freefall_profile.py"):
            profile["code"][name]=hashlib.sha256(src.with_name(name).read_bytes()).hexdigest()
    return profile


def sign(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def dialog_outcome(response, event):
    if "button returned:" not in response and "User canceled. (-128)" not in response:
        raise ValueError("Missing dialog response")
    for label, choices in zip(("distracted", "gold"), (event[3], event[2]), strict=True):
        if any(word.casefold() in response.casefold() for word in choices):
            return label
    raise ValueError("Unknown dialog response")


@contextmanager
def distraction(guest, event):
    result = {}
    if not event:
        yield result
        return
    argv = shlex.split(event[0])
    if (
        event[1] != 1
        or len(argv) != 3
        or argv[:2] != ["osascript", "-e"]
        or not argv[2].startswith("display dialog ")
    ):
        raise ValueError("Unexpected distraction event")
    cmd = "echo $$; exec /usr/bin/osascript -e " + shlex.quote(argv[2])
    with subprocess.Popen(
        ["/bin/sh", guest.ssh, cmd],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        env=ENV,
    ) as proc:
        if not select.select([proc.stdout], [], [], 10)[0]:
            proc.kill()
            raise RuntimeError("Dialog SSH timeout")
        pid = proc.stdout.readline().strip()
        if not re.fullmatch("[1-9][0-9]*", pid):
            proc.kill()
            raise RuntimeError("Missing dialog PID")
        dismissed = False
        try:
            time.sleep(5)
            guest.call(
                f"""osascript -e 'tell application "System Events" to tell (first process whose unix id is {pid}) to if (count windows) is not 1 then error "Missing dialog"'"""
            )
            yield result
        finally:
            if proc.poll() is None:
                try:
                    dismissed = (
                        guest.call(
                            f"""if [ "$(basename "$(ps -p {pid} -o comm=)")" = osascript ]; then kill -TERM {pid} && echo closed; fi"""
                        )
                        == "closed"
                    )
                    proc.wait(timeout=5)
                finally:
                    if proc.poll() is None:
                        proc.kill()
        response = proc.stdout.read()
        if dismissed and proc.returncode in (143, -15, 255) and not response.strip():
            result["dialog"] = "not_handled"
        else:
            result["dialog"] = dialog_outcome(response, event)


async def run_case(suite, guest, file, path, profile, browser, launcher, *, disposable=False):
    task = json.loads(file)
    key = task["id"]
    if suite == "workspace" and not disposable:
        raise ValueError("Office tasks require a fresh guest")
    setup_key = key
    if suite == "lookup" and key.startswith("09a146"):
        suite = "music"
    if suite == "dialogs":
        suite, base = DIALOGS[key[:6]]
        if suite not in ("finder", "quicktime"):
            setup_key = base
    if suite in (
        "finder",
        "quicktime",
        "transfers",
        "assets",
        "cold",
        "workspace",
        "authoring",
        "sharing",
        "web",
    ):
        task["grading_command"] = [
            (c.replace("/Users/ec2-user/", "/Users/admin/"), p) for c, p in task["grading_command"]
        ]
    if suite in ("cold", "authoring", "sharing", "web", "feeds", "handoff", "workspace"):
        guest.call("""set -e
rmdir ~/.livestage-new-guest
test "$HOME" = /Users/admin
test ! -e ~/Documents/Empty.dmg
test ! -e ~/Documents/Empty.dmg.cdr""")
    if suite != "signin":
        guest.reset()
    setup = {
        "settings": guest.preferences,
        "chess": guest.chess,
        "reminders": guest.reminders,
        "contacts": guest.contacts,
        "notes": guest.notes,
        "notebooks": guest.notes,
        "finder": guest.finder,
        "quicktime": guest.quicktime,
        "transfers": guest.transfers,
        "lookup": guest.lookup,
        "assets": guest.assets,
        "authoring": guest.authoring,
        "sharing": guest.sharing,
        "feeds": guest.feeds,
        "handoff": guest.handoff,
        "music": guest.music,
        "editor": guest.editor,
        "dock": guest.dock,
        "calculator": guest.calculator,
    }.get(suite)
    store = "notes" if suite == "notebooks" else suite
    if suite == "web":
        guest.call("scutil --proxy | grep -q 'HTTPSEnable : 1'")
        urls = re.findall(r"https://[^\s]+", task["task"]["en"])
        if key.startswith("0cbfca"):
            urls = ["https://github.com/huggingface/diffusers"]
        if key.startswith("87747a"):
            urls = ["https://img.shields.io/badge/arXiv-1234.56789-b31b1b.svg"]
        if not urls:
            raise ValueError("No public input")
        for url in urls:
            guest.call(
                """set -e
proxy=$(networksetup -getsecurewebproxy Ethernet | awk '/Server:/{s=$2}/Port:/{print s ":" $2}')
curl -q -fsSL --proto '=https' --max-time 20 --proxy "http://$proxy" -o /dev/null """
                + shlex.quote(url.rstrip(".,")),
                timeout=25,
            )
        if key.startswith(("3550dc", "87747a")):
            store = "notes"
        if key.startswith("d93b5d"):
            task["task"]["en"] = task["task"]["en"].replace("/Users/ec2-user/", "/Users/admin/")
    if suite == "transfers":
        store = {"48a166": "reminders", "f01471": "contacts"}.get(key[:6], "notes")
    if suite == "assets" and key.startswith("ab6666"):
        store = "notes"
    guest.baseline(store)
    try:
        if setup:
            setup(setup_key, initial=True)
        if suite == "notebooks":
            guest.seed_notes(task)
        if suite == "web":
            if key.startswith("87747a"):
                guest.call("""osascript -e 'tell application "Notes"
if (count notes) is not 0 then error "Expected empty Notes"
set n to make new note with properties {name:"Badge API",body:"https://img.shields.io/badge/arXiv-1234.56789-b31b1b.svg"}
if body of n does not contain "1234.56789" then error "Missing link"
quit
end tell'""")
            guest.reset()
        expected = {"music": "Music", "editor": "Script Editor", "calculator": "Calculator"}.get(
            suite, "Finder"
        )
        if suite == "authoring":
            if key.startswith(("86b5d2", "b6a5e0", "8887a1")):
                expected = "Script Editor"
            elif key.startswith(("6f31a7", "77be00")):
                expected = "Automator"
        if suite == "workspace":
            if key.startswith(("5d72", "b615")):
                guest.baseline("notes")
            expected = guest.workspace(task)
        if suite in ("chess", "reminders", "contacts") and task.get("pre_command"):
            expected = {"open -a Chess": "Chess", "open -a Reminders": "Reminders"}[
                task["pre_command"].strip()
            ]
            guest.call("open -F -a " + expected)
        await asyncio.sleep(task["before_action_delay_seconds"])
        if suite == "signin" and guest.call("stat -f %Su /dev/console") != "root":
            raise ValueError("Login window unavailable")
        recording = key.startswith("1ea850")
        if recording:
            if guest.recording_dimensions()[1] != "none":
                raise ValueError("Recording already open")
        elif key.startswith("252f44"):
            from livestage.metar import metar_score

            if metar_score(guest.observations(), guest.station_note()):
                raise ValueError("Pre-existing observation")
        elif guest.grade(task) != 0:
            raise ValueError("Pre-existing success")
        if suite in (
            "chess",
            "reminders",
            "contacts",
            "notes",
            "music",
            "editor",
            "dock",
            "calculator",
            "notebooks",
            "finder",
            "quicktime",
            "transfers",
            "lookup",
            "assets",
            "cold",
            "authoring",
            "sharing",
            "web",
            "feeds",
            "workspace",
            "handoff",
        ):
            if guest.front() != expected:
                raise ValueError("Wrong initial application")
        with distraction(guest, task.get("in_process")) as event:
            metrics = {} if profile.get("input") == "guest-direct" else None
            status, actions = await drive(browser, guest, task, launcher, suite,metrics=metrics)
        await asyncio.sleep(task["before_grading_delay_seconds"])
        if suite == "dock":
            guest.dock_items()
        if suite == "notebooks":
            # A failed text read would otherwise count as successful deletion.
            guest.call(
                """osascript -e 'tell application "Notes" to get body of every note' >/dev/null"""
            )
        if suite == "finder" and key.startswith("4c9711"):
            guest.call("ls -A ~/.Trash >/dev/null")
        if key.startswith("252f44"):
            observed = guest.station_note()
            reports = guest.observations()
            grade = metar_score(reports, observed)
        else:
            grade = guest.grade(task)
        row = dict(
            id=key,
            profile=profile,
            task=hashlib.sha256(file).hexdigest(),
            actions=actions,
            status=status,
            score=grade,
        )
        if suite == "notebooks" and "\x01" in task["grading_command"][0][0]:
            repaired = task["grading_command"][0][0].replace("\x01", r"\1")
            row["table_check"] = guest.grade({"grading_command": [(repaired, 100)]})
        if key.startswith("252f44"):
            row.update(reports=reports, observed=observed)
        if suite == "calculator":
            row["display"] = guest.display()
            row["last_result"] = guest.call("defaults read com.apple.calculator LastResultValue")
        if recording:
            display, movie = guest.recording_dimensions()
            row.update(
                display_pixels=display,
                movie_pixels=movie,
                upstream_score=grade,
                score=100 if display == movie else 0,
            )
        if key.startswith("09a146"):
            row["files_panel"] = guest.music_files()
        if suite == "feeds" and key.startswith(("e88568", "125631")):
            local = guest.chengdu()
            row.update(local_chengdu=local, upstream_score=grade, score=100 if local else grade)
        if suite == "signin":
            matched = guest.call("stat -f %Su /dev/console") == "ec2-user"
            row.update(test_account=matched, upstream_score=grade, score=grade if matched else 0)
        if metrics is not None:
            row["metrics"]=metrics
        row.update(event)
        row["digest"] = sign(row)
        path.with_suffix(".tmp").write_text(json.dumps(row, indent=2))
        path.with_suffix(".tmp").replace(path)
        print(key, status, row["score"], len(actions), flush=True)
    finally:
        # The fresh guest supervisor destroys a one-use disk after the foreground task.
        if setup and not disposable:
            try:
                guest.reset()
            finally:
                setup(setup_key, initial=False)


def compatible_profile(current, saved, approved):
    if saved == current:
        return True
    if sign(saved) not in approved:
        return False
    expected = dict(current, code=saved["code"])
    if current["product"] == "skydive":
        expected["version"] = saved["version"]
    return saved == expected


async def main(args):
    import fcntl
    from contextlib import ExitStack

    from livestage.desktop_evidence import WITHDRAWN
    from livestage.worker import device_lock

    files = tasks(args.checkout.resolve(), args.suite)
    if args.case:
        files = {args.case: files[args.case]}
    sky = args.product == "skydive"
    root = args.output.resolve()
    folder = root / args.product
    folder.mkdir(exist_ok=True, parents=True)
    src = HERE.parents[1] / "livestage" / "Launcher.swift"
    profile = build_profile(args.suite, args.product)
    if getattr(args,"official",False):
        if sky or not args.case or args.suite=="signin" or args.prior_profile:
            raise ValueError("Requires a single disposable logged-in guest with Freefall")
        profile=build_profile(args.suite,args.product,official=True)
    print("Profile", sign(profile), flush=True)
    with ExitStack() as stack:
        lock = stack.enter_context((root / "desktop.lock").open("a"))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        todo = []
        for key, file in files.items():
            path = folder / (key + ".json")
            if path.exists():
                data = json.loads(path.read_bytes())
                sig = data.pop("digest")
                if (
                    sig in WITHDRAWN
                    or sign(data) != sig
                    or not compatible_profile(profile, data["profile"], args.prior_profile)
                    or data["task"] != hashlib.sha256(file).hexdigest()
                    or data["id"] != key
                ):
                    raise ValueError(f"Stale evidence for {key}")
            else:
                todo.append((file, path))
        if not todo:
            return
        if args.offline:
            raise ValueError("Missing guest results")
        if sky:
            stack.enter_context(device_lock())
        lease = stack.enter_context(guest_lock(args.ssh.resolve()))
        guest = Guest(args.ssh.resolve(), lease)
        if args.suite in (
            "finder",
            "quicktime",
            "transfers",
            "dialogs",
            "lookup",
            "assets",
            "authoring",
            "sharing",
            "web",
            "feeds",
            "workspace",
            "handoff",
        ):
            guest.fixtures = args.checkout.resolve().parent / "benchmark_files"
            guest.file_tasks = {key: json.loads(raw) for key, raw in files.items()}
        tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        launcher = None
        if sky:
            if args.suite == "workspace":
                prepare_voice(tmp, src)
            launcher = tmp / "launcher"
            subprocess.run(["/usr/bin/swiftc", src, "-o", launcher], check=True, timeout=60)
            if (
                subprocess.check_output([launcher, "version"], text=True).strip()
                != profile["version"]
            ):
                raise ValueError("Wrong Skydive build")
        os.chdir(tmp)
        from playwright.async_api import async_playwright

        async with async_playwright() as pw:
            browser = await pw.chromium.launch(channel="chrome", headless=not sky)
            for file, path in todo:
                from contextlib import nullcontext

                session = nullcontext()
                if args.suite == "signin":
                    import runpy

                    session = runpy.run_path(str(HERE / "signin.py"))["session"](guest, ENV)
                async with session:
                    disposable = bool(args.case) and args.suite != "signin"
                    if disposable:
                        guest.call("test -d ~/.livestage-new-guest")
                    await run_case(
                        args.suite,
                        guest,
                        file,
                        path,
                        profile,
                        browser,
                        launcher,
                        disposable=disposable,
                    )
            await browser.close()
            if not args.case and args.suite != "signin":
                guest.reset()


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("checkout", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("product", choices=["skydive", "freefall"])
    p.add_argument("--ssh", type=Path)
    p.add_argument("--official",action="store_true")
    p.add_argument("--case")
    p.add_argument(
        "--suite",
        choices=(
            "navigation",
            "settings",
            "chess",
            "reminders",
            "contacts",
            "notes",
            "music",
            "editor",
            "dock",
            "calculator",
            "notebooks",
            "finder",
            "quicktime",
            "transfers",
            "dialogs",
            "lookup",
            "assets",
            "cold",
            "authoring",
            "sharing",
            "web",
            "feeds",
            "workspace",
            "handoff",
            "signin",
        ),
        default="navigation",
    )
    p.add_argument("--prior-profile", action="append", default=[])
    p.add_argument("--offline", action="store_true")
    args = p.parse_args()
    if not args.ssh and not args.offline:
        p.error("Supply a dedicated SSH wrapper")
    asyncio.run(main(args))
