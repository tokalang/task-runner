#!/usr/bin/env python3
import os
import sys
import subprocess
import tempfile
import pathlib
import json

def log(msg):
    print(f"[QUALIFY] {msg}", flush=True)

def find_sdk():
    sdk_env = os.environ.get("TOKA_SDK")
    if sdk_env and os.path.isdir(sdk_env):
        tokac = os.path.join(sdk_env, "bin", "tokac")
        lib_dir = os.path.join(sdk_env, "lib")
        if os.path.exists(tokac) and os.path.isdir(lib_dir):
            return tokac, lib_dir
    default_tokac = "/tmp/toka-sdk-rc6/bin/tokac"
    default_lib = "/tmp/toka-sdk-rc6/lib"
    if os.path.exists(default_tokac) and os.path.isdir(default_lib):
        return default_tokac, default_lib
    raise RuntimeError("Could not find Toka RC6 SDK. Please set TOKA_SDK=/path/to/extracted-sdk")

def run_cmd(cmd, cwd=None, check=True):
    res = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if check and res.returncode != 0:
        raise RuntimeError(f"Command failed (exit {res.returncode}): {' '.join(cmd)}\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
    return res

def main():
    log("Starting task-runner v0.1.2 qualification test suite...")
    repo_root = pathlib.Path(__file__).resolve().parent.parent
    tokac_bin, sdk_lib = find_sdk()
    log(f"Using Toka compiler: {tokac_bin}")
    log(f"Using standard library: {sdk_lib}")

    # Step 1: Compile task-runner application
    log("Step 1: Compiling task-runner binary...")
    bin_path = repo_root / "target" / "task-runner"
    bin_path.parent.mkdir(parents=True, exist_ok=True)
    compile_cmd = [
        tokac_bin,
        "-I", sdk_lib,
        "-I", str(repo_root),
        str(repo_root / "src" / "main.tk"),
        "-o", str(bin_path)
    ]
    run_cmd(compile_cmd, cwd=str(repo_root))
    assert bin_path.exists(), "task-runner binary was not generated"

    # Step 2: Compile argv_probe test tool
    log("Step 2: Compiling tests/argv_probe binary...")
    probe_path = repo_root / "target" / "argv_probe"
    probe_compile_cmd = [
        tokac_bin,
        "-I", sdk_lib,
        str(repo_root / "tests" / "argv_probe.tk"),
        "-o", str(probe_path)
    ]
    run_cmd(probe_compile_cmd, cwd=str(repo_root))
    assert probe_path.exists(), "argv_probe binary was not generated"

    # Step 3: CLI basics (--help, --version, --list)
    log("Step 3: Testing CLI baseline options (--help, --version, --list)...")
    res = run_cmd([str(bin_path), "--help"])
    assert "Usage:" in res.stdout, "Help output missing Usage header"

    res = run_cmd([str(bin_path), "--version"])
    assert "task-runner 0.1.2" in res.stdout, "Version string mismatch"

    res = run_cmd([str(bin_path), "-f", str(repo_root / "tests" / "fixtures" / "valid_multi_dag.yaml"), "--list"])
    assert "* setup" in res.stdout and "* package" in res.stdout, "--list output missing tasks"

    # Step 4: Deterministic Topological Sort with Lexicographical Tie-breaking
    log("Step 4: Testing deterministic lexicographical tie-breaking (--plan)...")
    res = run_cmd([str(bin_path), "-f", str(repo_root / "tests" / "fixtures" / "lexicographical_dag.yaml"), "--plan"])
    plan_out = res.stdout
    idx_alpha = plan_out.find("1. alpha")
    idx_middle = plan_out.find("2. middle")
    idx_zebra = plan_out.find("3. zebra")
    assert idx_alpha != -1 and idx_middle != -1 and idx_zebra != -1, "Plan missing expected tasks"
    assert idx_alpha < idx_middle < idx_zebra, f"Lexicographical order violated:\n{plan_out}"

    # Step 5: Multi-level DAG execution
    log("Step 5: Testing multi-level DAG live execution...")
    res = run_cmd([str(bin_path), "-f", str(repo_root / "tests" / "fixtures" / "valid_multi_dag.yaml")])
    assert "Result: SUCCESS" in res.stdout, "Execution did not report SUCCESS"
    assert "Total: 4 | Passed: 4 | Failed: 0 | Skipped: 0" in res.stdout, "Execution counts mismatch"

    # Step 6: Targeted task execution (Dependency closure subgraph)
    log("Step 6: Testing targeted task execution...")
    res = run_cmd([str(bin_path), "-f", str(repo_root / "tests" / "fixtures" / "valid_multi_dag.yaml"), "build"])
    assert "Running task 'setup'" in res.stdout, "Dependency 'setup' was not executed for target 'build'"
    assert "Running task 'build'" in res.stdout, "Target 'build' was not executed"
    assert "Running task 'lint'" not in res.stdout, "Unrelated task 'lint' should not be executed"
    assert "Running task 'package'" not in res.stdout, "Downstream task 'package' should not be executed"

    # Step 7: Pre-flight Global Validation (Unrelated Broken Task & Cycle with Observable Marker Absence)
    log("Step 7: Testing pre-flight global DAG validation (unrelated broken/cycle tasks)...")
    
    # 7a: Unrelated broken dependency must block wanted task execution without spawning child process
    with tempfile.TemporaryDirectory(prefix="task-runner-preflight-dep-") as tmp_dir:
        marker_file = os.path.join(tmp_dir, "must_never_exist_dep.txt")
        test_yaml = os.path.join(tmp_dir, "unrelated_broken.yaml")
        with open(test_yaml, "w") as f:
            f.write(f"""version: 1
tasks:
  wanted:
    program: "/usr/bin/touch"
    args: ["{marker_file}"]
  broken:
    needs: ["nonexistent_ghost_task"]
    program: "/usr/bin/true"
    args: []
""")
        res = run_cmd([str(bin_path), "-f", test_yaml, "wanted"], check=False)
        assert res.returncode == 1, f"Expected returncode 1 for global unknown dep, got {res.returncode}"
        assert not os.path.exists(marker_file), "CRITICAL: Child process spawned despite global unknown dependency!"
        assert "nonexistent_ghost_task" in res.stdout or "nonexistent_ghost_task" in res.stderr

    # 7b: Unrelated cycle must block wanted task execution without spawning child process
    with tempfile.TemporaryDirectory(prefix="task-runner-preflight-cycle-") as tmp_dir:
        marker_file = os.path.join(tmp_dir, "must_never_exist_cycle.txt")
        test_yaml = os.path.join(tmp_dir, "unrelated_cycle.yaml")
        with open(test_yaml, "w") as f:
            f.write(f"""version: 1
tasks:
  wanted:
    program: "/usr/bin/touch"
    args: ["{marker_file}"]
  hidden_a:
    needs: ["hidden_b"]
    program: "/usr/bin/true"
  hidden_b:
    needs: ["hidden_a"]
    program: "/usr/bin/true"
""")
        res = run_cmd([str(bin_path), "-f", test_yaml, "wanted"], check=False)
        assert res.returncode == 1, f"Expected returncode 1 for global cycle, got {res.returncode}"
        assert not os.path.exists(marker_file), "CRITICAL: Child process spawned despite global cycle!"
        assert "cyclic dependency detected" in res.stdout or "cyclic dependency detected" in res.stderr

    # Step 8: Unknown dependency interception & Direct cycle fixtures
    log("Step 8: Testing direct cycle and unknown dependency fixtures...")
    res = run_cmd([str(bin_path), "-f", str(repo_root / "tests" / "fixtures" / "cyclic_dag.yaml")], check=False)
    assert res.returncode == 1, "Expected cycle failure"
    assert "cyclic dependency detected" in res.stdout or "cyclic dependency detected" in res.stderr

    res = run_cmd([str(bin_path), "-f", str(repo_root / "tests" / "fixtures" / "unknown_dep.yaml")], check=False)
    assert res.returncode == 1, "Expected unknown dep failure"

    # Step 9: Strict Schema validation (unknown top field, unknown task field, escaping cwd, absolute cwd, non-string env, duplicate keys)
    log("Step 9: Testing strict YAML schema validation & duplicate-key rejection...")
    res = run_cmd([str(bin_path), "-f", str(repo_root / "tests" / "fixtures" / "unknown_top_field.yaml")], check=False)
    assert res.returncode == 1, "Expected rejection for unknown top field"

    res = run_cmd([str(bin_path), "-f", str(repo_root / "tests" / "fixtures" / "unknown_task_field.yaml")], check=False)
    assert res.returncode == 1, "Expected rejection for unknown task field"

    # 9a: Escaping cwd
    res = run_cmd([str(bin_path), "-f", str(repo_root / "tests" / "fixtures" / "escaping_cwd.yaml")], check=False)
    assert res.returncode == 1, "Expected rejection for escaping cwd"
    assert "cannot escape configuration directory" in res.stdout or "cannot escape configuration directory" in res.stderr

    # 9b: Absolute cwd rejection
    res = run_cmd([str(bin_path), "-f", str(repo_root / "tests" / "fixtures" / "absolute_cwd.yaml")], check=False)
    assert res.returncode == 1, "Expected rejection for absolute cwd"
    assert "must be a relative path" in res.stdout or "must be a relative path" in res.stderr

    # 9c: Non-string env rejection (numbers, booleans)
    res = run_cmd([str(bin_path), "-f", str(repo_root / "tests" / "fixtures" / "invalid_env_non_string.yaml")], check=False)
    assert res.returncode == 1, "Expected rejection for non-string env values"
    assert "must be a string" in res.stdout or "must be a string" in res.stderr

    # 9d: Duplicate task keys fixture execution
    res = run_cmd([str(bin_path), "-f", str(repo_root / "tests" / "fixtures" / "duplicate_task_key.yaml")], check=False)
    assert res.returncode == 1, f"Expected rejection for duplicate task key, got returncode {res.returncode}"

    # Step 10: Fail-Fast execution model
    log("Step 10: Testing fail-fast execution and downstream skipping...")
    with tempfile.TemporaryDirectory(prefix="task-runner-fail-fast-") as tmp_dir:
        fail_yaml = os.path.join(tmp_dir, "fail_fast.yaml")
        with open(fail_yaml, "w") as f:
            f.write(f"""version: 1
tasks:
  step1:
    program: "{probe_path}"
    args: ["first_ok"]
  step2_fail:
    needs: ["step1"]
    program: "{probe_path}"
    args: ["trigger_failure"]
    env:
      PROBE_EXIT_CODE: "42"
  step3_downstream:
    needs: ["step2_fail"]
    program: "{probe_path}"
    args: ["should_be_skipped"]
""")
        res = run_cmd([str(bin_path), "-f", fail_yaml], check=False)
        assert res.returncode == 1, f"Expected exit code 1 on task failure, got {res.returncode}"
        assert "Task 'step1' completed successfully" in res.stdout, "step1 should succeed"
        assert "Task 'step2_fail' failed with exit code 42" in res.stdout, "step2_fail exit code mismatch"
        assert "Task 'step3_downstream' skipped due to previous failure (fail-fast)" in res.stdout, "step3 was not skipped"
        assert "Result: FAILURE" in res.stdout, "Summary should report FAILURE"

    # Step 11: Dry-Run zero side-effect verification
    log("Step 11: Testing --dry-run zero side-effect guarantee...")
    with tempfile.TemporaryDirectory(prefix="task-runner-dryrun-") as tmp_dir:
        marker_file = os.path.join(tmp_dir, "must_not_exist.txt")
        dryrun_yaml = os.path.join(tmp_dir, "dryrun.yaml")
        with open(dryrun_yaml, "w") as f:
            f.write(f"""version: 1
tasks:
  create_marker:
    program: "/usr/bin/touch"
    args: ["{marker_file}"]
""")
        res = run_cmd([str(bin_path), "-f", dryrun_yaml, "--dry-run"])
        assert res.returncode == 0, f"Dry-run exited with {res.returncode}"
        assert not os.path.exists(marker_file), "Dry-run created a side-effect file!"
        assert "[DRY-RUN]" in res.stdout, "Missing [DRY-RUN] header"

    # Step 12: Direct Argv literal safety (No shell execution)
    log("Step 12: Testing literal argv vector preservation (Zero Shell Interpretation)...")
    with tempfile.TemporaryDirectory(prefix="task-runner-security-") as tmp_dir:
        marker_path = os.path.join(tmp_dir, "injected_marker.txt")
        metachar_arg = f"; touch {marker_path} ; echo injected | cat"
        security_yaml = os.path.join(tmp_dir, "security.yaml")
        with open(security_yaml, "w") as f:
            f.write(f"""version: 1
tasks:
  probe_security:
    program: "{probe_path}"
    args: ["{metachar_arg}", "$HOME", "spaced value with \\n newline"]
""")
        res = run_cmd([str(bin_path), "-f", security_yaml])
        assert res.returncode == 0, f"Security probe run failed with {res.returncode}"
        assert not os.path.exists(marker_path), "CRITICAL: Metacharacter in argument was executed by shell!"
        assert f"ARGV[1]={metachar_arg}" in res.stdout, "Argument was not passed literally to child process"
        assert "ARGV[2]=$HOME" in res.stdout, "$HOME was unexpectedly expanded"

    # Step 13: CWD and Explicit ENV Isolation
    log("Step 13: Testing explicit environment variables and lexical working directory...")
    with tempfile.TemporaryDirectory(prefix="task-runner-env-") as tmp_dir:
        sub_dir = os.path.join(tmp_dir, "sub_workspace")
        os.makedirs(sub_dir, exist_ok=True)
        env_yaml = os.path.join(tmp_dir, "env_test.yaml")
        with open(env_yaml, "w") as f:
            f.write(f"""version: 1
tasks:
  test_env_and_cwd:
    program: "{probe_path}"
    args: []
    cwd: "sub_workspace"
    env:
      TASK_RUNNER_TEST_ENV: "verified_secret_token_123"
""")
        res = run_cmd([str(bin_path), "-f", env_yaml])
        assert res.returncode == 0, f"Env test run failed with {res.returncode}"
        assert "ENV[TASK_RUNNER_TEST_ENV]=verified_secret_token_123" in res.stdout, "Environment variable was not passed to process"
        assert f"CWD={os.path.realpath(sub_dir)}" in res.stdout or f"CWD={sub_dir}" in res.stdout, "Working directory was not configured properly"

    log("ALL 13 QUALIFICATION TESTS PASSED (100% SUCCESS)!")

if __name__ == "__main__":
    main()
