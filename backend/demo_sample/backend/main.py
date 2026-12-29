from contextlib import contextmanager
import sqlite3
from typing import List, Optional
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

app = FastAPI()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=1000)
    completed: bool = False


class TaskUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=1000)
    completed: Optional[bool] = None


class Task(TaskCreate):
    id: int


@contextmanager
def database():
    conn = sqlite3.connect("todo.db", timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    completed INTEGER NOT NULL DEFAULT 0
                )
            """)
            yield conn
    finally:
        conn.close()


def find_task(db, task_id):
    row = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Task not found")
    return dict(row)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/tasks", response_model=List[Task])
def get_tasks():
    with database() as db:
        return [dict(row) for row in db.execute("SELECT * FROM tasks ORDER BY id DESC")]


@app.post("/tasks", response_model=Task, status_code=201)
def add_task(task: TaskCreate):
    title = task.title.strip()
    if not title:
        raise HTTPException(422, "Title cannot be empty")
    with database() as db:
        cursor = db.execute(
            "INSERT INTO tasks (title, description, completed) VALUES (?, ?, ?)",
            (title, task.description, task.completed),
        )
        return find_task(db, cursor.lastrowid)


@app.get("/tasks/search", response_model=List[Task])
def search_tasks(query: str = Query("", max_length=200)):
    pattern = "%" + query + "%"
    with database() as db:
        rows = db.execute(
            "SELECT * FROM tasks WHERE title LIKE ? OR description LIKE ? ORDER BY id DESC",
            (pattern, pattern),
        )
        return [dict(row) for row in rows]


@app.put("/tasks/{task_id}", response_model=Task)
def update_task(task_id: int, task: TaskUpdate):
    with database() as db:
        updated = find_task(db, task_id)
        changes = task.model_dump(exclude_unset=True, exclude_none=True)
        updated.update(changes)
        updated["title"] = updated["title"].strip()
        if not updated["title"]:
            raise HTTPException(422, "Title cannot be empty")
        db.execute(
            "UPDATE tasks SET title = ?, description = ?, completed = ? WHERE id = ?",
            (updated["title"], updated["description"], updated["completed"], task_id),
        )
        return find_task(db, task_id)


@app.delete("/tasks/{task_id}")
def delete_task(task_id: int):
    with database() as db:
        find_task(db, task_id)
        db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        return {"message": "Task deleted"}
