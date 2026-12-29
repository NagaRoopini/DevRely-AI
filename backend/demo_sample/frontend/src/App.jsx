import React, { useEffect, useState } from 'react';

const API = 'http://localhost:8000';

async function request(path, method = 'GET', data) {
  const response = await fetch(`${API}${path}`, {
    method,
    headers: data === undefined ? {} : { 'Content-Type': 'application/json' },
    body: data === undefined ? undefined : JSON.stringify(data),
  });
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(typeof error.detail === 'string' ? error.detail : `Request failed (${response.status})`);
  }
  return response.json();
}

export default function App() {
  const [tasks, setTasks] = useState([]);
  const [title, setTitle] = useState('');
  const [description, setDescription] = useState('');
  const [query, setQuery] = useState('');
  const [editing, setEditing] = useState(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    request('/tasks').then(data => {
      if (active) setTasks(data);
    }).catch(err => {
      if (active) setError(err.message);
    }).finally(() => {
      if (active) setBusy(false);
    });
    return () => { active = false; };
  }, []);

  async function run(action) {
    setBusy(true);
    setError('');
    try { await action(); }
    catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  function resetForm() {
    setEditing(null);
    setTitle('');
    setDescription('');
  }

  function submit(event) {
    event.preventDefault();
    if (!title.trim()) return;
    run(async () => {
      const data = { title: title.trim(), description: description.trim() };
      if (editing === null) {
        const created = await request('/tasks', 'POST', data);
        setTasks(previous => [created, ...previous]);
      } else {
        const updated = await request(`/tasks/${editing}`, 'PUT', data);
        setTasks(previous => previous.map(task => task.id === updated.id ? updated : task));
      }
      resetForm();
    });
  }

  function toggle(task) {
    run(async () => {
      const updated = await request(`/tasks/${task.id}`, 'PUT', { completed: !task.completed });
      setTasks(previous => previous.map(item => item.id === updated.id ? updated : item));
    });
  }

  function remove(task) {
    run(async () => {
      await request(`/tasks/${task.id}`, 'DELETE');
      setTasks(previous => previous.filter(item => item.id !== task.id));
      if (editing === task.id) resetForm();
    });
  }

  function edit(task) {
    setEditing(task.id);
    setTitle(task.title);
    setDescription(task.description || '');
  }

  const visible = tasks.filter(task =>
    `${task.title} ${task.description || ''}`.toLowerCase().includes(query.trim().toLowerCase())
  );

  return (
    <main className="App" style={{ maxWidth: 760, margin: '32px auto', padding: 20 }}>
      <h1>DevRely Todo App</h1>
      <p>{tasks.filter(t => t.completed).length} of {tasks.length} tasks completed</p>
      {error && <p role="alert" style={{ color: '#b91c1c' }}>{error}</p>}
      <form onSubmit={submit} style={{ display: 'grid', gap: 10, marginBottom: 24 }}>
        <label htmlFor="title">Task title</label>
        <input id="title" value={title} onChange={e => setTitle(e.target.value)} placeholder="What needs to be done?" maxLength={200} required />
        <label htmlFor="description">Description (optional)</label>
        <textarea id="description" value={description} onChange={e => setDescription(e.target.value)} rows={2} maxLength={1000} />
        <div style={{ display: 'flex', gap: 8 }}>
          <button type="button" onClick={submit} disabled={busy}>{editing === null ? 'Add task' : 'Save task'}</button>
          {editing !== null && <button type="button" onClick={resetForm} disabled={busy}>Cancel</button>}
        </div>
      </form>
      <label htmlFor="search">Search tasks</label>
      <input id="search" type="search" value={query} onChange={e => setQuery(e.target.value)} placeholder="Search by title or description" style={{ display: 'block', width: '100%', margin: '8px 0 20px' }} />
      {busy && <p>Loading...</p>}
      {!busy && !visible.length && <p>{query ? 'No matching tasks.' : 'No tasks yet. Add your first task.'}</p>}
      <ul style={{ padding: 0, listStyle: 'none', display: 'grid', gap: 12 }}>
        {visible.map(task => (
          <li key={task.id} style={{ border: '1px solid #d1d5db', borderRadius: 10, padding: 14 }}>
            <label style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
              <input type="checkbox" checked={task.completed} onChange={() => toggle(task)} disabled={busy} />
              <strong style={{ textDecoration: task.completed ? 'line-through' : 'none' }}>{task.title}</strong>
            </label>
            {task.description && <p>{task.description}</p>}
            <div style={{ display: 'flex', gap: 8, marginTop: 12 }}>
              <button type="button" disabled={busy} onClick={() => edit(task)}>Edit</button>
              <button type="button" disabled={busy} onClick={() => remove(task)}>Delete</button>
            </div>
          </li>
        ))}
      </ul>
    </main>
  );
}
