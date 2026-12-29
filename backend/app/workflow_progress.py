"""Per-run progress from real workflow checkpoints, independent of model output."""
from copy import deepcopy
import time

STAGES = (
    ("manager", "AI Manager"),
    ("planner", "Planner"),
    ("architect", "Architecture"),
    ("coder", "Coder"),
    ("validation", "Static validation"),
    ("tester", "Tester"),
    ("fixer", "Fixer"),
)


class WorkflowProgress:
    def __init__(self, on_change=None):
        self.on_change = on_change
        self.started_at = time.time()
        self.finished_at = None
        self.current = None
        self.stages = [
            {"id": key, "label": label, "status": "queued", "detail": "",
             "started_at": None, "finished_at": None}
            for key, label in STAGES
        ]
        self.files = []
        self.active_file = None
        self.attempt = None
        self.detail = "Waiting for the AI workflow to start"
        self.status = "running"

    def snapshot(self):
        items = deepcopy(self.stages)
        files = deepcopy(self.files)
        done = sum(s["status"] in {"completed", "warning", "skipped"} for s in items)
        return {
            "status": self.status,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "stage": self.current,
            "detail": self.detail,
            "steps_completed": done,
            "total_steps": len(items),
            "stages": items,
            "files": files,
            "files_completed": sum(f["status"] == "completed" for f in files),
            "total_files": len(files),
            "active_file": self.active_file,
            "attempt": self.attempt,
        }

    def emit(self):
        if self.on_change:
            self.on_change(self.snapshot())

    def _step(self, stage):
        return next(s for s in self.stages if s["id"] == stage)

    def start(self, stage, detail):
        self.current = stage
        self.detail = detail
        self.active_file = None
        self.attempt = None
        self._step(stage).update(status="running", detail=detail, started_at=time.time())
        self.emit()

    def update(self, detail, attempt=None):
        self.detail = detail
        self.attempt = attempt
        if self.current:
            self._step(self.current)["detail"] = detail
        self.emit()

    def finish(self, stage, detail, status="completed"):
        self._step(stage).update(status=status, detail=detail, finished_at=time.time())
        self.detail = detail
        self.current = None
        self.active_file = None
        self.attempt = None
        self.emit()

    def set_files(self, filenames):
        self.files = [{"path": file, "status": "queued"} for file in filenames]
        self.emit()

    def start_file(self, name, attempt=1):
        file = next(f for f in self.files if f["path"] == name)
        file["status"] = "running"
        self.active_file = name
        self.update(f"Generating {name}", attempt=attempt)

    def finish_file(self, name):
        next(f for f in self.files if f["path"] == name)["status"] = "completed"
        self.active_file = None
        self.update(f"Saved {name}")

    def complete(self):
        self.status = "completed"
        self.finished_at = time.time()
        self.detail = "Generated source saved. Run sandbox tests to verify it."
        self.emit()

    def fail(self, detail):
        self.status = "failed"
        self.finished_at = time.time()
        self.detail = str(detail)[:1600]
        if self.current:
            self._step(self.current).update(status="failed", detail=self.detail, finished_at=self.finished_at)
        if self.active_file:
            for f in self.files:
                if f["path"] == self.active_file:
                    f["status"] = "failed"
        self.emit()
