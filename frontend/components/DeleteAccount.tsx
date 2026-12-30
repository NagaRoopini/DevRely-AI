"use client";

import { useState, type FormEvent } from "react";
import { Trash2 } from "lucide-react";
import Link from "next/link";
import { api } from "@/lib/api";

export default function DeleteAccount({ isAdmin }: { isAdmin: boolean }) {
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function remove(e: FormEvent) {
    e.preventDefault();
    if (busy || confirmation !== "DELETE") return;
    setBusy(true);
    setError("");
    try {
      await api("/api/auth/delete-account", {
        method: "POST",
        body: JSON.stringify({ current_password: password, confirmation }),
      });
      setPassword("");
      localStorage.removeItem("cp_token");
      window.location.replace("/login/");
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Unable to delete account.");
    } finally {
      setBusy(false);
    }
  }

  function cancel() {
    setOpen(false);
    setPassword("");
    setConfirmation("");
    setError("");
  }

  return <section id="delete-account" className="card mt-5 border-red-200 p-6">
    <h2 className="font-semibold text-red-700">Delete account</h2>
    <p className="mt-2 max-w-2xl text-sm leading-6 text-gray-600">
      Permanently delete your account, all saved projects, generated files, settings and activity history.
      Download any project ZIPs you want to keep before deleting your account.
    </p>
    {isAdmin ? <p className="mt-4 text-sm text-gray-500">Administrator accounts are protected from self-deletion.</p> :
      !open ? <button type="button" className="btn mt-4 bg-red-50 text-red-700 hover:bg-red-100" onClick={() => setOpen(true)}>
        <Trash2 size={16}/> Delete my account
      </button> :
      <form onSubmit={remove} className="mt-5 max-w-md space-y-4 border-t border-red-100 pt-5">
        <p className="text-sm font-medium text-red-700">This action cannot be undone.</p>
        <label className="block text-sm font-medium">Current password
          <input type="password" autoComplete="current-password" required maxLength={72}
            className="field mt-2" value={password} onChange={e => setPassword(e.target.value)}/>
        </label>
        <p className="text-xs text-gray-500">Forgot your password? <Link href="/forgot-password/" className="underline">Reset it first.</Link></p>
        <label className="block text-sm font-medium">Type DELETE to confirm
          <input type="text" autoComplete="off" maxLength={6} required className="field mt-2"
            value={confirmation} onChange={e => setConfirmation(e.target.value)} placeholder="DELETE"/>
        </label>
        {error && <p role="alert" className="rounded-xl bg-red-50 p-3 text-sm text-red-700">{error}</p>}
        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn btn-light" onClick={cancel} disabled={busy}>Cancel</button>
          <button className="btn bg-red-700 text-white hover:bg-red-800" type="submit"
            disabled={busy || !password || confirmation !== "DELETE"}>
            {busy ? "Deleting account..." : "Permanently delete account"}
          </button>
        </div>
      </form>}
  </section>;
}
