# ANSWERS

## How to run

- Install Python 3.
- (Optional) Generate logs:

```
python scripts/generate_logs.py --lines 5000 --output sample.log
```

- Run the analyzer:

```
python analyzer.py sample.log
```

## Stack choice

I chose Python for its standard library support for JSON parsing, datetime parsing, and streaming file processing without extra dependencies. A worse choice would have been shell scripting with grep/awk because JSON parsing and robust error handling for mixed formats would be much harder and more fragile.

## One real edge case

Edge case: timestamps that contain a space (for example, "2026/05/27 19:13:50" or "15-Mar-2026 19:13:50"). The parser handles this by attempting to parse the first token, then the first two tokens as a timestamp and shifting field indexes accordingly. See [analyzer.py](analyzer.py#L96-L108). Without this handling, these lines would be mis-tokenized and counted as malformed.

## AI usage

- VS Code Copilot Chat (GPT-5.2-Codex): asked to build the initial CLI analyzer and generator scripts; it produced baseline versions of [analyzer.py](analyzer.py) and [scripts/generate_logs.py](scripts/generate_logs.py).
- Tools used during development:
  - list_dir: inspected the workspace layout.
  - create_file: created the initial files.
  - apply_patch: fixed text parsing to support space-containing timestamps.
  - read_file: verified content for line references.
  - run_in_terminal: generated line-numbered output.

Change to AI output: I modified the text log parser to attempt two-token timestamps and shift the field indexes (see [analyzer.py](analyzer.py#L96-L115)) because the original output only handled single-token timestamps and misclassified valid lines as malformed.

## Honest gap

There are no automated tests. With another day, I would add unit tests for the parsers and a small regression suite covering mixed-format logs, malformed inputs, and JSON entries.
