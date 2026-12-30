"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { Code2, Mail, CheckCircle2 } from "lucide-react";
import { api } from "@/lib/api";

export default function Forgot() {
  const [email, setEmail] = useState("");
  const [challenge, setChallenge] = useState("");
  const [otp, setOtp] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [resendAt, setResendAt] = useState(0);
  const [remaining, setRemaining] = useState(0);
  const [done, setDone] = useState(false);

  useEffect(() => {
    const tick = () => setRemaining(Math.max(0, Math.ceil((resendAt - Date.now()) / 1000)));
    tick();
    if (!resendAt) return;
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, [resendAt]);

  async function sendCode(e?: FormEvent) {
    e?.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const data = await api("/api/auth/forgot-password", {
        method: "POST", body: JSON.stringify({ email: email.trim() }),
      });
      setChallenge(data.challenge_id);
      setOtp("");
      setResendAt(Date.now() + (data.resend_after || 60) * 1000);
      setMessage(data.message);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Unable to send OTP.");
    } finally {
      setBusy(false);
    }
  }

  async function reset(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setError("");
    if (password !== confirm) {
      setError("Passwords do not match.");
      return;
    }
    if (new TextEncoder().encode(password).length > 72) {
      setError("Password must be at most 72 UTF-8 bytes.");
      return;
    }
    setBusy(true);
    setMessage("");
    try {
      await api("/api/auth/reset-password", {
        method: "POST",
        body: JSON.stringify({ email: email.trim(), challenge_id: challenge, otp, new_password: password }),
      });
      localStorage.removeItem("cp_token");
      setOtp("");
      setPassword("");
      setConfirm("");
      setChallenge("");
      setDone(true);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Unable to reset password.");
    } finally {
      setBusy(false);
    }
  }

  function changeEmail() {
    setChallenge("");
    setOtp("");
    setPassword("");
    setConfirm("");
    setMessage("");
    setError("");
    setResendAt(0);
  }

  return <>
    <div className="mb-8 flex items-center gap-3">
      <div className="grid h-11 w-11 place-items-center rounded-xl bg-ink text-white"><Code2 /></div>
      <b>DevRely AI</b>
    </div>
    {done ? <>
      <CheckCircle2 className="mb-4 text-green-600" size={40} />
      <h1 className="text-3xl font-bold">Password reset successful</h1>
      <p className="mt-3 text-sm leading-6 text-gray-500">Your password has been updated. Sign in with your new password.</p>
      <Link href="/login" className="btn btn-primary mt-6 w-full">Sign in</Link>
    </> : <>
      <h1 className="text-3xl font-bold">{challenge ? "Reset your password" : "Forgot password?"}</h1>
      <p className="mt-3 text-sm leading-6 text-gray-500">
        {challenge ? <>Enter the 6-digit OTP sent to <b className="break-all text-ink">{email.trim()}</b>. It expires in 10 minutes.</>
          : "Enter your registered email address to receive a password reset OTP."}
      </p>
      {!challenge ? (
        <form onSubmit={sendCode} className="mt-8 space-y-4">
          <label className="block text-sm font-medium">Email address
            <input type="email" className="field mt-2" required maxLength={255} autoComplete="email"
              value={email} onChange={e => setEmail(e.target.value)} placeholder="you@example.com" />
          </label>
          {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
          <button className="btn btn-primary w-full" disabled={busy} type="submit">
            <Mail size={16} /> {busy ? "Sending OTP..." : "Send OTP"}
          </button>
        </form>
      ) : (
        <form onSubmit={reset} className="mt-8 space-y-4">
          {message && <p role="status" className="text-sm text-green-700">{message}</p>}
          <label className="block text-sm font-medium">Verification code
            <input className="field mt-2 tracking-widest" type="text" inputMode="numeric" autoComplete="one-time-code"
              pattern="[0-9]{6}" maxLength={6} required value={otp}
              onChange={e => setOtp(e.target.value.replace(/\D/g, "").slice(0, 6))} placeholder="000000" />
          </label>
          <label className="block text-sm font-medium">New password
            <input className="field mt-2" type="password" minLength={8} maxLength={72} autoComplete="new-password" required
              value={password} onChange={e => setPassword(e.target.value)} placeholder="At least 8 characters" />
          </label>
          <label className="block text-sm font-medium">Confirm new password
            <input className="field mt-2" type="password" minLength={8} maxLength={72} autoComplete="new-password" required
              value={confirm} onChange={e => setConfirm(e.target.value)} placeholder="Repeat your new password" />
          </label>
          {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
          <button className="btn btn-primary w-full" disabled={busy} type="submit">
            {busy ? "Updating password..." : "Verify OTP & reset password"}
          </button>
          <div className="flex flex-wrap items-center justify-between gap-3 text-sm">
            <button disabled={busy || remaining > 0} type="button" onClick={() => sendCode()} className="font-semibold text-ink disabled:opacity-50">
              {remaining > 0 ? `Resend in ${remaining}s` : "Resend OTP"}
            </button>
            <button disabled={busy} type="button" className="text-gray-500" onClick={changeEmail}>Change email</button>
          </div>
          <p className="text-xs text-gray-500">Check your spam folder if the code has not arrived.</p>
        </form>
      )}
      <p className="mt-6 text-center text-sm text-gray-500">
        <Link className="font-semibold text-ink" href="/login">Back to sign in</Link> · <Link href="/signup">Create account</Link>
      </p>
    </>}
  </>;
}
