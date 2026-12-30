"""Trusted smoke tests and a small, explicit Todo CRUD contract probe."""
import json
import sys
from pathlib import Path

from fastapi.testclient import TestClient


def schema_properties(schema, document):
    if "$ref" in schema and schema["$ref"].startswith("#/components/schemas/"):
        schema = document.get("components", {}).get("schemas", {}).get(schema["$ref"].split("/")[-1], {})
    return schema.get("properties", {}), set(schema.get("required", []))


def request_schema(operation, document):
    return schema_properties(operation.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {}), document)


def todo_contract(document):
    paths = document.get("paths", {})
    for base in ("/tasks", "/todos", "/api/tasks", "/api/todos"):
        ops = paths.get(base, {})
        if not {"post", "get"} <= set(ops):
            continue
        details = [(p, o) for p, o in paths.items() if p.startswith(base + "/{") and p.endswith("}") and {"put", "delete"} <= set(o)]
        if not details:
            continue
        props, required = request_schema(ops["post"], document)
        fields = [f for f in ("task", "name", "text", "title") if f in props]
        if len(fields) != 1 or not required <= {fields[0], "completed", "id"}:
            continue
        detail, detail_ops = details[0]
        update_props, update_required = request_schema(detail_ops["put"], document)
        if "completed" not in update_props or not update_required <= {fields[0], "completed", "id"}:
            continue
        return base, detail, fields[0], props, update_required
    return None


def probe(root):
    results = []
    sys.path.insert(0, str(Path(root) / "backend"))
    from main import app

    def check(name, func):
        try:
            func()
            results.append({"file": "backend/main.py", "test": name, "status": "passed", "message": "Check passed"})
            return True
        except Exception as exc:
            results.append({"file": "backend/main.py", "test": name, "status": "failed", "message": str(exc)[:1500] or type(exc).__name__})
            return False

    with TestClient(app) as client:
        response = client.get("/openapi.json")
        assert response.status_code == 200, f"OpenAPI HTTP {response.status_code}: {response.text[:300]}"
        document = response.json()
        if "/health" in document.get("paths", {}):
            response = client.get("/health")
            assert response.status_code == 200, f"Health HTTP {response.status_code}: {response.text[:300]}"
        results.append({"file": "backend/main.py", "test": "fastapi_runtime", "status": "passed", "message": "FastAPI startup, OpenAPI and available health check passed"})
        contract = todo_contract(document)
        if not contract:
            return {"results": results, "functional_tests_executed": False, "coverage": "No supported Todo CRUD contract detected; startup smoke checks only"}
        base, detail, field, props, update_required = contract
        created_id = None
        payload = {field: "DevRely sandbox test"}
        if "completed" in props:
            payload["completed"] = False

        def list_tasks():
            r = client.get(base)
            assert r.status_code == 200, f"List HTTP {r.status_code}: {r.text[:300]}"
            assert isinstance(r.json(), list), "List response must be an array"

        def create_task():
            nonlocal created_id
            r = client.post(base, json=payload)
            assert r.status_code in (200, 201), f"Create HTTP {r.status_code}: {r.text[:300]}"
            data = r.json()
            assert data.get(field) == payload[field] and "id" in data, "Create response lacks task or id"
            created_id = data["id"]

        def update_task():
            data = {"completed": True}
            if field in update_required:
                data[field] = payload[field]
            r = client.put(detail.split("{", 1)[0] + str(created_id), json=data)
            assert r.status_code == 200, f"Update HTTP {r.status_code}: {r.text[:300]}"
            assert r.json().get("completed") is True, "Update did not mark task completed"

        def delete_task():
            r = client.delete(detail.split("{", 1)[0] + str(created_id))
            assert r.status_code in (200, 204), f"Delete HTTP {r.status_code}: {r.text[:300]}"
            remaining = client.get(base)
            assert remaining.status_code == 200, f"List after delete HTTP {remaining.status_code}"
            assert all(item.get("id") != created_id for item in remaining.json()), "Deleted task still listed"

        check("todo_list", list_tasks)
        if check("todo_create", create_task):
            check("todo_update", update_task)
            check("todo_delete", delete_task)
        return {"results": results, "functional_tests_executed": True, "coverage": "Todo list/create/update/delete (dependent tests skipped if creation fails)"}


if __name__ == "__main__":
    print(json.dumps(probe(sys.argv[1])))
