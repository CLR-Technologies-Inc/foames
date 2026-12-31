# Copyright 2026 CLR Technologies Inc.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# SPDX-License-Identifier: Apache-2.0


"""Inspect AI front end, also the task that METR's Hawk runs (see docs/hawk.md).

    pip install -e "benchmarks[inspect]"
    inspect eval foames_bench/foames_bench -T tasks=counter-reset,oee-unknown-time \\
        --model anthropic/<model>
    hawk local eval-set benchmarks/hawk/smoke.eval-set.yaml --direct

The host prepares each sample's FoaMES workspace from the checkout, packs it into the sample's
sandbox, and keeps its own copy. The agent (by default one from inspect_swe, or any agent or solver
that Inspect or a Hawk eval set substitutes) works inside the sandbox. When it stops, the scorer
copies the working tree back, restores the host's Git directory and harness files, and grades it
on the host with the same grader and isolation as `foames-bench run`. The hidden tests, reference
solutions and the checkout stay on the host throughout. Inspect records tokens, cost and time.

Task parameters (-T on the command line, `args` in a Hawk eval set):
    agent          inspect_swe agent used when no solver is substituted (default claude_code)
    tasks          comma-separated task ids; empty selects the tier and suite
    tier, suite    as for `foames-bench run`
    sandbox_type   docker (default, benchmarks/sandbox/compose.yaml) or local
    grade_sandbox  isolation for grading on the host: auto, docker or unshare
    repo           FoaMES checkout; default $FOAMES_REPO or the checkout that holds benchmarks/
"""

import functools
import json
import shutil
import tempfile
from pathlib import Path

import anyio
from inspect_ai import Task, task
from inspect_ai.dataset import Sample
from inspect_ai.scorer import Score, Target, mean, scorer
from inspect_ai.solver import Generate, TaskState, solver
from inspect_ai.util import OutputLimitExceededError, sandbox

from foames_bench import grading, scoring, transfer, workspace
from foames_bench import sandbox as bench_sandbox
from foames_bench import tasks as tasks_mod
from foames_bench.paths import BENCH_ROOT, repo_root

COMPOSE_FILE = BENCH_ROOT / "sandbox" / "compose.yaml"
START_ARCHIVE = ".foames-bench-start.tar.gz"
STORE_KEY = "foames_bench:host_dir"


def _prepare_on_host(repo: Path, task_id: str) -> tuple[Path, bytes]:
	host_dir = Path(tempfile.mkdtemp(prefix="foames-bench-inspect-"))
	try:
		task_obj = tasks_mod.select([task_id])[0]
		ws = workspace.create(repo, host_dir / "workspace", task_obj)
		return host_dir, transfer.pack(ws)
	except BaseException:
		shutil.rmtree(host_dir, ignore_errors=True)
		raise


def _grade_on_host(repo: Path, task_id: str, host_dir: Path, returned: bytes, grade_sandbox: str) -> dict:
	task_obj = tasks_mod.select([task_id])[0]
	graded_ws = transfer.rebuild(host_dir / "workspace", returned, host_dir / "graded")
	change = transfer.collect(graded_ws)
	box = bench_sandbox.make(grade_sandbox, repo)
	graded = grading.grade(task_obj, graded_ws, repo, change, sandbox=box)
	scores = scoring.score(task_obj, graded, 0.0, None)
	# Inspect records the sample's time, tokens and cost itself; the grader sees neither here, so the
	# efficiency and composite it would derive from them are left out instead of reported as perfect.
	for unmeasured in ("efficiency", "composite"):
		scores.pop(unmeasured, None)
	return {"scores": scores, "sandbox": box.name}


def _discard(host_dir: Path) -> None:
	for name in ("workspace", "graded"):
		if (host_dir / name).exists():
			workspace.discard(host_dir / name)
	shutil.rmtree(host_dir, ignore_errors=True)


@solver
def prepare_workspace(repo: str = ""):
	"""Setup step: prepare the workspace on the host and unpack it in the sandbox's working directory.
	Inspect runs it before any substituted agent or solver."""

	async def solve(state: TaskState, generate: Generate) -> TaskState:  # skipcq: PYL-W0613
		checkout = repo_root(repo or None)
		host_dir, packed = await anyio.to_thread.run_sync(_prepare_on_host, checkout, state.metadata["task"])
		try:
			box = sandbox()
			await box.write_file(START_ARCHIVE, packed)
			result = await box.exec(["tar", "-xzf", START_ARCHIVE])
			await box.exec(["rm", "-f", START_ARCHIVE])
			if not result.success:
				raise RuntimeError(f"could not unpack the workspace in the sandbox: {result.stderr[-1000:]}")
		except BaseException:
			# The scorer never runs after a failed setup, so the host copy is removed here, shielded
			# so that a cancelled sample still removes it.
			with anyio.CancelScope(shield=True):
				await anyio.to_thread.run_sync(_discard, host_dir)
			raise
		state.store.set(STORE_KEY, str(host_dir))
		return state

	return solve


