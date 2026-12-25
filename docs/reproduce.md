# Reproduce published results

Rebuild the reports and scores from saved evidence. Only the [Freefall output limit recheck](#recheck-freefall-output-limits) calls a product. For new measurements, see [live evaluations](running.md).

## Reproduce the published comparison

With Python 3.13 and uv, run these commands from the LiveStage checkout.
The site repository holds the public trial records. The runner ships the
scoring code and five example recordings. `workflow.txt` pins Webstone. No account, model API or desktop session is needed to rebuild the reports.

```sh
git clone https://github.com/lexmount/livestage-site.git ../livestage-site
uv venv --python 3.13 .venv/controller
uv pip install --python .venv/controller/bin/python -r workflow.txt .
.venv/controller/bin/python -I scripts/reproduce.py ../livestage-site ../reports
```

Open `../reports/summary.json` for counts and `../reports/<study>/en/index.html`
or `zh/index.html` for case details. Choose a new output directory each time.
For the dashboard, run `npm ci && npm run build` in the site checkout with Node 22.13+.
The dashboard links to the public reports on Yours. The copies in
`../reports` open offline.

[Game Bench](https://yours.lexmount.com/artifact-site/s/ALJn_HAWlm4P) has separate
official runs of Skydive, Freefall and Glide on 50 games. Run `livestage snapshot ../livestage-site/results/game-bench.json`
to rescore its public details offline. The [Play Games track](https://livestage.lexmount.io/?track=games)
shows the clear rate. The Game Bench score also credits partial progress.
The source gives the date, language and seed of each run but omits the Skydive build and the raw recordings.

In the paired studies, Skydive and Freefall each have 1,567 trials. Glide has 260, all on MiniWoB++. The desktop study covers 217 of the 231 English
tasks. The audio study uses published acoustic observations and trace hashes.
It measures output detection separately from verified stops. A null stop rate
means no speech was detected. The five videos show separate example runs.

## Rebuild the MiniWoB++ comparison

Download `paired.json` from the [standalone report](https://yours.lexmount.cn/artifact-site/s/9xK1C69T0BJ0).
From a checkout with Python 3.13, choose an unused output directory and run

```sh
python -m pip install -r workflow.txt
python -m livestage.paired paired.json report
```

Open `report/en/index.html` or `report/zh/index.html` offline. The build uses Webstone's
page roles, header, themes, comparison charts, tables, task explorer and validation.
Each input contains 130 paired records. The retry field identifies replaced trials.
The report rebuilds scores from public evidence without calling either product.

## Reproduce the MiniWoB++ confirmation comparison

What would the recorded plan have done if its confirmation request had been answered? The replay runs each interrupted plan twice on fresh, local Chrome pages at seed 1. In one run the request goes unanswered. In the other, the adapter accepts confirmation prompts only while the same single simulation page is active. Freefall still evaluates every action and its hard denials remain in force.

Use Python 3.13 on macOS, Google Chrome, Playwright with WebSocket routing, and the [Freefall revision used for browser tasks](https://github.com/walidboulanouar/freefall/tree/9f629e494186bab87a19731037c3d03981a15d91). Use the [MiniWoB++ checkout](https://github.com/Farama-Foundation/miniwob-plusplus/tree/63ef788082fc5f51bd8f134ff8135831f6621457) and the [LiveStage study](https://github.com/lexmount/livestage-site/blob/080532bfebf2f714fa8b9b74ca5382bf780a6b58/results/study.json). Run one process at a time, with no other Freefall session acting.

```sh
python -m pip install . playwright 'freefall @ git+https://github.com/walidboulanouar/freefall.git@9f629e494186bab87a19731037c3d03981a15d91'
python scripts/replay_miniwob.py ../livestage-site/results/study.json ../miniwob-plusplus/miniwob/html replay-results
```

The script uses Freefall’s scripted provider, local decider and dry-run backend. It sends recorded events to the browser page only. Use trusted local inputs. No model call or audio playback occurs. A null reward means the recorded commands ended before the page issued a grade. Only a terminal raw reward of 1 earns full credit. These results describe the available plans. They cannot predict how a new planning turn would respond to a changed page.

### Recheck Freefall output limits

Freefall 9f629e4 defaults to 600 output tokens per planning turn. The desktop and
MiniWoB++ adapters now request 4,096. The three real-time voice studies use a
separate backend. Their scores did not change.

The updated comparison replaces 58 failed Mac trials and two spoken browser
trials. One Mac task earned full credit before the response was cut short, so
its grade stands. Each updated JSON file keeps the original records in
`prior_600`. To rebuild the earlier reports, check out site commit
`79cf1dd5868d246fcb43b555f9a94c7bacaeb73f` in a separate directory and pass
`--baseline` to `scripts/reproduce.py`.

To rerun just these trials, complete the [live setup](running.md#prepare-a-new-live-run), set `OPENAI_API_KEY`
and configure the [Tart guest](../scripts/desktop/README.md) with the office apps
and Xcode. Run the commands one at a time from the LiveStage checkout.

```sh
py=.venv/controller/bin/python
"$py" -I scripts/retry-limits.py standalone ../livestage-site ../recheck \
  --checkout ../inputs/miniwob-plusplus --audio ../inputs/wob
"$py" -I scripts/retry-limits.py mac-desktop ../livestage-site ../recheck \
  --checkout ../inputs/macosworld --ssh scripts/desktop/ssh.sh
```

Use a new output directory for a new experiment. Repeat the same command to
resume missing trials. Use `--collect` in place of the checkout and device
options to assemble saved results offline. The runner keeps failures and
verifies the original cohort before producing a comparison.
