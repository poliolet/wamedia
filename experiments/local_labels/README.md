# Local visual-label pilot

Standalone research tooling for an opt-in local visual classifier. Nothing here
is imported by Wamedia, bundled into the app, or allowed to delete/import media.
It separates a person's **keep / discard / unsure** decision from visual labels.
The model never predicts personal value, identity, relationships or forwarding.

## Protocol

1. Provision the pinned visual Qwen3.5-4B MLX conversion and an isolated Python
   environment. Downloading public weights/dependencies is a separate online step.
2. Run the invented red-circle visual control through the offline sandbox.
3. Sample 120 verified, readable static exports: 20 development, 100 evaluation.
   Originals/catalog remain read-only. Recheck selected originals and catalog
   hashes. Create metadata-free JPEG derivatives with a 1024-pixel longest edge.
4. Label the derivatives locally, without model predictions. Content is multilabel;
   meme yes/no/unsure and personal keep/discard/unsure are independent questions.
5. Freeze each group's human labels before inference. The sheet does not start
   inference. Inspect development errors before fixing the evaluation prompt.
6. Run the frozen evaluation once. The runner locks prompt, worker code, model
   provenance and dependency versions when development inference starts and
   rejects configuration drift in the same run. A revised prompt needs a new
   development run, with a new held-out evaluation if the old one was inspected.
   Keep weights, prompt, derivative hashes,
   human-label hashes and dependency lock alongside private results. Do not retune
   on held-out results; a changed model/prompt needs a new evaluation protocol.

The sample is shuffled, not preclassified. It does **not** guarantee any class or
language quotas. Report actual support after labeling. Exact duplicates are
already removed in the archive; a conservative dHash exclusion rejects nearby
variants across the entire sample. It is a heuristic, not a proof of independence.
Animations, videos, HEIC/AVIF and large/undecodable images are outside this pilot.
Random static-image results cannot establish performance on those formats.

Pilot criteria to assess after obtaining adequate class support: meme precision
at least 95%, recall at least 80%, and no false meme suggestion on a personally
kept non-meme in the sample. Report denominators, abstentions, invalid JSON,
per-type metrics and language slices. Small samples cannot validate automatic
deletion. No workflow here deletes anything, regardless of a label.

## Commands

Run from the repository root on Apple Silicon macOS. Set `PILOT_ROOT` and
`PILOT_RUN` to private, unsynced directories under the current user's home;
`ARCHIVE_ROOT` is a completed verified Wamedia archive. Keep all three outside
the repository and cloud-synced vault. Use a new directory for each run/control.

```sh
python3 -m venv "$PILOT_ROOT/runtime"
"$PILOT_ROOT/runtime/bin/python" -m pip install --only-binary=:all: --require-hashes -r experiments/local_labels/requirements-macos-arm64-py314.lock
"$PILOT_ROOT/runtime/bin/python" experiments/local_labels/provision.py "$PILOT_ROOT"
"$PILOT_ROOT/runtime/bin/python" experiments/local_labels/run_model.py "$PILOT_ROOT" "$PILOT_ROOT/control" --smoke
"$PILOT_ROOT/runtime/bin/python" experiments/local_labels/prepare.py "$ARCHIVE_ROOT" "$PILOT_RUN"
"$PILOT_ROOT/runtime/bin/python" experiments/local_labels/review.py "$PILOT_RUN"
```

The review URL is in the private `review-session.json`. It binds only to
127.0.0.1, uses an unguessable URL, validates Host/Origin, and serves a fixed set
of routes. No external assets, analytics, image uploads or public listeners.
Labels are atomically persisted. Freezing a complete group creates the reference
file; server restarts honor it. Only one review server can hold the run's lock.

After human labels are frozen:

```sh
"$PILOT_ROOT/runtime/bin/python" experiments/local_labels/run_model.py "$PILOT_ROOT" "$PILOT_RUN" --split development
"$PILOT_ROOT/runtime/bin/python" experiments/local_labels/render_review.py "$PILOT_RUN" --split development
# Freeze the prompt before evaluating the independently labeled held-out group.
"$PILOT_ROOT/runtime/bin/python" experiments/local_labels/run_model.py "$PILOT_ROOT" "$PILOT_RUN" --split evaluation
```

The runner refuses to overwrite an existing output directory. It stages only
sanitized images for inference; human labels are excluded from the worker. The
model process has no network, cannot read the rest of the user's home, and can
write only its work directory. Invented canaries verify those restrictions before
loading. General system reads, IPC and path metadata remain available for Python
and Metal; this is a process boundary, not a production application sandbox.
The parent enforces a wall-clock budget and an 8 GiB RSS watchdog; MLX's allocation
limit is 6 GiB with a 256 MiB cache. Report RSS and Metal allocation peaks
separately; neither alone represents all system memory pressure.

