import ast
import json
import re


def inspect_source(filename, source):
    errors = []

    try:
        if filename.endswith(".py"):
            tree = ast.parse(source)
            compile(source, filename, "exec")

            for node in tree.body:
                if isinstance(node, ast.Assign):
                    value = node.value

                    if isinstance(value, ast.Call):
                        name = ast.unparse(value.func)

                        if name in ("connect", "sqlite3.connect"):
                            errors.append(
                                "Module-level SQLite connection: "
                                "use per-request connections for FastAPI."
                            )

        elif filename.endswith(".json"):
            json.loads(source)

        elif filename.endswith("requirements.txt"):
            for line in source.splitlines():
                if re.match(
                    r"^\s*sqlite3\b", line, re.I
                ):
                    errors.append(
                        "sqlite3 is built into Python; "
                        "remove it from pip requirements."
                    )

    except (SyntaxError, ValueError) as exc:
        errors.append(str(exc))

    return errors


def validate_and_repair(files, repair, max_attempts=2):
    updated = dict(files)
    report = []

    for filename, source in files.items():
        errors = inspect_source(filename, source)
        attempts = 0

        while errors and attempts < max_attempts:
            attempts += 1

            try:
                candidate = repair(
                    filename,
                    updated[filename],
                    errors,
                )

                if not candidate or not candidate.strip():
                    break

                remaining = inspect_source(
                    filename, candidate
                )

                if len(remaining) >= len(errors):
                    break

                updated[filename] = candidate
                errors = remaining

            except Exception as exc:
                import logging

                logging.getLogger("codepilot.agents").exception(
                    "REPAIR FAILED: %s", filename
                )

                errors = inspect_source(
                    filename, updated[filename]
                )

                errors.append(
                    f"Repair error: {type(exc).__name__}: {exc}"
                )

                continue

        report.append({
            "file": filename,
            "status": (
                "issues_found" if errors
                else "no_detected_issues"
            ),
            "repair_attempts": attempts,
            "changed": updated[filename] != source,
            "issues": errors
        })

    return updated, {
        "test_type": "static_validation",
        "functional_tests_executed": False,
        "results": report
    }

