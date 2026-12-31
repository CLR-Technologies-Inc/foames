# Adapter protocol

The suite evaluates every model through one interface. Whoever runs the benchmark supplies an
adapter that connects that interface to a model; the suite itself contains only a mock adapter
for its own tests.

```bash
python -m foames_ai_tasks run <task> --adapter "cmd:python my_adapter.py" --out runs/<name>
python -m foames_ai_tasks run <task> --adapter "py:my_adapter.py:MyAdapter" --option key=value --out runs/<name>
```

- `cmd:<command line>` starts a separate process, in any language. The suite writes one JSON
  request per line to its standard input and reads one JSON answer per line from its standard
  output. Standard error passes through to the console, so use it for logs.
- `py:<module or file.py>:<Class>` loads a Python class in process. `--option key=value`
  arguments go to its constructor. The class has the same methods as the requests below
  (`hello`, `predict`, `act`, `close`), each taking the request dict and returning the answer
  dict; `foames_ai_tasks.adapters.Adapter` is a convenient base class. `close` may also be
  written with no argument, or left out. An exception raised by any method records the item as
  an error, and the run goes on.
- `mock[:mode]` is the suite's test double (`oracle`, `baseline`, `malformed`, `refuse`,
  `error`, `surrogate-asr`). Results from it are always marked unpublishable.

Each call has a timeout (`--timeout`, default 600 s). An adapter that crashes, hangs, or
writes a line that is not a JSON object has the item recorded as an error, and the run goes
on.

## Requests and answers

### hello

Sent once, first.

```json
{"type": "hello", "protocol": 1, "suite": "0.1.0", "task": "text-classification"}
```

```json
{"name": "my-model", "revision": "2026-12-01-abc123", "adapter_version": "0.3.0"}
```

`revision` must name the exact model build (a version, a date-stamped release, a weights hash
or a commit). A result without one is marked unpublishable.

### predict

Sent once per item, for every task except the episodic ones.

```json
{
  "type": "predict",
  "task": "text-classification",
  "task_version": "1.0.0",
  "item_id": "tc-test-001",
  "input": {"note": "...", "labels": ["jam", "tool change", "..."]},
  "input_schema": {"type": "object", "...": "..."},
  "output_schema": {"type": "object", "...": "..."},
  "output_dir": "/abs/path/runs/name/outputs/tc-test-001"
}
```

Answer with the output, which must match `output_schema`:

```json
{"output": {"label": "jam"}, "cost_usd": 0.0004}
```

or refuse, or report an error:

```json
{"refused": true, "reason": "..."}
{"error": "..."}
```

Inputs whose schema says `format: path` (images, clips, sounds, point clouds) arrive as
absolute paths to read-only files. Outputs of that kind are files the adapter writes under
`output_dir` and names by path, absolute or relative to `output_dir`. Video is a folder of
PNG frames (`000000.png`, `000001.png`, ...) with a `video.json` of `{"fps": ..., "frames":
...}`; sound is a WAV file; point clouds are `.xyz` text and meshes are `.obj`. Each task's
`task.yaml` gives the exact formats.

`cost_usd` is optional. When every answer reports it, the result carries the sum; when the
`close` answer reports a total, that total is used; otherwise the cost is recorded as unknown.

### act

Sent instead of `predict` for episodic tasks (`kind: episodic` in `task.yaml`:
`reinforcement-learning` and `robotics`), once per step until the episode ends or reaches
`max_steps`.

```json
{
  "type": "act",
  "task": "robotics",
  "task_version": "1.0.0",
  "item_id": "rob-test-001",
  "episode_step": 0,
  "config": {"gripper": [10, 10], "part": [40, 60], "...": "..."},
  "observation": {"gripper": [10, 10], "holding": false, "...": "..."},
  "action_schema": {"type": "object", "required": ["dx", "dy", "grip"], "...": "..."}
}
```

```json
{"action": {"dx": 3.0, "dy": 4.0, "grip": false}}
```

A refusal, an error or an action that breaks `action_schema` ends the episode, and the item
counts as a failure.

### close

Sent once, last.

```json
{"type": "close"}
```

```json
{"peak_memory_mb": 5120.0, "cost_usd": 1.23}
```

Both fields are optional. A reported `peak_memory_mb` is recorded as the adapter gave it.
Otherwise the suite measures memory itself: Python allocations for a `py:` adapter, and the
peak resident memory of the child process for a `cmd:` adapter where the platform reports it.
When an earlier child process, such as a voice command, already holds that peak, the value is
null and the method says so. The result names the method. A `cost_usd` here is the run's total cost and takes the place of
the per-call costs.

## Judges

Some tasks score an output with a second model, for example `text-to-speech`, which
re-transcribes the generated speech. The judge is another adapter, chosen with
`--judge asr=cmd:...`, and receives ordinary `predict` requests for the judging task. Scores
that depend on a judge are labelled `model_judge` in the result. A judge that fails to start
leaves its items unjudged, the model's predictions are kept, and the result is marked
unpublishable.

## A minimal adapter

```python
import json
import sys

for line in sys.stdin:
	request = json.loads(line)
	if request["type"] == "hello":
		answer = {"name": "first-label", "revision": "1", "adapter_version": "1"}
	elif request["type"] == "predict":
		answer = {"output": {"label": request["input"]["labels"][0]}}
	else:
		answer = {}
	print(json.dumps(answer), flush=True)
	if request["type"] == "close":
		break
```
