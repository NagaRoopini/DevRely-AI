"use client";
import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { Play, LoaderCircle, CheckCircle2, AlertCircle, Circle, MinusCircle, XCircle, Clock3, FileCode, ListChecks } from "lucide-react";
import { Heading } from "@/components/Blocks";
import { api } from "@/lib/api";

type Step = { id: string; label: string; status: string; detail: string; started_at: number | null; finished_at: number | null };
type FileState = { path: string; status: string };
type Progress = {
  status: string; started_at: number; finished_at: number | null; detail: string;
  stage: string | null; steps_completed: number; total_steps: number;
  files: FileState[]; files_completed: number; total_files: number;
  active_file: string | null; attempt: number | null; stages: Step[];
};

const labels: Record<string, string> = {
  queued: "Waiting", running: "In progress", completed: "Complete", warning: "Review needed",
  skipped: "Skipped", failed: "Failed",
};

function StatusIcon({ status }: { status: string }) {
  if (status === "running") return <LoaderCircle size={18} className="animate-spin text-blue-600 shrink-0"/>;
  if (status === "completed") return <CheckCircle2 size={18} className="text-green-600 shrink-0"/>;
  if (status === "warning") return <AlertCircle size={18} className="text-amber-600 shrink-0"/>;
  if (status === "failed") return <XCircle size={18} className="text-red-600 shrink-0"/>;
  if (status === "skipped") return <MinusCircle size={18} className="text-gray-400 shrink-0"/>;
  return <Circle size={18} className="text-gray-300 shrink-0"/>;
}
function formatTime(seconds: number) {
  const s = Math.max(0, Math.floor(seconds));
  return s >= 3600 ? `${Math.floor(s/3600)}h ${Math.floor((s%3600)/60)}m` : s >= 60 ? `${Math.floor(s/60)}m ${s%60}s` : `${s}s`;
}
function WorkflowProgress({ value }: { value: Progress }) {
  const [now,setNow] = useState(Date.now()/1000);
  useEffect(()=>{
    setNow(Date.now()/1000);
    if(value.finished_at || value.status !== "running") return;
    const timer = window.setInterval(()=>setNow(Date.now()/1000),1000);
    return ()=>window.clearInterval(timer);
  },[value.started_at,value.finished_at,value.status]);
  const current = value.stages.find(s=>s.id===value.stage);
  const end = value.finished_at || now;
  return <section className="card mb-5 overflow-hidden">
    <div className="border-b px-5 py-5 sm:px-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2"><ListChecks size={20}/><h2 className="font-semibold">Live workflow progress</h2></div>
          <p aria-live="polite" className="mt-2 break-words text-sm text-gray-600">{value.detail}</p>
        </div>
        <span className="flex shrink-0 items-center gap-2 rounded-lg bg-gray-100 px-3 py-2 text-xs font-medium text-gray-700"><Clock3 size={15}/> {formatTime(end-value.started_at)} elapsed</span>
      </div>
      <div className="mt-5 flex justify-between gap-2 text-xs text-gray-600"><span>Stages processed</span><span className="font-semibold">{value.steps_completed} / {value.total_steps}</span></div>
      <div className="mt-2 flex gap-1" role="progressbar" aria-label="Workflow stages processed" aria-valuemin={0} aria-valuemax={value.total_steps} aria-valuenow={value.steps_completed}>
        {value.stages.map(s=><span key={s.id} title={s.label} className={`h-2 flex-1 rounded-full ${s.status==="completed"?"bg-green-500":s.status==="running"?"bg-blue-500 animate-pulse":s.status==="failed"?"bg-red-400":s.status==="warning"?"bg-amber-400":s.status==="skipped"?"bg-gray-400":"bg-gray-200"}`}/>)}
      </div>
      {current && <p className="mt-3 text-xs text-gray-500">{current.label} running for {formatTime(now-(current.started_at||now))}{value.attempt ? ` · Attempt ${value.attempt}` : ""}. Cloud provider quotas may pause individual requests.</p>}
    </div>
    <div className="grid divide-y lg:grid-cols-[1fr_1fr] lg:divide-x lg:divide-y-0">
      <div className="p-5 sm:p-6">
        <h3 className="mb-3 text-sm font-semibold">Agent stages</h3>
        <ol className="space-y-3">
          {value.stages.map(step=><li key={step.id} className={`flex items-start gap-3 rounded-lg p-2 ${step.status==="running"?"bg-blue-50":""}`}>
            <div className="mt-0.5"><StatusIcon status={step.status}/></div>
            <div className="min-w-0 flex-1">
              <div className="flex items-center justify-between gap-3">
                <span className="text-sm font-medium">{step.label}</span>
                <span className={`text-xs ${step.status==="warning"?"text-amber-700":step.status==="failed"?"text-red-600":step.status==="running"?"text-blue-700":"text-gray-500"}`}>{labels[step.status]||step.status}</span>
              </div>
              {step.detail && <p className="mt-1 break-words text-xs leading-5 text-gray-500">{step.detail}</p>}
            </div>
          </li>)}
        </ol>
      </div>
      <div className="p-5 sm:p-6">
        <div className="mb-3 flex items-center justify-between gap-2"><h3 className="flex items-center gap-2 text-sm font-semibold"><FileCode size={17}/> Project files</h3>
          {value.total_files>0 && <span className="text-xs text-gray-500">{value.files_completed}/{value.total_files} generated</span>}
        </div>
        {value.total_files>0 ? <>
          <div className="mb-4 h-1.5 rounded-full bg-gray-100"><div className="h-full rounded-full bg-green-500 transition-all" style={{width:`${100*value.files_completed/value.total_files}%`}}/></div>
          <ul className="space-y-1">
            {value.files.map(f=><li key={f.path} className={`flex items-center gap-2 rounded-lg px-2 py-2 ${f.status==="running"?"bg-blue-50":""}`}><StatusIcon status={f.status}/><span className="min-w-0 break-all font-mono text-xs text-gray-700">{f.path}</span></li>)}
          </ul>
        </> : <p className="rounded-xl bg-gray-50 p-4 text-sm text-gray-500">File names will appear when the architecture stage has finished.</p>}
      </div>
    </div>
    <div className="border-t px-5 py-3 text-xs text-gray-500">Progress counts completed, skipped and warning stages; it is not a time estimate. Static AI review does not execute application tests.</div>
  </section>;
}

