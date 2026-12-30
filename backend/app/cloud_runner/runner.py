import ast
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path("/tmp/devrely/source")
PROBE = Path(__file__).with_name("runtime_probe.py")


def tail(file, max_bytes=4000):
    file.seek(0, 2)
    file.seek(max(0, file.tell() - max_bytes))
    return file.read().decode("utf-8", errors="replace")


def run_tests():
    results = []
    for file in sorted(ROOT.rglob("*.py")):
        if file.is_symlink() or not file.is_file():
            continue
        name = str(file.relative_to(ROOT))
        try:
            source = file.read_text(encoding="utf-8-sig")
            ast.parse(source, filename=name)
            compile(source, name, "exec")
            status, message = "passed", "Python syntax is valid"
        except Exception as exc:
            status, message = "failed", str(exc)
        results.append({"file": name, "test": "python_syntax", "status": status, "message": message})
    runtime_executed = False
    functional_executed = False
    coverage = "Python syntax only"
    if (ROOT / "backend/main.py").is_file() and not any(r["status"] == "failed" for r in results):
        runtime_executed = True
        # Bounded disk-backed logs in the container's limited tmpfs.
        with tempfile.TemporaryDirectory() as working, tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
            try:
                process = subprocess.run(
                    [sys.executable, str(PROBE), str(ROOT)], cwd=working,
                    stdout=stdout, stderr=stderr, timeout=40
                )
                if process.returncode != 0:
                    raise RuntimeError(tail(stderr) or f"Runtime exited with code {process.returncode}")
                raw = tail(stdout, 20_000)
                probe = json.loads(raw.strip().splitlines()[-1])
                checks = probe["results"]
                if not checks or not any(r["test"] == "fastapi_runtime" and r["status"] == "passed" for r in checks):
                    raise RuntimeError("Runtime probe did not produce a valid report")
                results.extend(checks)
                functional_executed = bool(probe.get("functional_tests_executed"))
                coverage = probe.get("coverage", "FastAPI smoke checks")
            except Exception as exc:
                results.append({"file": "backend/main.py", "test": "fastapi_runtime", "status": "failed", "message": str(exc)[:4000]})
    passed = sum(r["status"] == "passed" for r in results)
    failed = sum(r["status"] == "failed" for r in results)
    report = {
        "test_type": "sandbox_validation",
        "runtime_tests_executed": runtime_executed,
        "functional_tests_executed": functional_executed,
        "coverage": coverage,
        "status": "no_tests" if not results else "failed" if failed else "passed",
        "total": len(results), "passed": passed, "failed": failed, "results": results,
    }
    print(json.dumps(report, indent=2))
    return 1 if failed else 2 if not results else 0


if __name__ == "__main__":
    raise SystemExit(run_tests())
