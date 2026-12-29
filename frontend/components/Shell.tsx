"use client";
import Link from "next/link";
import {usePathname} from "next/navigation";
import {Activity,Bot,Code2,FolderCode,LayoutDashboard,Settings,Clock3,Plus,LogOut,Menu,X,Monitor,UserRound,ShieldCheck} from "lucide-react";
import {useEffect,useState} from "react";
import {api,token} from "@/lib/api";
const nav=[["Dashboard","/dashboard",LayoutDashboard],["My Projects","/projects",FolderCode],["AI Agents","/agents",Bot],["Workspace","/workspace",Code2],["Live Preview","/preview",Monitor],["Activity","/activity",Activity],["History","/history",Clock3],["Settings","/settings",Settings],["Profile","/profile",UserRound]] as const;
type Profile={name:string;is_admin:boolean};
type Health={api:string;provider_configured:boolean;sandbox_online:boolean;preview_online:boolean};
export function Shell({children,title="Workspace"}:{children:React.ReactNode,title?:string}){
 const path=usePathname();const [open,setOpen]=useState(false),[profile,setProfile]=useState<Profile|null>(null),[health,setHealth]=useState<Health|null>(null),[checked,setChecked]=useState(false);
 useEffect(()=>{
  if(!token()){location.replace("/login/");return;}
  let active=true;
  const loadProfile=()=>api("/api/account/profile").then(p=>{if(active)setProfile(p)}).catch(()=>{if(active)setProfile(null)});
  const loadHealth=()=>api("/api/system/status").then(h=>{if(active){setHealth(h);setChecked(true)}}).catch(()=>{if(active){setHealth(null);setChecked(true)}});
  loadProfile();loadHealth();const timer=setInterval(loadHealth,15000);
  window.addEventListener("codepilot-profile-updated",loadProfile);
  return()=>{active=false;clearInterval(timer);window.removeEventListener("codepilot-profile-updated",loadProfile)};
 },[]);
 const items=profile?.is_admin?[...nav,["Admin","/admin",ShieldCheck] as const]:nav;
 const online=health?.api==="online";
 const state=online?"Public demo online":checked?"Status unavailable":"Checking services";
 return <div className="min-h-screen md:flex">
  {open&&<button aria-label="Close navigation" onClick={()=>setOpen(false)} className="fixed inset-0 z-40 bg-black/20 md:hidden"/>}
  <aside className={`${open?"fixed inset-y-0 left-0 z-50 flex":"hidden"} w-64 shrink-0 flex-col overflow-y-auto border-r border-gray-200 bg-white p-5 md:flex`}>
   <div className="mb-9 flex items-center gap-3"><div className="grid h-10 w-10 place-items-center rounded-xl bg-ink text-white"><Code2 size={22}/></div><div><div className="font-bold tracking-tight">DevRely AI</div><div className="text-xs text-gray-500">Build with intelligence</div></div><button aria-label="Close menu" className="ml-auto md:hidden" onClick={()=>setOpen(false)}><X/></button></div>
   <div className="mb-3 px-2 text-[10px] font-bold uppercase tracking-[.18em] text-gray-400">Workspace</div>
   <nav className="space-y-1">{items.map(([label,href,Icon])=><Link onClick={()=>setOpen(false)} key={href} href={href} className={`flex items-center gap-3 rounded-xl px-3 py-3 text-sm font-medium ${path.replace(/\/$/,"")===href?"bg-gray-100 text-ink":"text-gray-500 hover:bg-gray-50 hover:text-ink"}`}><Icon size={18}/>{label}</Link>)}</nav>
   <div className="mt-auto rounded-2xl bg-gray-50 p-4"><Link href="/settings" className="mb-2 flex items-center gap-2 text-sm font-semibold"><span className={`h-2 w-2 rounded-full ${health?.provider_configured?"bg-mint":"bg-gray-400"}`}/>Public demo</Link><p className="text-xs leading-5 text-gray-500">Live AI generation and sandbox execution are available in the local edition.</p><Link className="btn btn-primary mt-3 w-full" href="/projects/new"><Plus size={15}/> New project</Link></div>
   <button className="mt-4 flex items-center gap-2 px-2 py-2 text-sm text-gray-500" onClick={()=>{localStorage.removeItem("cp_token");location.href="/login/"}}><LogOut size={16}/> Sign out</button>
  </aside>
  <main className="min-w-0 flex-1"><header className="sticky top-0 z-20 flex h-[72px] items-center justify-between border-b border-gray-200 bg-white/90 px-5 backdrop-blur md:px-9"><div className="flex items-center gap-3"><button aria-label="Open menu" className="md:hidden" onClick={()=>setOpen(true)}><Menu/></button><span className="text-sm font-semibold">{title}</span></div><div className="flex items-center gap-3"><Link href="/settings" className={`hidden rounded-full px-3 py-1.5 text-xs font-semibold sm:block ${online?"bg-green-50 text-green-700":"bg-gray-100 text-gray-600"}`}>● {state}</Link><Link href="/profile" aria-label="Your profile" className="grid h-9 w-9 place-items-center rounded-full bg-gray-100 text-sm font-bold">{profile?.name?.trim().charAt(0).toUpperCase()||"U"}</Link></div></header><div className="mx-auto max-w-[1440px] p-5 md:p-9"><div className="mb-5 rounded-xl border border-blue-100 bg-blue-50 px-4 py-3 text-sm text-blue-900">Public demonstration · Projects, saved examples and editing are online. AI generation, testing and live preview run only in the local edition.</div>{children}</div></main>
 </div>
}
