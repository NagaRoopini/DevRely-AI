"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Plus, Search, FolderCode, Trash2 } from "lucide-react";
import { Heading, Empty } from "@/components/Blocks";
import { api } from "@/lib/api";

type Project = { id: number; name: string; prompt: string; status: string };

export default function Projects() {
  const [items, setItems] = useState<Project[]>([]);
  const [q, setQ] = useState("");
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState<Project | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const modal = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = modal.current;
    if (selected && dialog && !dialog.open) dialog.showModal();
    return () => { if (dialog?.open) dialog.close(); };
  }, [selected]);

  async function load() {
    setLoading(true);
    setError("");
    try { setItems(await api("/api/projects")); }
    catch (e: unknown) { setError(e instanceof Error ? e.message : "Unable to load projects."); }
    finally { setLoading(false); }
  }

  useEffect(() => { void load(); }, []);
  const filtered = items.filter(x => x.name.toLowerCase().includes(q.toLowerCase()));

  async function remove() {
    if (!selected || busy) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await api(`/api/projects/${selected.id}`, { method: "DELETE" });
      setItems(previous => previous.filter(p => p.id !== selected.id));
      setNotice(`"${selected.name}" was deleted.`);
      setSelected(null);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Unable to delete project.");
    } finally {
      setBusy(false);
    }
  }

  return <>
    <Heading eyebrow="Workspace" title="My projects" sub="All your ideas, plans and generated code in one place."
      action={<Link href="/projects/new" className="btn btn-primary"><Plus size={16}/> New project</Link>}/>
    <div className="relative mb-5 max-w-sm">
      <Search className="absolute left-3 top-3 text-gray-400" size={17}/>
      <input aria-label="Search projects" className="field pl-10" placeholder="Search projects..." value={q} onChange={e => setQ(e.target.value)}/>
    </div>
    {notice && <p role="status" className="mb-4 rounded-xl bg-green-50 p-3 text-sm text-green-800">{notice}</p>}
    {error && !selected && <p role="alert" className="mb-4 text-sm text-red-600">{error} <button onClick={load} className="underline">Retry</button></p>}
    {loading ? <p className="text-sm text-gray-500">Loading projects...</p> :
      !filtered.length ? <Empty title="No projects found" desc="Create a draft or import the Todo example."/> :
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {filtered.map(p => <article key={p.id} className="card flex flex-col p-5">
          <Link href={`/workspace?project=${p.id}`} className="block flex-1">
            <div className="flex items-center justify-between"><FolderCode/><span className="text-xs text-gray-400">{p.status}</span></div>
            <h3 className="mt-5 break-words font-semibold">{p.name}</h3>
            <p className="mt-2 line-clamp-3 text-sm text-gray-500">{p.prompt}</p>
          </Link>
          <div className="mt-5 flex items-center justify-between border-t border-gray-100 pt-4">
            <Link href={`/workspace?project=${p.id}`} className="text-sm font-medium text-ink">Open project</Link>
            <button type="button" aria-label={`Delete ${p.name}`}
              className="inline-flex items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-red-700 hover:bg-red-50"
              disabled={p.status === "running"} onClick={() => { setSelected(p); setError(""); setNotice(""); }}>
              <Trash2 size={15}/> Delete
            </button>
          </div>
        </article>)}
      </div>}
    {selected && <dialog ref={modal} aria-labelledby="delete-project-title"
      className="card m-auto w-[92vw] max-w-md p-6 backdrop:bg-black/40"
      onCancel={e => { e.preventDefault(); if (!busy) { setSelected(null); setError(""); } }}>
        <div className="mb-4 grid h-11 w-11 place-items-center rounded-full bg-red-50 text-red-700"><Trash2 size={22}/></div>
        <h2 id="delete-project-title" className="text-lg font-semibold">Delete project?</h2>
        <p className="mt-3 break-words text-sm leading-6 text-gray-600">This will permanently delete <strong>{selected.name}</strong>, its generated files, tests and project history. This cannot be undone.</p>
        <p className="mt-2 text-xs text-gray-500">Download the ZIP from your workspace first if you want a backup.</p>
        {error && <p role="alert" className="mt-3 rounded-xl bg-red-50 p-3 text-sm text-red-700">{error}</p>}
        <div className="mt-6 flex justify-end gap-2">
          <button type="button" autoFocus className="btn btn-light" disabled={busy} onClick={() => { setSelected(null); setError(""); }}>Cancel</button>
          <button type="button" className="btn bg-red-700 text-white hover:bg-red-800" disabled={busy} onClick={remove}>{busy ? "Deleting..." : "Delete project"}</button>
        </div>
    </dialog>}
  </>;
}
