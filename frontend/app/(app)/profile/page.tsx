"use client";
import {useEffect,useState} from "react";
import {UserRound, Save, ShieldCheck, FolderCode} from "lucide-react";
import {Heading,Stat} from "@/components/Blocks";
import Link from "next/link";
import {api} from "@/lib/api";
import DeleteAccount from "@/components/DeleteAccount";
type Profile={id:number;name:string;email:string;created_at:string;projects:number;is_admin:boolean};
export default function ProfilePage(){
  const [profile,setProfile]=useState<Profile|null>(null),[name,setName]=useState(""),[busy,setBusy]=useState(false),[error,setError]=useState(""),[saved,setSaved]=useState("");
  useEffect(()=>{api("/api/account/profile").then(p=>{setProfile(p);setName(p.name)}).catch(e=>setError(e.message));},[]);
  async function save(e:React.FormEvent){e.preventDefault();setBusy(true);setError("");setSaved("");try{const p=await api("/api/account/profile",{method:"PATCH",body:JSON.stringify({name})});setProfile(p);setName(p.name);setSaved("Profile updated.");window.dispatchEvent(new Event("codepilot-profile-updated"));}catch(e:any){setError(e.message)}finally{setBusy(false)}}
  return <><Heading eyebrow="Account" title="Your profile" sub="Manage your personal account information."/>
    {error&&<p role="alert" className="mb-4 text-sm text-red-600">{error}</p>}{saved&&<p role="status" className="mb-4 text-sm text-green-700">{saved}</p>}
    {!profile&&!error&&<p className="text-sm text-gray-500">Loading profile...</p>}
    {profile&&<div className="grid gap-5 xl:grid-cols-[2fr_1fr]"><form onSubmit={save} className="card space-y-5 p-6">
      <div className="flex items-center gap-4"><span className="grid h-14 w-14 place-items-center rounded-2xl bg-gray-100"><UserRound size={27}/></span><div><h2 className="text-lg font-semibold">{profile.name}</h2><p className="text-sm text-gray-500">{profile.is_admin?"Administrator":"Member"}</p></div></div>
      <label className="block text-sm font-medium">Full name<input className="field mt-2" value={name} onChange={e=>setName(e.target.value)} required maxLength={120}/></label>
      <label className="block text-sm font-medium">Email address<input className="field mt-2 bg-gray-50" value={profile.email} readOnly/></label>
      <p className="text-xs text-gray-500">Email is fixed to your account. Your account ID is {profile.id}.</p>
      <button className="btn btn-primary" disabled={busy||!name.trim()||name.trim()===profile.name}><Save size={15}/>{busy?"Saving...":"Save profile"}</button>
    </form><div className="space-y-4"><Stat label="Projects" value={String(profile.projects)} detail="Saved in your account" icon={FolderCode}/><div className="card p-5"><ShieldCheck className="mb-3"/><h3 className="font-semibold">Account details</h3><p className="mt-2 text-sm text-gray-500">Joined {new Date(profile.created_at).toLocaleDateString()}</p><Link className="btn btn-light mt-4 w-full" href="/settings">Security settings</Link></div></div></div>}
    {profile&&<DeleteAccount isAdmin={profile.is_admin}/>}
  </>;
}
