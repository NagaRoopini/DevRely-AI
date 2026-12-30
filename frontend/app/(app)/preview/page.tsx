"use client";

import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { Monitor, Smartphone, Play, Square, ShieldCheck, LoaderCircle } from "lucide-react";
import { Heading } from "@/components/Blocks";
import { api } from "@/lib/api";

type PreviewState = {
  status: string; url?: string; worker_online?: boolean; stale?: boolean;
  message?: string; expires_at?: number;
};

export default function PreviewPage() {
  const id = useSearchParams().get("project");
  const [project, setProject] = useState<any>(null);
  const [projects, setProjects] = useState<any[]>([]);
  const [state, setState] = useState<PreviewState | null>(null);
  const [test, setTest] = useState<any>(null);
  const [action, setAction] = useState("");
  const [error, setError] = useState("");
  const [networkError, setNetworkError] = useState("");
  const [mobile, setMobile] = useState(false);

  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    setProject(null); setState(null); setTest(null); setError(""); setNetworkError("");
    if (!id) {
      api("/api/projects").then(data => { if (active) setProjects(data); })
        .catch(e => { if (active) setNetworkError(e.message); });
      return () => { active = false; };
    }
    async function refresh() {
      try {
        const [p, preview, tests] = await Promise.all([
          api(`/api/projects/${id}`),
          api(`/api/projects/${id}/preview`),
          api(`/api/projects/${id}/sandbox-test`),
        ]);
        if (active) { setProject(p); setState(preview); setTest(tests); setNetworkError(""); }
      } catch (e) {
        if (active) setNetworkError(e instanceof Error ? e.message : String(e));
      } finally {
        if (active) timer = setTimeout(refresh, 2500);
      }
    }
    refresh();
    return () => { active = false; clearTimeout(timer); };
  }, [id]);

  async function control(method: "POST" | "DELETE") {
    if (!id || action) return;
    setError(""); setAction(method);
    try {
      const next = await api(`/api/projects/${id}/preview`, { method });
      setState(next);
    } catch(e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setAction(""); }
  }

  const status = state?.status || "not_started";
  const active = ["queued","starting","ready","stopping"].includes(status);
  const verified = test?.status === "passed" && !test?.stale;
  let validURL = false;
  try {
    const u = new URL(state?.url || "");
    validURL = u.protocol === "https:" && !u.username && !u.password && typeof window !== "undefined" && u.origin !== window.location.origin;
  } catch {}
  const show = status === "ready" && validURL && !state?.stale && state?.worker_online;

  return <>
    <Heading eyebrow="DevRely workspace" title="Application preview"
      sub={project?.name || "Select a saved project to open its temporary preview."}
      action={id ? <Link className="btn btn-light" href={`/workspace?project=${id}`}>Back to workspace</Link> : undefined} />

    {(error || networkError) && <div role="alert" className="mb-5 rounded-xl bg-red-50 p-4 text-sm text-red-700">{error || networkError}</div>}

    {!id ? <div className="card p-6">
      <h2 className="font-semibold">Select a project</h2>
      <div className="mt-3 space-y-2">{projects.map(p => <Link key={p.id} href={`/preview?project=${p.id}`} className="block rounded-xl border px-4 py-3 hover:bg-gray-50">{p.name}</Link>)}</div>
      {!projects.length && <Link className="btn btn-light mt-3" href="/projects">Open My Projects</Link>}
    </div> : !project ? <p className="text-sm text-gray-500">Loading project...</p> : <>
      <div className="card mb-5 p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="grid h-10 w-10 place-items-center rounded-xl bg-gray-100"><Monitor size={21}/></div>
            <div><h2 className="font-semibold">{project.name}</h2>
              <p className="text-sm text-gray-500">{status.replace(/_/g," ")}{state?.stale ? " · Saved code changed" : ""}</p>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            {!active && <button className="btn btn-primary" disabled={!!action || !verified || !state?.worker_online || project.status === "running"} onClick={() => control("POST")}><Play size={15}/> {action === "POST" ? "Starting..." : "Start preview"}</button>}
            {active && <button className="btn btn-light" disabled={!!action || status === "stopping"} onClick={() => control("DELETE")}><Square size={15}/> Stop preview</button>}
            <Link className="btn btn-light" href={`/testing?project=${id}`}>Testing & reports</Link>
            <Link className="btn btn-light" href={`/editor?project=${id}`}>Code editor</Link>
          </div>
        </div>
        {!verified && <p className="mt-4 rounded-lg bg-amber-50 p-3 text-sm text-amber-900">Run sandbox tests on the saved code before starting a preview.</p>}
        {state && !state.worker_online && <p className="mt-4 rounded-lg bg-amber-50 p-3 text-sm text-amber-900">Cloud previews are not configured. The site owner must configure Daytona credentials and confirm trial-only billing.</p>}
        {state?.stale && <p className="mt-4 text-sm text-amber-700">Stop this preview and start a new one after testing your changes.</p>}
        {state?.message && <p className="mt-3 whitespace-pre-wrap break-words text-sm text-gray-600">{state.message}</p>}
      </div>

      <div className="overflow-hidden rounded-2xl border border-gray-200 bg-white">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b bg-gray-50 p-4">
          <div className="flex items-center gap-2 text-sm font-semibold"><span className={`h-2.5 w-2.5 rounded-full ${show ? "bg-green-500" : "bg-gray-400"}`}/> Cloud preview</div>
          <div className="flex flex-wrap items-center gap-2">
            {show && <a className="btn btn-light text-xs" href={state!.url} target="_blank" rel="noopener noreferrer">Open preview in new tab</a>}
            <div className="flex gap-1 rounded-lg border bg-white p-1">
            <button aria-label="Desktop preview" aria-pressed={!mobile} onClick={() => setMobile(false)} className={`rounded p-2 ${!mobile ? "bg-gray-100" : ""}`}><Monitor size={18}/></button>
            <button aria-label="Mobile preview" aria-pressed={mobile} onClick={() => setMobile(true)} className={`rounded p-2 ${mobile ? "bg-gray-100" : ""}`}><Smartphone size={18}/></button>
            </div>
          </div>
        </div>
        {show ? <div className="flex justify-center bg-gray-100 p-3">
          <iframe title="Generated application preview" src={state!.url}
            sandbox="allow-scripts allow-same-origin allow-forms" referrerPolicy="no-referrer"
            className={`h-[66vh] min-h-[440px] w-full rounded-lg border bg-white ${mobile ? "max-w-[390px]" : ""}`} />
        </div> : <div className="grid min-h-[350px] place-items-center p-8 text-center">
          <div>
            {["queued","starting","stopping"].includes(status) ? <LoaderCircle className="mx-auto mb-4 animate-spin text-gray-500" size={30}/> : <Monitor className="mx-auto mb-4 text-gray-400" size={34}/>}
            <h3 className="font-semibold">{["queued","starting"].includes(status) ? "Preparing your preview" : "Your running app will appear here"}</h3>
            <p className="mt-2 max-w-md text-sm leading-6 text-gray-500">{["queued","starting"].includes(status) ? "Building the frontend and starting the isolated cloud API." : "React + FastAPI preview uses temporary storage. Browser access lasts up to five minutes. Saved source is not changed."}</p>
          </div>
        </div>}
      </div>
      <p className="mt-4 flex items-start gap-2 text-xs leading-5 text-gray-500"><ShieldCheck size={17} className="shrink-0"/> Generated source runs in an isolated temporary Daytona sandbox with bundled dependencies and provider network restrictions. If Daytona shows its warning page, open the preview in a new tab. This is prototype testing, not production deployment.</p>
    </>}
  </>;
}
