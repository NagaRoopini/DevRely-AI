"use client";
import {useState} from "react";
import {useRouter} from "next/navigation";
import {Heading} from "@/components/Blocks";
import {api} from "@/lib/api";
import {Code2} from "lucide-react";
export default function NewProject(){
 const [name,setName]=useState(""),[prompt,setPrompt]=useState(""),[busy,setBusy]=useState(false),[error,setError]=useState("");const router=useRouter();
 async function create(sample=false){setBusy(true);setError("");try{const p=await api(sample?"/api/projects/demo":"/api/projects",{method:"POST",...(sample?{}:{body:JSON.stringify({name,prompt})})});router.push(`/workspace?project=${p.id}`);}catch(e:any){setError(e.message)}finally{setBusy(false)}}
 return <><Heading eyebrow="Workspace" title="Create a project" sub="Save your own project idea, or explore a complete prebuilt example."/><div className="card mb-5 max-w-3xl p-6"><div className="flex items-start gap-3"><Code2 size={24}/><div><h2 className="font-bold">Todo application</h2><p className="mt-2 text-sm text-gray-500">Import eight React and FastAPI source files. Review, edit and export the example without running a model online.</p><button className="btn btn-primary mt-4" disabled={busy} onClick={()=>create(true)}>Import Todo example</button></div></div></div><div className="card max-w-3xl p-6"><label className="mb-2 block text-sm font-semibold">Project name</label><input className="field mb-5" maxLength={160} value={name} onChange={e=>setName(e.target.value)} placeholder="Project name"/><label className="mb-2 block text-sm font-semibold">Description</label><textarea className="field min-h-32" maxLength={3000} value={prompt} onChange={e=>setPrompt(e.target.value)} placeholder="Describe your app idea"/><button className="btn btn-light mt-4" disabled={busy||!name.trim()||!prompt.trim()} onClick={()=>create()}>Create draft</button>{error&&<p role="alert" className="mt-4 text-sm text-red-600">{error}</p>}</div></>;
}
