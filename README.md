# task-runner

A local, deterministic DAG task orchestration CLI for the Toka ecosystem.

`task-runner` reads a structured `task-runner.yaml` manifest, computes dependency closures, verifies acyclicity, and executes tasks sequentially in topological order with direct argument vectors.

## Installation

`task-runner` is an official application deliverable indexed on [pkg.tokalang.dev](https://pkg.tokalang.dev).

To consume it in your project, declare it in your `package.tk`:

```toka
pub const PACKAGE = (
    name = "my_project",
    version = "0.1.0",
    dependencies = (
        task_runner = "task-runner:0.1.0",
    )
)
```

Run `toka fetch` to resolve and cache the archive, then build the binary with `tokac`.

## Configuration (`task-runner.yaml`)

```yaml
version: 1
tasks:
  clean:
    program: "/bin/rm"
    args: ["-rf", "build/"]
  lint:
    program: "/usr/bin/true"
    args: []
  build:
    needs: ["clean", "lint"]
    program: "/usr/bin/env"
    args: ["echo", "building..."]
    cwd: "."
    env:
      BUILD_ENV: "production"
```

### Schema Rules

- Top-level mapping strictly requires `version: 1` and `tasks`.
- Each task accepts:
  - `program` (string, required): Non-empty executable path.
  - `args` (list of strings, optional): Command-line arguments.
  - `needs` (list of strings, optional): Upstream dependency task names.
  - `cwd` (string, optional): Working directory relative to the config file (directory escaping `..` is rejected).
  - `env` (string-to-string mapping, optional): Explicit environment variables.
- Unknown fields, empty task names, and duplicate keys are rejected before process startup.

## CLI Usage

```text
task-runner [--file <path>] [--plan | --dry-run | --list] [target_task...]
```

- `--file <path>`, `-f <path>`: Path to task configuration file (default: `task-runner.yaml`).
- `--plan`, `-p`: Print the computed topological execution plan without launching processes.
- `--dry-run`, `-n`: Print each planned task with its full argv and environment without executing.
- `--list`, `-l`: List all defined tasks and their direct dependencies.
- `--version`, `-v`: Print version number.
- `--help`, `-h`: Print help message.
- `[target_task...]`: Target task(s) to execute. If omitted, all tasks in the DAG are scheduled.

## Execution & Fail-Fast Model

1. **Dependency Resolution**: Given target tasks, computes transitive dependencies and builds the execution subgraph.
2. **Pre-flight Validation**: Rejects cycles, unknown dependencies, and invalid schemas before spawning any child processes.
3. **Topological Execution**: Executes tasks sequentially in stable topological order.
4. **Fail-Fast Semantics**: If any task fails (non-zero exit code), execution immediately stops. All subsequent unstarted tasks are marked `skipped`, and `task-runner` exits with code `1`.

## Security Model

- **No Shell Invocation**: `task-runner` passes `program` and `args` directly to the operating system via `std/process::Command`.
- **Literal Arguments**: Metacharacters (`;`, `&`, `|`, `$`, `\n`) are treated purely as literal string arguments and are never interpreted by a shell.

## Non-Goals (v0.1.0)

`task-runner` is intentionally focused:
- No cron / daemon / background workers.
- No network / remote tasks.
- No concurrent task execution.
- No automatic retries, caching, or timeout supervisors.
- No template expansion or shell interpolation.

## Qualification

Run the qualification suite against the Toka RC6 SDK:

```bash
TOKA_SDK=/path/to/extracted-rc6-sdk python3 tests/qualify.py
```
