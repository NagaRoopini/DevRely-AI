"use client";
import {useCallback, useEffect, useState} from "react";
import Link from "next/link";
import {Activity, Bot, CheckCircle2, Clock3, RefreshCw, AlertCircle} from "lucide-react";
import {Heading, Stat} from "@/components/Blocks";
import {api} from "@/lib/api";

type Agent = {id:string;label:string;description:string;running:number;returned:number;failed:number;interrupted:number;avg_seconds:number|null};
type Call = {id:string;project_id:number;role:string;model:string;status:string;started_at:number;finished_at:number|null};
type Metrics = {agents:Agent[];recent:Call[];model:string;provider_configured:boolean};
function duration(seconds:number|null){return seconds===null?"—":seconds<60?`${seconds.toFixed(1)}s`:`${Math.floor(seconds/60)}m ${Math.round(seconds%60)}s`;}
export default function Agents(){
  const [data,setData]=useState<Metrics|null>(null);
  const [error,setError]=useState("");
  const load=useCallback(async()=>{try{setData(await api("/api/agents/metrics"));setError("");}catch(e:any){setError(e.message);}},[]);
  useEffect(()=>{load();const timer=setInterval(load,5000);return()=>clearInterval(timer);},[load]);
  const agents=data?.agents||[];
  const total=(field:"running"|"returned"|"failed"|"interrupted")=>agents.reduce((n,a)=>n+a[field],0);
  return <>
    <Heading eyebrow="Workspace" title="AI agents" sub="Monitor real model calls, execution durations and outcomes across your projects." action={<button className="btn btn-light" onClick={load}><RefreshCw size={15}/>Refresh</button>}/>
    {error&&<div role="alert" className="card mb-4 p-4 text-sm text-red-700">{error}</div>}
    {!data&&!error&&<p className="text-sm text-gray-500">Loading agent metrics...</p>}
    {data&&<>
      <div className="card mb-5 flex flex-wrap items-center justify-between gap-3 p-5">
        <div className="flex items-center gap-3"><div className="grid h-11 w-11 place-items-center rounded-xl bg-gray-100"><Bot/></div><div><p className="font-semibold break-all">{data.model}</p><p className="text-xs text-gray-500">{data.provider_configured?"AI provider configured":"Provider not configured"} · Auto-refresh every 5 seconds</p></div></div>
        <Link href="/settings" className="btn btn-light">Model settings</Link>
      </div>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Active model calls" value={String(total("running"))} detail="Currently running" icon={Activity}/>
        <Stat label="Responses returned" value={String(total("returned"))} detail="Model call returned a response" icon={CheckCircle2}/>
        <Stat label="Failed calls" value={String(total("failed"))} detail="Calls that raised an error" icon={AlertCircle}/>
        <Stat label="Interrupted" value={String(total("interrupted"))} detail="Backend restarted mid-call" icon={Clock3}/>
      </div>
      <h2 className="mb-4 mt-8 text-lg font-semibold">Agent performance</h2>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{agents.map(a=><article key={a.id} className="card p-5">
        <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold">{a.label}</h3><span className={`rounded-full px-3 py-1 text-xs font-semibold ${a.running?"bg-blue-50 text-blue-700":"bg-gray-100 text-gray-600"}`}>{a.running?`${a.running} running`:"Idle"}</span></div>
        <p className="mt-2 min-h-[40px] text-xs leading-5 text-gray-500">{a.description}</p>
        <div className="mt-4 grid grid-cols-3 gap-2 border-t pt-4 text-sm"><div><div className="font-bold">{a.returned}</div><span className="text-xs text-gray-500">Returned</span></div><div><div className="font-bold">{a.failed}</div><span className="text-xs text-gray-500">Failed</span></div><div><div className="font-bold">{duration(a.avg_seconds)}</div><span className="text-xs text-gray-500">Avg time</span></div></div>
      </article>)}</div>
      <p className="mt-3 text-xs leading-5 text-gray-500">Counts reflect AI calls (including retries), not completed projects or passed tests. Template selection and deterministic repairs may require no model call. Metrics start with this release.</p>
      <section className="card mt-8 overflow-hidden">
        <div className="border-b p-5"><h2 className="font-semibold">Recent model calls</h2><p className="mt-1 text-xs text-gray-500">Latest 30 calls in your account</p></div>
        {data.recent.length===0?<p className="p-8 text-center text-sm text-gray-500">No model calls recorded yet. Run a new workflow to start collecting metrics.</p>:<div className="overflow-auto"><table className="w-full text-left text-sm"><thead className="bg-gray-50 text-xs text-gray-500"><tr>{["Agent","Project","Model","Status","Duration","Started"].map(h=><th key={h} className="p-4 font-medium">{h}</th>)}</tr></thead><tbody>{data.recent.map(c=><tr key={c.id} className="border-t"><td className="p-4 font-medium">{c.role}</td><td className="p-4">#{c.project_id}</td><td className="p-4">{c.model}</td><td className="p-4">{c.status}</td><td className="whitespace-nowrap p-4">{duration(c.finished_at===null?null:Math.max(0,c.finished_at-c.started_at))}</td><td className="whitespace-nowrap p-4">{new Date(c.started_at*1000).toLocaleString()}</td></tr>)}</tbody></table></div>}
      </section>
    </>}
  </>;
}