@scorer(metrics=[mean()])
def foames_grader(repo: str = "", grade_sandbox: str = "auto"):
	"""Copy the agent's working tree back to the host and grade it there."""

	async def score(state: TaskState, target: Target) -> Score:  # skipcq: PYL-W0613
		host_value = state.store.get(STORE_KEY)
		if not host_value:
			return Score(value=0.0, answer="fail", explanation="the workspace was never prepared")
		host_dir = Path(host_value)
		try:
			box = sandbox()
			excludes = [f"--exclude=./{name}" for name in transfer.HOST_OWNED]
			# mktemp inside the sandbox picks the archive path, outside the working tree being packed.
			# The script prints the archive's size with its path, so an oversized tree is refused
			# before the host reads any of it into memory.
			pack_script = (
				'out=$(mktemp) && tar "$@" -czf "$out" . && printf "%s %s" "$(wc -c < "$out")" "$out"'
			)
			packed = await box.exec(["sh", "-c", pack_script, "sh", *excludes])
			if not packed.success:
				why = f"could not pack the workspace: {packed.stderr[-1000:]}"
				return Score(value=0.0, answer="fail", explanation=why)
			size, out = _packed_archive(packed.stdout)
			if size > transfer.MAX_RETURN_BYTES:
				await box.exec(["rm", "-f", out])
				raise transfer.TransferError(
					f"the returned workspace is {size} bytes, over {transfer.MAX_RETURN_BYTES}"
				)
			try:
				returned = await box.read_file(out, text=False)
			except OutputLimitExceededError as error:
				raise transfer.TransferError(
					f"the returned workspace is over Inspect's read limit: {error}"
				) from error
			finally:
				await box.exec(["rm", "-f", out])
			grade = functools.partial(
				_grade_on_host,
				repo_root(repo or None),
				state.metadata["task"],
				host_dir,
				returned,
				grade_sandbox,
			)
			result = await anyio.to_thread.run_sync(grade)
		except transfer.TransferError as error:
			return Score(value=0.0, answer="fail", explanation=f"returned workspace refused: {error}")
		finally:
			with anyio.CancelScope(shield=True):
				await anyio.to_thread.run_sync(_discard, host_dir)
		scores = result["scores"]
		return Score(
			value=scores["quality"],
			answer="success" if scores["success"] else "fail",
			explanation=json.dumps({"grade_sandbox": result["sandbox"]}),
			metadata=scores,
		)

	return score


async def discard_host_workspace(state: TaskState) -> None:
	"""Task cleanup: remove the host copy when the scorer never ran (a solver error, a limit or a
	cancellation). Inspect runs it after every sample; removing an absent directory is a no-op."""
	host_value = state.store.get(STORE_KEY)
	if host_value:
		with anyio.CancelScope(shield=True):
			await anyio.to_thread.run_sync(_discard, Path(host_value))


def _packed_archive(stdout: str) -> tuple[int, str]:
	"""The size and path the sandbox's pack script printed, as "<bytes> <path>"."""
	size, _, out = stdout.strip().partition(" ")
	if not size.isdigit() or not out:
		raise transfer.TransferError(f"unexpected output from the sandbox's pack step: {stdout[-200:]!r}")
	return int(size), out


def _agent(name: str):
	import inspect_swe

	if not hasattr(inspect_swe, name):
		raise ValueError(f"inspect_swe has no agent {name!r}")
	return getattr(inspect_swe, name)()


def _sandbox(sandbox_type: str):
	if sandbox_type == "docker":
		return ("docker", str(COMPOSE_FILE))
	if sandbox_type == "local":
		return "local"
	raise ValueError(f"unknown sandbox_type {sandbox_type!r}; use docker or local")


@task
def foames_bench(
	agent: str = "claude_code",
	tasks: str = "",
	tier: str = "pure",
	sandbox_type: str = "docker",
	suite: str = "core",
	grade_sandbox: str = "auto",
	repo: str = "",
):
	selected = tasks_mod.select([t for t in tasks.split(",") if t] or None, tier, suite)
	dataset = [
		Sample(id=t.id, input=t.prompt, metadata={"task": t.id, "complexity": t.complexity}) for t in selected
	]
	# agent="" leaves the solver to Inspect's --solver or a Hawk eval set's agents and solvers, so
	# those runs need no inspect_swe.
	solver_kwargs = {"solver": _agent(agent)} if agent else {}
	return Task(
		dataset=dataset,
		setup=prepare_workspace(repo),
		cleanup=discard_host_workspace,
		scorer=foames_grader(repo, grade_sandbox),
		sandbox=_sandbox(sandbox_type),
		**solver_kwargs,
	)
