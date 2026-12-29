"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Activity, ArrowUpRight, CheckCircle2, ChevronLeft, ChevronRight, Clock3, Code2, FileCode, FolderCode, History, LoaderCircle, Monitor, RefreshCw, Search, ShieldCheck, XCircle, Wrench } from "lucide-react";
import { Heading, Stat } from "@/components/Blocks";
import { api } from "@/lib/api";

type Mode = "activity" | "history";
type Entry = {
  id: string;
  project_id: number;
  project_name: string;
  project_available: boolean;
  kind: string;
  label: string;
  title?: string;
  status: string;
  detail: string;
  created_at?: number;
  started_at?: number;
  finished_at?: number | null;
  progress?: {
    steps_completed?: number;
    total_steps?: number;
    files_completed?: number;
    total_files?: number;
    total?: number;
    passed?: number;
    failed?: number;
    files_with_issues?: number;
    stages?: {id: string; label: string; status: string}[];
  };
};
type PageData = {
  items: Entry[];
  total: number;
  stats?: {last_24h: number; active: number; failures: number};
  prior_projects?: {id: number; name: string; status: string}[];
};
const PAGE_SIZE = 25;
const kinds = [
  ["all","All categories"], ["generation","AI workflows"], ["sandbox","Sandbox tests"],
  ["static_repair","Static test & fix"], ["runtime_repair","Runtime repair"],
  ["preview","Live preview"], ["project","Project events"],
];
const statuses = [
  ["all","All statuses"],["running","Running"],["queued","Queued"],["starting","Starting"],
  ["ready","Ready"],["completed","Completed"],["passed","Passed"],["failed","Failed"],
  ["error","Error"],["interrupted","Interrupted"],["stopping","Stopping"],
  ["stopped","Stopped"],["expired","Expired"],["no_tests","No tests"],
];
const success = ["completed","passed","ready"];
const failed = ["failed","error","interrupted"];
const pending = ["running","queued","starting","stopping"];

function Badge({ status }: {status:string}) {
  const colors = success.includes(status) ? "bg-emerald-50 text-emerald-700" :
    failed.includes(status) ? "bg-red-50 text-red-700" :
    pending.includes(status) ? "bg-blue-50 text-blue-700" : "bg-gray-100 text-gray-600";
  return <span className={"inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold " + colors}>
    {success.includes(status) ? <CheckCircle2 size={12}/> : failed.includes(status) ? <XCircle size={12}/> : pending.includes(status) ? <LoaderCircle size={12} className="animate-spin"/> : <Clock3 size={12}/>}
    {status.replace(/_/g," ")}
  </span>;
}
function EntryIcon({kind}:{kind:string}) {
  const Icon=kind==="generation"?Code2:kind==="sandbox"?ShieldCheck:kind==="preview"?Monitor:kind.includes("repair")?Wrench:FolderCode;
  return <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-gray-100 text-gray-700"><Icon size={18}/></span>;
}
function dateLabel(seconds:number|undefined) {
  return typeof seconds==="number" ? new Date(seconds*1000).toLocaleString(undefined,{dateStyle:"medium",timeStyle:"short"}) : "—";
}
function duration(start:number|undefined,end:number|null|undefined) {
  if(typeof start!=="number")return "—";
  const s=Math.max(0,Math.floor((end??Date.now()/1000)-start));
  return s>=3600?Math.floor(s/3600)+"h "+Math.floor(s%3600/60)+"m":s>=60?Math.floor(s/60)+"m "+s%60+"s":s+"s";
}
function projectLink(entry:Entry) {
  const path=entry.kind==="sandbox"||entry.kind.includes("repair")?"/testing":entry.kind==="preview"?"/preview":"/workspace";
  return path+"?project="+entry.project_id;
}
function ProjectLink({entry}:{entry:Entry}) {
  return entry.project_available?<Link href={projectLink(entry)} className="inline-flex items-center gap-1 font-medium text-gray-700 hover:text-black hover:underline">{entry.project_name}<ArrowUpRight size={13}/></Link>:<span>{entry.project_name} <span className="text-xs text-gray-400">(deleted)</span></span>;
}
function ProgressDetails({entry}:{entry:Entry}) {
  const p=entry.progress||{};
  if(!p.total_steps&&!p.total_files&&p.total===undefined&&p.files_with_issues===undefined&&!p.stages?.length)return null;
  return <details className="mt-3 rounded-xl border border-gray-200 px-3 py-2">
    <summary className="cursor-pointer text-xs font-semibold text-gray-700">Run details</summary>
    <div className="mt-3 flex flex-wrap gap-3 text-xs text-gray-600">
      {typeof p.total_steps==="number"&&<span className="rounded-lg bg-gray-100 px-2 py-1">{p.steps_completed}/{p.total_steps} stages processed</span>}
      {typeof p.total_files==="number"&&<span className="rounded-lg bg-gray-100 px-2 py-1">{p.files_completed}/{p.total_files} files saved</span>}
      {typeof p.total==="number"&&<span className="rounded-lg bg-gray-100 px-2 py-1">{p.passed}/{p.total} checks passed · {p.failed} failed</span>}
      {typeof p.files_with_issues==="number"&&<span className="rounded-lg bg-gray-100 px-2 py-1">{p.files_with_issues} files with detected issues</span>}
    </div>
    {!!p.stages?.length&&<ul className="mt-3 space-y-2">{p.stages.map(s=><li key={s.id} className="flex items-center justify-between gap-2 text-xs"><span>{s.label}</span><Badge status={s.status}/></li>)}</ul>}
  </details>;
}

