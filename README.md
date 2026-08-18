# task-runner

An official standalone application deliverable for Toka providing local, deterministic Directed Acyclic Graph (DAG) task orchestration.

## Features

- **Strict Schema Validation**: Supports declarative `task-runner.yaml` with pre-flight schema, unknown field rejection, and global cycle/dependency validation.
- **Lexical CWD Isolation**: `cwd` is lexically relative to the configuration directory; absolute paths (`/`, `\`) and `..` escaping components are rejected.
- **Strict Environment Mapping**: `env` requires a strict `string -> string` mapping; non-string values are rejected at parse time.
- **Topological Determinism**: Kahn's algorithm with deterministic lexicographical tie-breaking across parallel ready tasks.
- **Fail-Fast Semantics**: Immediate halting upon the first failing task; all downstream and remaining unexecuted tasks are marked `SKIPPED`.
- **Zero Shell Invocation**: The runner never wraps a command in `sh -c`; it forwards the configured program and literal argv directly to the OS process launcher without string expansion or metacharacter interpretation.
- **Comprehensive CLI**: Inspect tasks (`--list`), plan DAGs (`--plan`), simulate safely (`--dry-run`), or execute targets directly.

## Installation & Consumption

In your Toka project manifest (`package.tk`):

```toka
dependencies = (
    task_runner = "task-runner:0.1.2",
)
```

## Configuration Specification (`task-runner.yaml`)

```yaml
version: 1
tasks:
  lint:
    program: "/usr/bin/true"
    args: []
    needs: []
    cwd: "."
    env:
      MODE: "check"
  test:
    needs: ["lint"]
    program: "/usr/bin/true"
    args: []
```

### Schema Rules

1. **Top-Level**: Strictly `version: 1` and `tasks`.
2. **Tasks**: Each task key must be non-empty. Only `program`, `args`, `needs`, `cwd`, and `env` are permitted.
3. **`program`**: Required non-empty string.
4. **`args`**: Optional list of strings.
5. **`needs`**: Optional list of non-empty strings referencing valid task names.
6. **`cwd`**: Optional string lexically relative to the configuration directory. Absolute paths (`/`, `\`) and `..` components are rejected.
7. **`env`**: Optional string-to-string key-value mapping (numeric or boolean values must be quoted as strings).

## CLI Usage

```bash
# Display help and version
task-runner --help
task-runner --version

# List tasks and dependencies
task-runner --list

# Preview topological plan without execution
task-runner --plan

# Dry-run execution simulation (zero process spawning)
task-runner --dry-run

# Run full DAG or specific target tasks
task-runner
task-runner test package
```

## Security & Execution Model

The runner executes tasks as direct child processes via the OS process launcher (`posix_spawnp` / `execvp`). Arguments containing characters such as `;`, `&`, `|`, `$`, or `\n` are passed verbatim to the child process as literal arguments without shell expansion.
