"use client";
import {useSearchParams} from "next/navigation";
import {useEffect,useState} from "react";
import Link from "next/link";
import {Heading} from "@/components/Blocks";
import {api} from "@/lib/api";
export default function Testing(){const id=useSearchParams().get("project");const[p,setP]=useState<any>(null),[error,setError]=useState("");useEffect(()=>{setP(null);if(id)api(`/api/projects/${id}`).then(setP).catch(e=>setError(e.message))},[id]);return <><Heading eyebrow="Quality engine" title="Testing & reports" sub="Public demo — code execution is disabled."/><div className="card p-6"><p className="text-sm text-gray-600">No sandbox or AI repair runs are executed on this public service. Use the local DevRely installation to verify generated applications.</p>{error&&<p role="alert" className="mt-3 text-red-600">{error}</p>}{p&&<><h2 className="mt-5 font-semibold">Saved review notes</h2><pre className="mt-3 whitespace-pre-wrap text-sm text-gray-600">{p.test_report||"No review notes saved."}</pre><Link className="btn btn-light mt-5" href={`/editor?project=${id}`}>Code editor</Link></>}{!id&&<Link className="btn btn-light mt-4" href="/projects">Choose a project</Link>}</div></>}
