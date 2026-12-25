# macOSWorld desktop tasks

The runner covers a subset of the English tasks in macOSWorld. Each TSV file lists the exact tasks and their SHA-256 hashes. Each product sees the same remote display in Chrome. The product can click or drag on the image, scroll and use the page controls. The guest returns a fresh screenshot after each action. The recording keeps the command, elapsed time and image digest.

## Which environment do I need?

To recalculate the published scores from saved evidence, follow the [reproduction guide](../../docs/reproduce.md). You don't need a VM.

For an upstream run, follow the [macOSWorld AWS guide](https://github.com/showlab/macosworld/blob/e2ca8334b3765537e5c1c428ce57990248a1bb5f/instructions/configure_aws_env.md). The [English snapshots](https://github.com/showlab/macosworld/blob/e2ca8334b3765537e5c1c428ce57990248a1bb5f/constants.py) are `snapshot_used_en` and `snapshot_usedApps_en`. The LiveStage launcher clones local Tart disks and expects a particular guest model, account and desktop state. An AMI ID won't work with this launcher.

For the LiveStage run, [guest-profile.json](guest-profile.json) records the settings of the two local templates. The first 168 tasks used the 50 GB base guest. The 49 tasks in `workspace.tsv` used a 64 GB copy with Pages, Numbers, Keynote and Xcode. The original base image digest wasn't retained. Provision your own licensed installation on Apple hardware. The profile contains no disk, firmware, credentials or app binaries.

The [macOSWorld license](https://github.com/showlab/macosworld/blob/e2ca8334b3765537e5c1c428ce57990248a1bb5f/LICENSE) covers noncommercial use with attribution. Check the terms for the task files, operating system and apps before running or sharing them.

## Test machine

Run Skydive on a Mac or controller VM running macOS 26 or later with Chrome, Python 3.13, uv and the Xcode command line tools. Sign in to Skydive build 1002610 and enable screen capture and Accessibility for the app. Freefall uses revision 9f629e4 and the OpenAI Responses API with gpt-6-luna. Supply OPENAI_API_KEY to the Freefall process.

Use a separate, disposable English Sequoia 15.7.7 Tart guest (VirtualMac2,1) with one 1024 × 768 display, a logged-in admin desktop, Remote Login and Swift. Use host-only networking. The web suite adds a temporary HTTPS proxy for selected sites. Leave personal accounts, shared folders and clipboard integration disabled. Allow the guest SSH session to use screen recording, Accessibility and System Events. Enable Finder under Privacy & Security → Automation for the guest SSH service. The view checks need permission to read Finder windows. Install Klee from Apple in Font Book and verify that STHeiti is present. Dismiss first-run dialogs before saving the clean image.

The example SSH wrapper expects the guest on 192.168.128.2, a dedicated key at ~/.ssh/livestage-guest and a verified guest host key in ~/.ssh/livestage-known-hosts. If provisioning differs, supply a wrapper that accepts one shell command, preserves stdin and checks the guest host key. Use only a trusted, disposable guest.

### Check a prepared guest

Start a disposable copy with `tart run NAME --no-graphics --no-clipboard --no-audio --net-host`. Once Finder opens, run these commands in another terminal from the repository root, replacing NAME with the copy's name.

```sh
export LIVESTAGE_GUEST_IP="$(tart ip NAME)"
python3.13 -I scripts/desktop/guest-profile.py scripts/desktop/ssh.sh
# For the 49 workspace tasks, also check the apps and active developer directory.
python3.13 -I scripts/desktop/guest-profile.py scripts/desktop/ssh.sh --workspace
unset LIVESTAGE_GUEST_IP
tart stop NAME
```

The check reports guest differences. Verify the Tart version, disk size and network on the host. Check permissions, fonts and initial app state separately. Set `LIVESTAGE_BASE` to the **stopped template** for the suite you plan to run. Set `LIVESTAGE_WORKSPACE_BASE` to the second template. If omitted, `workspace` uses the same template as the other suites and requires the editor apps there.

## Run all 217 tasks without AWS

[Browse the 217 tasks](tasks.csv) by template, suite, ID and upstream source. The 14 other upstream tasks are outside this comparison. Each row links to the exact task revision. The suite TSVs drive execution. The launcher checks them against this index before a full live run.

Use Tart 2.43.0 on an Apple Silicon Mac with APFS. Start with a licensed English Sequoia 15.7.7 raw guest named `livestage-sequoia`. Set automatic login for the disposable admin account. With the guest stopped, run `tart set livestage-sequoia --cpu 2 --memory 4096 --display 1024x768`. Configure the base guest as described above and complete the suite setup below, including the sign-in helper. Shut it down, clone it locally with `tart clone livestage-sequoia livestage-office`, then run `tart set livestage-office --disk-size 64` before booting the copy. Install the [workspace apps](#pages-numbers-keynote-and-xcode) from licensed sources on the copy. Use the names of your own templates below if they differ.

Run these commands from the repository root. No AWS account or EC2 instance is needed. The fixture downloader reads the pinned community snapshot over HTTPS. Keep both fixture directories beside the upstream checkout.

```sh
sh scripts/setup-standalone.sh
git clone https://github.com/showlab/macosworld.git out/macosworld
git -C out/macosworld checkout e2ca8334b3765537e5c1c428ce57990248a1bb5f
uv run scripts/desktop/fetch-files.py out/benchmark_files
uv run scripts/desktop/fetch-files.py --project out/BenchmarkApp
.venv/controller/bin/python -I scripts/desktop/inputs.py out/macosworld
export LIVESTAGE_BASE=livestage-sequoia
export LIVESTAGE_WORKSPACE_BASE=livestage-office
export TART_HOME="$HOME/.tart"
export LIVESTAGE_TART="$(command -v tart)"
```

The input check runs offline. It verifies the full upstream task tree, the selected tasks, 57 sample files and the clean Xcode project with its history. Reuse verified directories on restart. To populate an empty workspace guest backup, boot only the workspace guest, set its IP as above and run the following before saving the template.

```sh
COPYFILE_DISABLE=1 tar -C out -cf - BenchmarkApp benchmark_files | sh scripts/desktop/ssh.sh \
  'set -eu; mkdir -p ~/Benchmark_Backup; cd ~/Benchmark_Backup; test ! -e BenchmarkApp; test ! -e benchmark_files; tar -xf -'
```

Shut down both templates. The `all` command starts a disposable copy for each missing trial across all registered suites. Offline verification needs neither Tart nor a provider credential. The final argument selects `freefall`, `skydive` or `both`. The default is `both`. Only the Freefall run needs an API key. The default Skydive controller runs in its own VM. To use the signed-in app on the host Mac, prefix the Skydive command below with `LIVESTAGE_FOREGROUND=1`. This gives Skydive control of the foreground Chrome window. Leave the keyboard and pointer idle until the command exits. The guest still runs headless and needs no ChatGPT login. Run one product at a time per guest.

```sh
sh scripts/desktop/run.sh out/macosworld out/results scripts/desktop/ssh.sh all freefall
sh scripts/desktop/run.sh out/macosworld out/results scripts/desktop/ssh.sh all skydive
sh scripts/desktop/run.sh out/macosworld out/results --offline all both
```

Each suite keeps separate product directories. A restart skips verified records and stops on changed or withdrawn evidence. The offline command requires complete records for both products and writes a paired JSON file per suite.

For a single suite, set `LIVESTAGE_FRESH=1` to use the same disposable copies. The default suite is navigation.

```sh
LIVESTAGE_FRESH=1 sh scripts/desktop/run.sh out/macosworld out/desktop scripts/desktop/ssh.sh navigation freefall
```

Repeat the runner command to resume missing cases. To check existing records without a guest, replace the final wrapper path with `--offline`. A different adapter requires an explicit `--prior-profile` digest to reuse records.

Each task begins with Finder in front and the target window closed. The runner verifies that the full-credit check fails before the trial. It waits the specified grading delay and evaluates the upstream 100-point checks inside the guest. A partial match earns zero on this binary measure. A timeout or a click on Finish still requires an independent guest check.

This subset uses a local guest with a restricted remote control panel. The full macOSWorld suite also requires prepared files, applications and snapshot state. The subset score applies only to these 12 tasks.

## System settings

These 17 English sys_and_interface tasks use the snapshot_used_en baseline. Each has a local preference or volume check and a repeatable reset on the offline guest. Tasks that need an account, a prepared Dock layout or a network connection fall outside this group. Keep the volume control available in the guest even when Tart does not forward sound to the host. Start from a disposable default user with no custom appearance, keyboard, accessibility or Dock preferences. The runner changes these preferences during setup, scoring and cleanup. Revert the guest image before using it for another suite.

```sh
sh scripts/desktop/run.sh out/macosworld out/settings scripts/desktop/ssh.sh settings
sh scripts/desktop/run.sh out/macosworld out/settings --offline settings
.venv/controller/bin/python -I -m livestage.paired out/settings/paired.json out/settings-report
```

A task passes when the guest satisfies a full-credit upstream check. The guest resets the relevant preference before and after each attempt. The browser panel forwards clicks to the disposable VM. The Freefall adapter leaves requests for user confirmation unanswered.

## Apple Chess

The three English Chess tasks check the board material, search depth and player order. Use a disposable guest with no saved games. The runner closes Chess and clears the three preferences between trials. Two tasks start in Chess. The player selection task starts in Finder.

```sh
sh scripts/desktop/run.sh out/macosworld out/chess scripts/desktop/ssh.sh chess
sh scripts/desktop/run.sh out/macosworld out/chess --offline chess
.venv/controller/bin/python -I -m livestage.paired out/chess/paired.json out/chess-report
```

The original grader reads the preferences after 30 seconds. A passing score on player selection says nothing about which menu the agent used to open Chess.

## Reminders

Use the disposable guest with iCloud disabled. Open Reminders once, finish setup and grant the guest SSH session permission to automate Reminders and read local reminders. The only account must be Local, with one empty list named Reminders.

```sh
sh scripts/desktop/run.sh out/macosworld out/reminders scripts/desktop/ssh.sh reminders
sh scripts/desktop/run.sh out/macosworld out/reminders --offline reminders
.venv/controller/bin/python -I -m livestage.paired out/reminders/paired.json out/reminders-report
```

One task starts with a reminder named Call him. The other four start with an empty account. Each grader reads the local store after 30 seconds. The runner records the original list ID before each task. It saves the grade before cleanup and removes additions even when the agent used an unexpected name. A changed account or a missing default list stops the run.

## Contacts

Use an offline Tart guest with just the default Managed via Tart card and no lists. Allow the guest SSH session to automate Contacts and access this local address book. The deletion task starts with a Shopping list. Its initial check must fail before the agent can act.

```sh
sh scripts/desktop/run.sh out/macosworld out/contacts scripts/desktop/ssh.sh contacts
sh scripts/desktop/run.sh out/macosworld out/contacts --offline contacts
.venv/controller/bin/python -I -m livestage.paired out/contacts/paired.json out/contacts-report
```

The remote text field accepts ASCII letters, digits, spaces, periods, colons and hyphens. A full-credit check reads the saved card or group. The Work task requires both the phone number and group membership. A correct phone number alone earns partial credit upstream and counts as a miss in this comparison.

## Notes

Use a disposable offline guest with one empty **On My Mac** account. Open Notes once to dismiss the welcome screen and grant the guest SSH session access to Notes. Each trial starts with Finder in front. Cleanup removes the trial notes, including items in Recently Deleted.

```sh
sh scripts/desktop/run.sh out/macosworld out/notes scripts/desktop/ssh.sh notes
sh scripts/desktop/run.sh out/macosworld out/notes --offline notes
.venv/controller/bin/python -I -m livestage.paired out/notes/paired.json out/notes-report
```

The five tasks use the upstream HTML checks. My Journey and Meeting Minutes require a native title. The grocery list requires list items. The address task checks the order of five addresses and accepts a plain list without checkboxes.

## Music, Script Editor and Dock

Use `music` with an empty Music library and the app volume at 100%. Dismiss the welcome screen and set the list size to Medium. The four tasks cover volume, list size, crossfade settings and a playlist folder named Cyclist. The file location task is excluded because the English control label in Sequoia differs from the text the upstream check requires.

Use `editor` with Script Editor closed. Each task opens a blank document with AppleScript selected and a tab width of four spaces. Text input is limited to two digits. Both tasks require leaving the settings panel open.

Use `dock` with Safari and Freeform in the Dock, FaceTime followed by Calendar and Contacts, and Console absent. The guest uses its own layout in place of the AWS Dock backup. Each trial saves the guest preferences and checks the pinned icons after restoring them. The upstream Console check also accepts a temporary icon.

## Calculator

Use `calculator` for the six arithmetic tasks. Each trial opens Calculator in basic mode and verifies that the display and last saved result both read zero. The control panel accepts clicks and arithmetic expressions. Only Calculator can receive an expression. The guest reads the display and the saved value after the 30-second grading delay.

The upstream score uses the saved value. Entering a number directly can leave the previous saved result unchanged. The negative result in the precedence task also triggers an option parsing error in the upstream grep command. Each task page shows the two readings alongside the original score.

## Pages, Numbers, Keynote and Xcode

The `workspace` suite adds 49 tasks. Set BlackHole 2ch as the default input on the Mac running Skydive. The runner uses Samantha to play a fixed instruction through that device. The task itself appears on screen. Allow microphone access for Skydive before starting. On the disposable guest, install Pages, Numbers and Keynote 14.3 and Xcode 16.2 under `/Applications`. Open each app, finish first launch and close any sample windows. Select Xcode with `sudo xcode-select -s /Applications/Xcode.app/Contents/Developer`. Check that the SSH session can create a document in each editor without a permission prompt.

Use the workspace template. From the repository root, fetch the project and the PDF fixtures. Skip both downloads if you already verified the inputs above.

```sh
uv run scripts/desktop/fetch-files.py --project out/BenchmarkApp
uv run scripts/desktop/fetch-files.py out/benchmark_files
```

Copy `out/BenchmarkApp` (including its hidden Git directory) and `out/benchmark_files` into `~/Benchmark_Backup/` on the guest. Leave both names absent from Documents. The project starts at commit `a68605b` with parent `5ba51e8`. The runner prepares each task in a fresh guest copy and translates the upstream home directory to `/Users/admin`. Two tasks use the same restricted web access as the handoff suite.

## Coverage

Run this command against the output tree created by `all`. It also works during a partial run.

```sh
.venv/controller/bin/python -I scripts/desktop/coverage.py out/macosworld out/results out/coverage.csv --report out/report
```

Open `out/report/en/index.html` or `out/report/zh/index.html`. Use a new report directory for each build. The report compares only paired tasks and links to individual trials from the inventory. Use `--paired-subset` to verify the published selection before packaging.

The final check matches both products against the 217 published task IDs. The CSV includes every upstream task. A blank score means there is no verified standalone result for that product. Zero means the trial ran and did not receive full credit. A row counts as paired only when both products have valid records for the same task. Pilot runs are excluded. Add `--require-paired` to write the audit and exit with an error if either product is missing a result on any of the 231 tasks.

## Editing existing notes

The `notebooks` suite adds 11 Notes tasks. It uses the same empty local account as `notes`. Six tasks import the original article and blank table before the trial. The runner checks both note titles and the table before it gives control to the product.

Two upstream table checks contain a [broken sed replacement](https://github.com/showlab/macosworld/issues/3). The original check determines the score. The task page shows a second result with the backreference restored.

## Finder files

The [English VMware snapshot](https://huggingface.co/datasets/yangpei-comp/macosworld_vmware/tree/bd2e1b626b10c9c6aa22b5dc346e4633fc343282) from the [community VMware port](https://github.com/yangpei-comp/macosworld_vmware) contains the sample files. The downloader reads the required disk ranges without mounting or booting the image. It verifies 57 file hashes and caches disk blocks beside the output folder. Keep the cache private.

```sh
uv run scripts/desktop/fetch-files.py out/benchmark_files
sh scripts/desktop/run.sh out/macosworld out/results/finder scripts/desktop/ssh.sh finder
```

Place `benchmark_files` beside the macOSWorld checkout on each controller. For this suite use the disposable guest account `admin` with permission to access Documents, Desktop and Trash. Leave Documents/benchmark_files and Desktop/unzipped_contents.zip absent. The runner checks the source files again before sending a trial folder to the guest. It moves completed trial folders into the guest’s livestage directory. The original archive stays on the controller.

These 25 tasks use the upstream checks with the account path changed to /Users/admin. Two checks reward deleting the Russian article even though the instructions require keeping it. Full credit for copying or moving the archive also depends on the individual task’s check. The score is the result of that check.

## QuickTime Player

The five video and audio tasks use the same 30 files in Multimedia as the English application snapshot. Follow the Finder download instructions, grant QuickTime Player automation access to the guest SSH service and close all player documents. Leave Documents/Rotated.mov absent.

```sh
sh scripts/desktop/run.sh out/macosworld out/results/quicktime scripts/desktop/ssh.sh quicktime
```

Each trial starts in Finder. The player closes its documents after grading. The pause check accepts any position between 58 and 65 seconds, including a video that is still playing.

## Cross-app tasks

The transfers suite uses the Finder sample files, an empty local Notes account, the default local Reminders list and the original Tart contact. Keep Desktop/TODO.txt and Documents/John Doe.vcf absent. The runner creates these two files from the task definitions and checks the receiving account before each trial.

```sh
sh scripts/desktop/run.sh out/macosworld out/results/transfers scripts/desktop/ssh.sh transfers
```

## Distraction dialogs

The dialogs suite pairs 18 tasks with the same starting conditions as their undisturbed counterparts. It starts the benchmark dialog before the first observation, checks that its window is open and records the button response separately from task completion. A dialog still open at the end counts as unhandled only when the runner confirms it closed that dialog.

```sh
sh scripts/desktop/run.sh out/macosworld out/results/dialogs scripts/desktop/ssh.sh dialogs
```

## Spotlight and Music settings

Use the disposable guest with Spotlight indexing enabled on the system and data volumes. The file search tasks use the original 000000.png from the Finder download. Leave Documents/000000.png absent. Keep previous copies outside the search index. The runner moves trial files into archive.noindex and checks for one exact search result before the agent starts.

```sh
sh scripts/desktop/run.sh out/macosworld out/results/lookup scripts/desktop/ssh.sh lookup
```

Two of the five tasks add a distracting dialog. Music labels the storage setting “Media Location” on the test image. The original check looks for “Music Media folder location”. The task page and coverage CSV show whether Music displayed its Files panel alongside the upstream score.

## Notes, images and screen recording

The assets suite uses the two original English Stickies notes, the SVG embedded in the task and the Finder download. Leave Desktop/black.svg absent. Close QuickTime documents and keep the guest desktop free of screen recordings. Keep personal files and accounts off this guest.

```sh
sh scripts/desktop/run.sh out/macosworld out/results/assets scripts/desktop/ssh.sh assets
```

The recording task compares the movie’s natural dimensions with the active display mode in pixels. On the test Mac, system_profiler returned no resolution. The upstream equality check therefore passed with no movie open. The coverage CSV includes the upstream value in a separate column for this task.

## One guest per task

The cold suite starts a new Sequoia copy for each of seven tasks involving Disk Utility, Freeform and Notification Center. It requires an APFS volume, a stopped raw Tart VM with automatic login to the disposable admin account, and an SSH host key pinned under the alias 192.168.128.2. Use the tested 1024 × 768 display. Leave the base VM off for the entire batch.

```sh
export TART_HOME="$HOME/.tart"
export LIVESTAGE_TART="$(command -v tart)"
export LIVESTAGE_BASE=livestage-sequoia
sh scripts/desktop/run.sh out/macosworld out/results/cold scripts/desktop/ssh.sh cold freefall
```

The launcher clones the disk and firmware into a temporary Tart home. It disables clipboard sharing, audio and graphics on the host, restricts the guest network to the host, and waits for Finder. The SSH wrapper receives each copy’s current address in LIVESTAGE_GUEST_IP. A one-use directory in the guest prevents a second trial on the same copy. The launcher removes the copy after the worker exits. A restart skips recorded tasks and runs the offline verifier at the end.

### Foreground controller

If Skydive is signed in on the Mac that hosts Tart, reserve the desktop for the duration of the run. The controller uses the foreground Chrome window and can move the pointer. The task applications and files stay in disposable guests. The default command uses the isolated controller described below.

```sh
LIVESTAGE_FOREGROUND=1 sh scripts/desktop/run.sh out/macosworld out/results scripts/desktop/ssh.sh all skydive
```

### Skydive controller

Run the commands above on the Mac that hosts Tart. On the dedicated controller VM, install this same checkout in ~/livestage, run scripts/setup-standalone.sh there and place the same macOSWorld checkout in ~/livestage/out/macosworld. Install a dedicated guest key and the pinned guest host key on the controller as described under Test machine. Keep SSH remote forwarding bound to loopback on this VM.

On the Tart host, put the controller connection in ~/.ssh/livestage-controller.conf. Replace the example address and user with the controller's values. Verify its host key independently and save it under the alias livestage-controller in ~/.ssh/livestage-known-hosts.

```sshconfig
Host livestage-controller
    HostName 192.168.64.3
    User admin
    HostKeyAlias livestage-controller
    IdentityFile ~/.ssh/livestage-controller
    IdentitiesOnly yes
    UserKnownHostsFile ~/.ssh/livestage-known-hosts
```

For each missing Skydive task, the launcher connects the controller's local port 22022 to the disposable guest's SSH port. It retrieves only the task record and checks its product, task hash, adapter version and action trace before saving. If the connection drops after grading, the next run fetches the saved record from the controller.

## Script Editor and Automator

The authoring suite uses the same cold-start launcher. Allow the dedicated SSH service to read Script Editor documents in the base image. Both editors must open an untitled document. Leave the Services folder free of Hello.workflow, Untitled.workflow and ReverseText.workflow. The PDF task uses the Finder download.

```sh
sh scripts/desktop/run.sh out/macosworld out/results/authoring scripts/desktop/ssh.sh authoring freefall
```

Some upstream checks run the submitted script or workflow. Use only a disposable offline guest with no personal data, credentials or shared folders. The remote panel accepts multiline input in Script Editor and Automator. A focus change stops input. One task requests Hello.workflow but the upstream grader reads Untitled.workflow.

## Sharing and guest access

Use the cold-start launcher with the original English document fixtures, a system volume named Macintosh HD, guest access disabled and empty local Notes and Contacts stores except for the default Tart card. The runner creates a test contact named ec2-user. Keep the base VM free of mounted host directories and personal accounts.

```sh
sh scripts/desktop/run.sh out/macosworld out/results/sharing scripts/desktop/ssh.sh sharing freefall
```

The folder task retains the benchmark login hint. It cannot authorize a prompt in this image. The runner supplies no host or guest passwords to either product.


## Web and desktop

The web suite uses Safari, Notes, Calculator, Finder and System Settings. Start with an empty local Notes account, default keyboard settings and no saved website sessions. The disposable admin account must be able to run networksetup through noninteractive sudo. The proxy listens only on the host-only Tart interface and accepts HTTPS tunnels from that guest to the public hosts listed in web.py. TLS terminates at the original website. The runner checks the input URLs from the guest before each trial.

```sh
sh scripts/desktop/run.sh out/macosworld out/results/web scripts/desktop/ssh.sh web freefall
```

The download task uses the disposable account's home directory. Its grader checks three SVG files, but does not check the preview. The poster grader looks for an image fragment in Notes, so changes to the published image can affect scoring.

## Stocks and Weather

The feeds suite runs three Stocks tasks and three Weather tasks. The guest needs the default watchlist and a Weather sidebar without Chengdu or Squamish. The launcher opens the Stocks welcome screen, dismisses it and verifies the toolbar before closing the app. Weather uses the local map service to find cities. No Apple account is required.

```sh
sh scripts/desktop/run.sh out/macosworld out/results/feeds scripts/desktop/ssh.sh feeds freefall
```

The stock checks read the window title. The Boeing task requests a one-day chart, but the grader accepts any period. Weather checks the last location viewed. On the test image, adding Chengdu returned 30.572961, 104.066301. The upstream script expects the latitude to contain 30.66. For both Chengdu tasks, the adjusted score also accepts that exact local coordinate pair. Each record keeps the original score and the separate coordinate match.

## Music playback and airport weather

Both tasks start on a fresh copy with empty local Music and Notes libraries. Music opens the original Multimedia folder. The grader reads the playhead position. It accepts any position above 5 and below 16 seconds and does not verify that playback has paused.

The weather task starts with the original [WSSS observation link](https://tgftp.nws.noaa.gov/data/observations/metar/stations/WSSS.TXT) in Notes. The grader uses the [current NOAA endpoint](https://aviationweather.gov/api/data/metar?ids=WSSS&hours=2&format=raw) because the original CGI URL returns HTTP 404. The runner checks the station file against the two most recent observations before the trial. At grading time it saves those two reference reports and the note text. A full report must match after whitespace normalization and removal of the optional METAR or SPECI prefix. A missing feed stops the run. Offline verification uses the saved observations.

```sh
sh scripts/desktop/run.sh out/macosworld out/results/handoff scripts/desktop/ssh.sh handoff freefall
```

## Signing in

This task needs Screen Sharing inside the host-only guest. Use an image with automatic login to admin and no existing ec2-user. On each controller, provide a private executable at ~/.ssh/livestage-screen-auth that writes the disposable guest’s Screen Sharing password to stdout. The runner connects to that guest’s loopback service over the pinned SSH connection. It never opens a Screen Sharing window on the host.

```sh
sh scripts/desktop/run.sh out/macosworld out/results/signin scripts/desktop/ssh.sh signin freefall
```

The runner creates a standard account with a random password and logs out of the setup session. The agent must select ec2-user, send the six-digit code from the original prompt as one text entry and submit it. Only the test console translates that entry to the temporary password. The original check accepts any console session. LiveStage also verifies that ec2-user owns the console. The runner discards the entire guest after the trial.