export default function Workspace(){
  const id=useSearchParams().get("project");
  const [project,setProject]=useState<any>(null);
  const [run,setRun]=useState<any>(null);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [network,setNetwork]=useState("");
  useEffect(()=>{
    setProject(null);setRun(null);setError("");setNetwork("");
    if(!id)return;
    let active=true;let timer:ReturnType<typeof setTimeout>;
    async function poll(){
      try {
        const [p,r]=await Promise.all([api(`/api/projects/${id}`),api(`/api/projects/${id}/run`)]);
        if(active){setProject(p);setRun(r);setNetwork("");}
      } catch(e){if(active)setNetwork(e instanceof Error?e.message:String(e));}
      finally{if(active)timer=setTimeout(poll,2500);}
    }
    poll();return()=>{active=false;clearTimeout(timer);};
  },[id]);
  async function start(){
    if(!id||busy)return;
    if(project?.generated_code && !window.confirm("Generate a new version? This will replace the saved generated source."))return;
    setBusy(true);setError("");
    try {setRun(await api(`/api/projects/${id}/run`,{method:"POST"}));}
    catch(e){setError(e instanceof Error?e.message:String(e));}
    finally{setBusy(false);}
  }
  const running=busy||run?.status==="running"||project?.status==="running";
  const progress: Progress | undefined=run?.progress;
  return <>
    <Heading eyebrow="AI workspace" title={project?.name||"Agent workspace"} sub={project?.prompt||"Select a project to view its agent workflow."}
      action={<button onClick={start} disabled={!id||running||!project} className="btn btn-primary"><Play size={15}/> {running?"Running...":"Run AI workflow"}</button>}/>
    {!id&&<Link className="btn btn-light mb-4" href="/projects">Select a project</Link>}
    {(error||network)&&<p role="alert" className="mb-4 text-sm text-red-600">{error||network}</p>}
    {progress && <WorkflowProgress value={progress}/>}
    <div className="card p-6">
      <div className="flex items-center justify-between"><h2 className="font-semibold">Workflow activity</h2><span className="rounded-full bg-gray-100 px-3 py-1 text-xs">{running?"running":run?.status||project?.status||"Not started"}</span></div>
      {running?<div className="mt-5 flex items-center gap-3 text-sm text-gray-500"><LoaderCircle className="animate-spin" size={19}/> {progress?"Updates appear automatically.":run?.stage||"Preparing workflow..."}</div>
      :run?.status==="failed"?<p className="mt-5 break-words text-sm text-red-600">{run.error}</p>
      :run?.status==="completed"?<div className="mt-5 space-y-4"><p className="text-sm text-green-700">Code generation completed. Review and test the saved output.</p>
        <Output title="Planner output" value={run.plan}/><Output title="Coder output" value={run.code}/><Output title="Tester report" value={run.test}/><Output title="Fixer notes" value={run.fix}/>
      </div>:<p className="mt-5 text-sm text-gray-500">Run the workflow to generate your project.</p>}
      {!progress && run?.status==="completed" && <p className="mt-4 text-xs text-gray-500">Live timing is available for new workflows started after this update.</p>}
      {project?.generated_code && <div className="mt-5 flex flex-wrap gap-2">
        <Link className="btn btn-light" href={`/editor?project=${id}`}>Open code editor</Link>
        <Link className="btn btn-light" href={`/testing?project=${id}`}>Testing & reports</Link>
        <Link className="btn btn-primary" href={`/preview?project=${id}`}>Live preview</Link>
      </div>}
    </div>
  </>;
}
function Output({title,value}:{title:string,value:string}){
  return <details className="rounded-xl border border-gray-200 p-4"><summary className="cursor-pointer text-sm font-semibold">{title}</summary><pre className="mt-4 max-h-96 overflow-auto whitespace-pre-wrap text-xs leading-6 text-gray-600">{value||"No output available."}</pre></details>;
}
