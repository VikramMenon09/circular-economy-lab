# Engineering and verification

## Module boundaries

- `inputs.py` bounds the file payload, JSON syntax and complete schema, then creates immutable validated scenario values. It rejects duplicate and unknown fields, booleans used as integers, unsupported numeric syntax and excessive work counts.
- `model.py` contains exact `Fraction` accounting and report-quantity formatting. Its `Scenario` values are internal validated model inputs; external callers should use `parse_input` or `build_report`, rather than constructing unchecked dataclasses.
- `report.py` combines results, explanatory notes, source bytes and their hash. It serializes deterministic ASCII-safe JSON.
- `text_report.py` renders that same in-memory report as a plain-text review view. It does not recalculate the model or read a report from an untrusted file. Use the normal comparison entry point to construct the validated report first.
- `files.py` reads a bounded regular file and publishes a new complete report. It has no model logic.
- `cli.py` connects the normal command to parsing, calculation, serialization and publication. Package versioning has one source in `__init__.py`.

No network, database, telemetry or runtime third-party packages are involved. Setuptools is a build dependency. The input is an untrusted document, not executable instructions; citation strings are recorded and never fetched by the program.

## Publication contract

For `--output`, the complete JSON or text report is calculated in memory before staging. Both formats use the same publication path: a temporary file is created in the destination's parent, written and fsynced, then linked to the requested path with an exclusive `os.link` operation. That commit fails if any directory entry already exists at the destination, even if another writer creates it after the initial existence check. Staging and final paths are on the same filesystem. The temporary name is removed after ordinary success or failure.

Reports retain the temporary file's private permissions: on POSIX the mode is 0600 (owner read/write), or stricter if the process umask removes owner permissions. The tool does not grant group or other access automatically. Choose any later sharing permissions explicitly, remembering that the report embeds the original input.

Filesystems without hard-link support fail instead of silently falling back to a non-atomic copy. This preserves the no-overwrite and no-partial-final-file contract. Existing destinations and input aliases remain untouched. There is no guarantee of survival across power loss, nor protection from another privileged local process editing a completed file. An abrupt process termination can leave a hidden temporary file; ordinary handled errors clean it up. Stdout is a normal stream, not a transactional file destination, and the tool cannot prevent a shell from truncating a redirect target before launch.

Inputs are read once as a bounded byte snapshot and hashed from the bytes used for calculation. The hash identifies that snapshot, not an external writer's later file state. Nonblocking input open where supported and a regular-file check reject FIFO/device inputs.

If a stdout consumer closes early, the output device fails (for example, a full device or disconnected terminal), or stdout was closed before Python started, the command returns status 1 with its normal concise error. After a write/flush error it redirects the failed stdout descriptor before interpreter shutdown so a second flush does not produce an extra exception or change the exit status. A missing startup stdout is detected before writing. This extends the standard-library guidance for [closed output pipes](https://docs.python.org/3/library/signal.html#note-on-sigpipe) to other output write errors.

## Checks

Run `python3 -m unittest discover -s tests -v`. Meaningful cases include independently calculated totals, nondivisible demand, unused capacity, repeating ratios, zero and tiny factors, replenishment reversing an earlier advantage, strict schema/resource limits, source hash recovery, actual CLI execution, existing destination and source alias preservation, a competing writer, and injected staging/link failures. Text-report checks also cover scenario order, quantity labels and units, literal metadata recovery, original-input replay, and agreement with JSON.

`scripts/check_installed.py` is run with `python -I` after building and installing a wheel. It checks the package is imported outside the checkout and exercises both the installed console command and module entry point from a temporary directory. It verifies default/explicit JSON agreement, text quantities and original-input recovery, deterministic output, and overwrite refusal for both formats. CI is configured for Python 3.11/3.13 on Linux and 3.13 on macOS. Local execution does not establish that a remote CI run passed.

GitHub Actions use immutable official action revisions, following the sibling EcoEvidence workflow. Refresh a pin only after verifying the upstream revision and completing the same checks. These pins do not lock every transitive build or runner dependency.

Before extending the model, write a hand-worked example and the failure case the change prevents. Keep new assumptions, units, input validation, report schema, tests and model notes aligned. A changed calculation convention requires a version change. Independent review supplements tests; it is not a certification of the model or evidence factors.
