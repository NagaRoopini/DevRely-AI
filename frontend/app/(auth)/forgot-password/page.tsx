import Link from "next/link";
import {Code2,ShieldCheck} from "lucide-react";
export default function Forgot(){return <>
  <div className="mb-8 flex items-center gap-3"><div className="grid h-11 w-11 place-items-center rounded-xl bg-ink text-white"><Code2/></div><b>DevRely AI</b></div>
  <h1 className="text-3xl font-bold">Recover your account</h1>
  <p className="mt-3 text-sm leading-6 text-gray-500">Email-based password recovery is not enabled on this local installation. Ask the system operator to reset your password securely.</p>
  <div className="card mt-6 p-5"><ShieldCheck className="mb-3"/><p className="text-sm font-medium">Local installation owner</p><p className="mt-2 text-xs leading-5 text-gray-500">Open PowerShell inside your DevRely project and run:</p><pre className="mt-3 overflow-auto rounded-lg bg-gray-100 p-3 text-xs">docker compose exec backend python -m app.reset_password</pre><p className="mt-3 text-xs leading-5 text-gray-500">Enter the account email and new password when prompted. Existing sessions will be invalidated.</p></div>
  <Link href="/login" className="btn btn-primary mt-6 w-full">Back to sign in</Link>
</>;}
