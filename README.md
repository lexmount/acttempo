# OSStone

Evaluate computer-use agents by what changed on screen. Compare typed and spoken
requests separately, then inspect recordings, transcripts and ordered actions.

[Results](https://github.com/lexmount/osstone-site) · [Webstone](https://github.com/lexmount/webstone)

## Run offline checks

Use Python 3.11 or newer. No model or API key is required.

```sh
python -m unittest discover -v
```

## Measure the speech interface

The English manifest for [macOSWorld](https://github.com/showlab/macosworld)
has 202 regular and 29 safety tasks. The pinned [OSWorld](https://github.com/xlang-ai/OSWorld)
manifest contains 368 tasks after one retirement. Only the instruction is read.
No setup command, desktop action or grader from either repository runs here.
These scores measure transcription. They do not qualify as OSWorld or macOSWorld
completion scores.

On a Mac with Samantha installed, use Python 3.13 and the Freefall local speech
extra. The initial model download requires a network connection.

```sh
uv venv --python 3.13
source .venv/bin/activate
uv pip install 'freefall[local-stt] @ git+https://github.com/walidboulanouar/freefall.git@e92774592e0f7502c630040acdf3fe2df6da1872'
freefall speech-model install whisper:small
git clone https://github.com/showlab/macosworld ../macosworld
git -C ../macosworld checkout --detach e2ca8334b3765537e5c1c428ce57990248a1bb5f
git clone https://github.com/xlang-ai/OSWorld ../osworld
git -C ../osworld checkout --detach 824274da89357f35f0be3d2dcb5c1f568c0ebf80
for suite in macosworld osworld; do
  python -m osstone.collect "$suite" "../$suite" "../$suite-audio"
  python -m osstone "$suite" "../$suite" "../$suite-audio" "../$suite.json"
done
```

Use new output paths. The second command also works offline with existing audio
and records. It reads Git objects at the pinned revision, matches each ID,
instruction digest and recording digest, and requires every declared task.
Word error rate is the total minimum word edits divided by total reference words.
Tokens are lowercase English letters and digits split at other characters.
Punctuation and case do not count. Different formats for numbers and paths can
raise the rate without changing the intended operation. A missing transcript
counts as deletion of all words. The local keyword decision is diagnostic only.

## Inspect an action trial

Open [the fixture](fixture/index.html) in a clean window. Reset between requests.
Use the instructions in [fixture.py](osstone/fixture.py) for each repetition.
The three modes are typed, push-to-talk and continuous listening. Record each
case's `id` (case plus a zero-based repetition, e.g. `blue-0`), `case`, `mode`,
`reference`, `started`, `clicks` and `note`. Read the ordered button history
and exact text from the fixture. Pass the rows and repetition count to
`osstone.fixture.evaluate`. A click followed by an undo remains in the history.
A missing trial prevents comparison. An observed ignored request counts as a miss.

## Data and contributions

Keep recordings, traces and credentials outside Git. Submit results separately
to the site with the exact software revision, evidence and task boundaries.
The code is Apache-2.0. Upstream tasks keep their own licenses, including
[macOSWorld's noncommercial terms](https://github.com/showlab/macosworld/blob/e2ca8334b3765537e5c1c428ce57990248a1bb5f/LICENSE).

[Benchmark selection and scoring](TRACKS.md)
