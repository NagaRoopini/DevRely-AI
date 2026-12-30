"use client";
import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { CheckCircle2, XCircle, Circle, LoaderCircle, FlaskConical, Wrench } from "lucide-react";
import { api } from "@/lib/api";
import { Heading } from "@/components/Blocks";

const label = (s: string) => (s || "not_started").replace(/_/g," ");
function Badge({status}: {status: string}) {
  const color = status === "passed" ? "bg-green-50 text-green-700" : ["failed","error"].includes(status) ? "bg-red-50 text-red-700" : "bg-gray-100 text-gray-600";
  return <span className={`rounded-full px-3 py-1 text-xs font-semibold capitalize ${color}`}>{label(status)}</span>;
}
export default function TestingPage() {
  const id = useSearchParams().get("project");
  const [project,setProject] = useState<any>(null);
  const [run,setRun] = useState<any>(null);
  const [sandbox,setSandbox] = useState<any>(null);
  const [repair,setRepair] = useState<any>(null);
  const [action,setAction] = useState("");
  const [error,setError] = useState("");
  const [network,setNetwork] = useState("");
  useEffect(() => {
    let active = true; let timer: ReturnType<typeof setTimeout>;
    setProject(null); setRun(null); setSandbox(null); setRepair(null); setError(""); setNetwork("");
    if (!id) return;
    async function refresh() {
      try {
        const [p,r,s,f] = await Promise.all([
          api(`/api/projects/${id}`),api(`/api/projects/${id}/run`),
          api(`/api/projects/${id}/sandbox-test`),api(`/api/projects/${id}/runtime-fix`)
        ]);
        if (active) { setProject(p);setRun(r);setSandbox(s);setRepair(f);setNetwork(""); }
      } catch(e) { if(active) setNetwork(e instanceof Error ? e.message : String(e)); }
      finally { if (active) timer=setTimeout(refresh,3000); }
    }
    refresh(); return () => { active=false;clearTimeout(timer); };
  },[id]);
  const workflowRunning = run?.status === "running" || project?.status === "running";
  const testing = ["queued","running"].includes(sandbox?.status);
  const repairing = ["queued","running"].includes(repair?.status) && !repair?.stale;
  const busy = !!action || workflowRunning || testing || repairing;
  const verified = sandbox?.status === "passed" && !sandbox?.stale;
  const repairable = sandbox?.status === "failed" && !sandbox?.stale && sandbox?.report?.results?.some((r:any) => r.status === "failed" && !!r.file);
  async function start(endpoint: string) {
    if(!id || busy) return;
    if(endpoint === "runtime-fix" && !window.confirm("Repair saved code? Existing code is preserved if runtime verification fails.")) return;
    if(endpoint === "test-fix" && !window.confirm("Apply static repairs? Run sandbox tests again afterward.")) return;
    setAction(endpoint);setError("");
    try {
      const data = await api(`/api/projects/${id}/${endpoint}`,{method:"POST"});
      if(endpoint === "sandbox-test") setSandbox(data);
      else if(endpoint === "runtime-fix") setRepair(data);
      else setRun(data);
    } catch(e) { setError(e instanceof Error ? e.message : String(e)); }
    finally { setAction(""); }
  }
  const report = sandbox?.report;
  const staticReport = run?.test || project?.test_report || "";
  return <>
    <Heading eyebrow="DevRely quality engine" title="Testing & reports" sub={project?.name || "Validate saved project code."}/>
    {!id && <Link className="btn btn-light" href="/projects">Select a project</Link>}
    {(error || network) && <div role="alert" className="mb-4 rounded-xl bg-red-50 p-4 text-sm text-red-700">{error || network}</div>}
    {id && !project && !network && <p>Loading project...</p>}
    {project && <>
      <div className="card mb-5 p-5">
        <div className="flex items-center justify-between gap-3"><h2 className="font-semibold">{project.name}</h2><Badge status={run?.status || project.status}/></div>
        <div className="mt-4 flex flex-wrap gap-2">
          <button className="btn btn-primary" disabled={busy || !project.generated_code || sandbox?.worker_online === false} onClick={()=>start("sandbox-test")}><FlaskConical size={15}/>{testing || action==="sandbox-test" ? "Sandbox testing..." : "Run sandbox tests"}</button>
          <button className="btn btn-light" disabled={busy || !repairable || !sandbox?.worker_online} onClick={()=>start("runtime-fix")}><Wrench size={15}/>{repairing || action==="runtime-fix" ? "Repairing and retesting..." : "Fix runtime error"}</button>
          <button className="btn btn-light" disabled={busy || !project.generated_code} onClick={()=>start("test-fix")}>Static Test & Fix</button>
          <Link className="btn btn-light" href={`/preview?project=${id}`}>Live preview</Link>
          <Link className="btn btn-light" href={`/editor?project=${id}`}>Code editor</Link>
          <Link className="btn btn-light" href={`/workspace?project=${id}`}>Workspace</Link>
        </div>
        {sandbox?.worker_online === false && <p className="mt-4 rounded-xl bg-amber-50 p-3 text-sm text-amber-800">Cloud sandbox is not configured. The site owner must configure Daytona credentials and confirm trial-only billing.</p>}
        {busy && <p className="mt-4 flex gap-2 text-sm text-gray-500"><LoaderCircle size={17} className="animate-spin"/> {testing ? "Sandbox job is processing" : repairing ? "AI repair and verification in progress" : "Workflow in progress"}</p>}
      </div>
      <div className="card mb-5 p-5">
        <div className="flex items-center justify-between"><h2 className="font-semibold">Sandbox test results</h2><Badge status={sandbox?.status || "not_started"}/></div>
        {sandbox?.stale && <p className="mt-3 text-sm text-amber-700">These results are for an older saved version.</p>}
        {sandbox?.error && <p className="mt-3 text-sm text-red-600">{sandbox.error}</p>}
        {report && <>
          <div className="mt-5 grid grid-cols-3 gap-3">
            {[["Total",report.total],["Passed",report.passed],["Failed",report.failed]].map(([label,value])=><div key={String(label)} className="rounded-xl bg-gray-50 p-4"><p className="text-xs text-gray-500">{label}</p><p className="mt-1 text-2xl font-bold">{value}</p></div>)}
          </div>
          <p className="mt-4 text-sm text-gray-500">{report.coverage || "Startup and syntax checks"} {report.functional_tests_executed ? "· Functional checks executed" : "· No functional checks recorded"}</p>
          <div className="mt-4 divide-y rounded-xl border">{(report.results || []).map((r:any,i:number)=><details key={i} className="p-3"><summary className="cursor-pointer list-none"><div className="flex gap-2 items-center">{r.status==="passed"?<CheckCircle2 size={18} className="text-green-600"/>:r.status==="failed"?<XCircle size={18} className="text-red-600"/>:<Circle size={18}/>}<span className="flex-1 text-sm font-medium">{label(r.test)} · {r.file}</span><Badge status={r.status}/></div></summary><pre className="mt-3 whitespace-pre-wrap break-words text-xs text-gray-600">{r.message}</pre></details>)}</div>
        </>}
        {verified && <p className="mt-4 text-sm text-green-700">Saved code passed the available sandbox checks. React + FastAPI projects can start a preview.</p>}
      </div>
      {repair && repair.status !== "not_started" && <div className="card mb-5 p-5">
        <div className="flex items-center justify-between"><h2 className="font-semibold">Runtime repair</h2><Badge status={repair.stale ? "previous result" : repair.status}/></div>
        {repair.stale ? <p className="mt-3 text-sm text-gray-500">This repair result relates to an older saved version.</p> : <>
          {repair.attempt && <p className="mt-3 text-sm">Attempt {repair.attempt} of 1</p>}
          {repair.message && <pre className="mt-3 whitespace-pre-wrap break-words text-sm text-gray-600">{repair.message}</pre>}
          {repair.saved && <p className="mt-3 text-sm text-green-700">Corrected source passed the available checks and was saved.</p>}
        </>}
      </div>}
      {run?.status === "failed" && <p className="mb-4 text-sm text-red-600">{run.error}</p>}
      <details className="card p-5" open><summary className="cursor-pointer font-semibold">Static review report</summary><pre className="mt-4 overflow-auto whitespace-pre-wrap break-words rounded-xl bg-gray-950 p-4 text-xs leading-6 text-gray-100">{staticReport || "No static report."}</pre></details>
    </>}
  </>;
}