export default function ActivityHistory({mode}:{mode:Mode}) {
  const isHistory=mode==="history";
  const [data,setData]=useState<PageData|null>(null);
  const [kind,setKind]=useState("all");
  const [status,setStatus]=useState("all");
  const [query,setQuery]=useState("");
  const [offset,setOffset]=useState(0);
  const [loading,setLoading]=useState(true);
  const [error,setError]=useState("");
  const [refresh,setRefresh]=useState(0);
  const [lastUpdated,setLastUpdated]=useState<number|null>(null);
  useEffect(()=>{
    let active=true;
    let timer:ReturnType<typeof setTimeout>;
    const params=new URLSearchParams({kind,q:query,offset:String(offset),limit:String(PAGE_SIZE)});
    if(isHistory)params.set("status",status);
    setLoading(true);
    setError("");
    async function load(){
      try{
        const response=await api("/api/"+mode+"?"+params.toString());
        if(active){
          setData(response);
          setLastUpdated(Date.now()/1000);
          setError("");
        }
      }catch(e){
        if(active)setError(e instanceof Error?e.message:String(e));
      }finally{
        if(active){setLoading(false);timer=setTimeout(load,5000);}
      }
    }
    timer=setTimeout(load,query?250:0);
    return()=>{active=false;clearTimeout(timer);};
  },[mode,kind,status,query,offset,refresh,isHistory]);

  const items=data?.items||[];
  return <>
    <Heading eyebrow="Workspace" title={isHistory?"Workflow history":"Activity"}
      sub={isHistory?"Review real operations across your projects, including tests, repairs and previews.":"Follow actual project changes and workflow events as they happen."}
      action={<button className="btn btn-light" onClick={()=>setRefresh(x=>x+1)} disabled={loading}><RefreshCw size={16} className={loading?"animate-spin":""}/> Refresh</button>}/>
    {!isHistory&&data?.stats&&<div className="mb-6 grid gap-4 sm:grid-cols-3">
      <Stat label="Events in last 24 hours" value={String(data.stats.last_24h)} detail="Recorded workspace actions" icon={Activity}/>
      <Stat label="Active operations" value={String(data.stats.active)} detail="Including running previews" icon={LoaderCircle}/>
      <Stat label="Failures in last 24 hours" value={String(data.stats.failures)} detail="Failed, errored or interrupted" icon={XCircle}/>
    </div>}
    <section className="card overflow-hidden">
      <div className="border-b p-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="flex items-center gap-2 font-semibold">{isHistory?<History size={18}/>:<Activity size={18}/>} {isHistory?"Recorded operations":"Recent activity"}</h2>
          {lastUpdated&&<span className="flex items-center gap-1.5 text-xs text-gray-500"><span className={"h-2 w-2 rounded-full "+(error?"bg-amber-500":"bg-green-500")}/>{error?"Updates unavailable":"Auto-refresh every 5 seconds"}</span>}
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <div className="flex min-w-[190px] flex-1 items-center gap-2 rounded-xl border border-gray-200 bg-white px-3"><Search size={16} className="text-gray-400"/><input aria-label="Search by project name or detail" value={query} onChange={e=>{setQuery(e.target.value);setOffset(0);}} className="w-full bg-transparent py-2.5 text-sm outline-none" placeholder="Search project or activity..." maxLength={120}/></div>
          <select aria-label="Filter category" className="rounded-xl border border-gray-200 bg-white px-3 py-2.5 text-sm" value={kind} onChange={e=>{setKind(e.target.value);setOffset(0);}}>{kinds.filter(k=>!isHistory||k[0]!=="project").map(k=><option key={k[0]} value={k[0]}>{k[1]}</option>)}</select>
          {isHistory&&<select aria-label="Filter status" className="rounded-xl border border-gray-200 bg-white px-3 py-2.5 text-sm" value={status} onChange={e=>{setStatus(e.target.value);setOffset(0);}}>{statuses.map(s=><option key={s[0]} value={s[0]}>{s[1]}</option>)}</select>}
        </div>
      </div>
      {error&&<p role="alert" className="mx-5 my-4 rounded-lg bg-red-50 p-3 text-sm text-red-700">{error}</p>}
      {loading&&!data?<p className="flex items-center gap-2 p-6 text-sm text-gray-500"><LoaderCircle size={16} className="animate-spin"/> Loading {mode}...</p>:items.length===0?<div className="p-10 text-center">
        <div className="mx-auto mb-3 grid h-12 w-12 place-items-center rounded-xl bg-gray-100 text-gray-600">{isHistory?<History size={23}/>:<Activity size={23}/>}</div>
        <h3 className="font-semibold">{query||kind!=="all"||status!=="all"?"No matching results":"No recorded "+(isHistory?"operations":"activity")+" yet"}</h3>
        <p className="mt-2 text-sm text-gray-500">New operations after the history update appear here. Older runs were not recorded.</p>
        <Link className="btn btn-light mt-4 inline-flex" href="/projects">Open My Projects</Link>
      </div>:<div className="divide-y divide-gray-100">
        {items.map(e=><article key={e.id} className="flex gap-3 p-4 sm:p-5">
          <EntryIcon kind={e.kind}/>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <h3 className="break-words font-semibold text-sm">{isHistory?e.label:e.title}</h3>
                <p className="mt-1 break-words text-xs text-gray-500"><ProjectLink entry={e}/></p>
              </div>
              <Badge status={e.status}/>
            </div>
            {e.detail&&<p className="mt-2 break-words text-sm text-gray-600">{e.detail}</p>}
            <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-gray-400">
              <span>{dateLabel(isHistory?e.started_at:e.created_at)}</span>
              {isHistory&&<span className="inline-flex items-center gap-1"><Clock3 size={12}/> {duration(e.started_at,e.finished_at)}{e.finished_at==null?" elapsed":""}</span>}
            </div>
            {isHistory&&<ProgressDetails entry={e}/>}
          </div>
        </article>)}
      </div>}
      {data&&data.total>0&&<div className="flex flex-wrap items-center justify-between gap-2 border-t px-5 py-3 text-xs text-gray-500">
        <span>{Math.min(offset+1,data.total)}–{Math.min(offset+items.length,data.total)} of {data.total}</span>
        <div className="flex gap-2"><button className="btn btn-light" disabled={offset===0||loading} onClick={()=>setOffset(v=>Math.max(0,v-PAGE_SIZE))}><ChevronLeft size={15}/> Previous</button><button className="btn btn-light" disabled={offset+PAGE_SIZE>=data.total||loading} onClick={()=>setOffset(v=>v+PAGE_SIZE)}>Next <ChevronRight size={15}/></button></div>
      </div>}
    </section>
    {isHistory&&offset===0&&kind==="all"&&status==="all"&&!query&&!!data?.prior_projects?.length&&<section className="card mt-6 p-5">
      <h2 className="font-semibold">Existing projects</h2>
      <p className="mt-1 text-sm text-gray-500">These projects predate operation tracking. Their current saved status is shown, not a reconstructed run history.</p>
      <div className="mt-4 divide-y">{data.prior_projects.map(p=><div key={p.id} className="flex items-center justify-between gap-3 py-3"><Link className="flex items-center gap-2 break-words text-sm font-medium hover:underline" href={"/workspace?project="+p.id}><FileCode size={16}/>{p.name}<ArrowUpRight size={13}/></Link><Badge status={p.status}/></div>)}</div>
    </section>}
  </>;
}
