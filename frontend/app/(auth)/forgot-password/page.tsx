import Link from "next/link";
import {Code2} from "lucide-react";
export default function Forgot(){return <>
  <div className="mb-8 flex items-center gap-3"><div className="grid h-11 w-11 place-items-center rounded-xl bg-ink text-white"><Code2/></div><b>DevRely AI</b></div>
  <h1 className="text-3xl font-bold">Recover your account</h1>
  <p className="mt-3 text-sm leading-6 text-gray-500">Email-based recovery is not configured. Contact the site owner if you need an account reset. Do not share passwords.</p>
  <Link href="/login" className="btn btn-primary mt-6 w-full">Back to sign in</Link>
</>;}