Strict output parsing treats malformed JSON as abstention. Missing/abstained
positive cases count against recall. Results retain raw output locally for error
review. Never commit those outputs, labels, thumbnails, manifests, local paths,
performance observations or aggregate experiment results to GitHub. The generated
offline `review.html` embeds private derivatives and must stay local. It shows
human/model labels side by side with filters for disagreements; it does not
modify frozen labels. All model strings are HTML-escaped. The repository
contains code, public dependency/model provenance, and invented test recipes only.

```sh
"$PILOT_ROOT/runtime/bin/python" -m unittest discover -s experiments/local_labels -p 'test_*.py'
node --check experiments/local_labels/web/app.js
```

Future app integration is a separate decision: disabled by default, explicit
consent before downloading a chosen model, and UI enabled only after validation.
This experiment does not implement that product flow.

## One paired development revision

The revised instructions distinguish the visual medium from humorous use:
photographs and screenshots can also be memes, text overlays are not required,
and missing conversational context should produce uncertainty rather than a
fabricated joke. The output schema, model, decoding settings and human labels
stay the same. The model receives no prior predictions or human labels.

Prepare a new private run from a completed baseline. Only its development
derivatives are copied; held-out image files are neither read nor staged.
The baseline and human labels are fingerprinted and remain unchanged.

```sh
"$PILOT_ROOT/runtime/bin/python" experiments/local_labels/compare_revision.py prepare "$BASELINE_RUN" "$REVISION_RUN"
"$PILOT_ROOT/runtime/bin/python" experiments/local_labels/run_model.py "$PILOT_ROOT" "$REVISION_RUN" --split development
"$PILOT_ROOT/runtime/bin/python" experiments/local_labels/compare_revision.py report "$REVISION_RUN"
```

The private `development-output/comparison.html` shows both sets of predictions,
unchanged human decisions and per-image changes. `comparison.json` recomputes
paired metrics, rescued memes, new false positives, uncertainty and latency;
it rejects changed inputs, labels, model/runtime configuration or an unchanged
prompt. Existing outputs are never overwritten. Abstentions do not count as
detected memes. An improvement on development cases is not held-out validation;
review the tradeoffs before considering a separate evaluation.

The report separately diagnoses an exact, complete Markdown code fence around
otherwise valid JSON. This does not repair official predictions, alter labels,
or repeat inference: invalid responses remain invalid in the primary metrics.
Hypothetical wrapper-free metrics and affected card descriptions are clearly
marked as diagnostic. `report --name comparison-diagnostic` can save that view
alongside an existing comparison without replacing it. No arbitrary text or
partial JSON is extracted.

## Alternative visual model: paired development comparison

Gemma 3 4B instruction-tuned visual MLX 4-bit is an optional, separate experimental profile. The public `model-gemma3-manifest.json` pins its revision and every downloaded byte. The model uses the Gemma license; it is not bundled with the app or redistributed by this repository. Review the upstream terms before any distribution. Model download is a separate online operation; personal inference remains offline under the same limits and runtime lock.

```sh
PILOT=/path/to/private/pilot
"$PILOT/runtime/bin/python" experiments/local_labels/provision_alternative.py "$PILOT"
"$PILOT/runtime/bin/python" experiments/local_labels/run_model.py "$PILOT" "$PILOT/new-visual-control" --profile gemma3 --smoke
"$PILOT/runtime/bin/python" experiments/local_labels/compare_revision.py prepare "$PILOT/runs/baseline" "$PILOT/runs/new-model" --kind model
"$PILOT/runtime/bin/python" experiments/local_labels/run_model.py "$PILOT" "$PILOT/runs/new-model" --profile gemma3 --split development
"$PILOT/runtime/bin/python" experiments/local_labels/compare_revision.py report "$PILOT/runs/new-model"
```

Use a completed baseline with the exact current prompt. Model comparisons require a different model manifest and identical prompt, runtime lock and decoding settings. Prompt comparisons retain their existing requirement of unchanged model and changed prompt. Only frozen development labels and derivatives are copied; held-out images are excluded. Existing runs are never overwritten. The strict output schema and separate formatting diagnostic remain unchanged. The resulting report and predictions must stay in private local storage, never Git.

Public provenance: [Gemma visual MLX model](https://huggingface.co/mlx-community/gemma-3-4b-it-4bit), [original model](https://huggingface.co/google/gemma-3-4b-it).
