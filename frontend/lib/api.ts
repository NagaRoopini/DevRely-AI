const API = "";
export function token(){ if(typeof window==="undefined") return ""; return localStorage.getItem("cp_token") || ""; }
export async function api(path:string, init:RequestInit={}) {
  const headers = new Headers(init.headers || {});
  headers.set("Content-Type","application/json");
  if(token()) headers.set("Authorization",`Bearer ${token()}`);
  const res = await fetch(`${API}${path}`,{...init,headers});
  const data = await res.json().catch(()=>({}));
  if(!res.ok) {
    const message = typeof data.detail === "string" ? data.detail : Array.isArray(data.detail) ? data.detail.map((d:any)=>d.msg || "Invalid input").join("; ") : "Request failed";
    throw new Error(message);
  }
  return data;
}
