
import Link from "next/link";
import {
  ArrowRight,
  BrainCircuit,
  CheckCircle2,
  Code2,
  ShieldCheck,
  Sparkles,
} from "lucide-react";

export default function Home() {
  return (
    <main className="min-h-screen bg-white">
      <div className="bg-ink px-4 py-3 text-center text-sm text-white">Public demonstration · Explore saved examples and project management. Live AI generation and code execution remain local.</div>
      <nav className="mx-auto flex max-w-7xl items-center justify-between px-6 py-5">
        <div className="flex items-center gap-3">
          <div className="grid h-10 w-10 place-items-center rounded-xl bg-ink text-white">
            <Code2 />
          </div>
          <b>DevRely AI</b>
        </div>

        <div className="hidden gap-8 text-sm text-gray-500 md:flex">
          <a href="#features">Features</a>
          <a href="#workflow">How it works</a>
          <a href="#agents">AI agents</a>
        </div>

        <div className="flex gap-2">
          <Link className="btn btn-light" href="/login">Log in</Link>
          <Link className="btn btn-primary" href="/signup">
            Explore demo <ArrowRight size={16} />
          </Link>
        </div>
      </nav>

      <section className="mx-auto grid max-w-7xl items-center gap-12 px-6 py-20 md:grid-cols-2 md:py-28">
        <div>
          <div className="mb-6 inline-flex items-center gap-2 rounded-full bg-gray-100 px-3 py-2 text-xs font-semibold">
            <Sparkles size={14} /> Explore the AI development workflow
          </div>

          <h1 className="max-w-xl text-5xl font-bold leading-[1.08] tracking-[-.05em] md:text-7xl">
            Build apps.
            <br />
            <span className="text-gray-400">Let AI do the coding.</span>
          </h1>

          <p className="mt-7 max-w-lg text-lg leading-8 text-gray-500">
            One idea. A team of AI agents. From planning and code generation
            to testing and fixes — all in one workspace.
          </p>

          <div className="mt-8 flex flex-wrap gap-3">
            <Link href="/signup" className="btn btn-primary px-6 py-4">
              Open public demo <ArrowRight size={17} />
            </Link>
            <a href="#workflow" className="btn btn-light px-6 py-4">
              See how it works
            </a>
          </div>

          <div className="mt-8 flex items-center gap-5 text-xs text-gray-500">
            <span className="flex items-center gap-1">
              <CheckCircle2 size={14} /> Multi-agent workflow
            </span>
            <span className="flex items-center gap-1">
              <ShieldCheck size={14} /> Your projects
            </span>
          </div>
        </div>

        <div className="rounded-[28px] bg-[#f4f5f6] p-5 md:p-8">
          <div className="rounded-2xl bg-white p-5 shadow-soft">
            <div className="mb-5 flex items-center justify-between">
              <b className="text-sm">Agent workspace</b>
              <span className="rounded-full bg-green-50 px-3 py-1 text-xs text-green-700">
                Example workflow
              </span>
            </div>

            <div className="rounded-xl bg-gray-50 p-4 text-sm">
              <span className="text-gray-400">Your task</span>
              <p className="mt-1 font-semibold">Build a modern online store</p>
            </div>

            <div className="my-4 flex justify-center">
              <div className="rounded-xl bg-ink px-6 py-4 text-center text-white">
                <BrainCircuit className="mx-auto mb-1" />
                <b className="text-sm">AI Manager</b>
                <p className="text-xs text-gray-300">Plans the workflow</p>
              </div>
            </div>

            <div className="grid grid-cols-3 gap-2">
              {[
                ["Planner", "Breaks it down"],
                ["Coder", "Writes code"],
                ["Tester", "Checks errors"],
              ].map(([a, b]) => (
                <div key={a} className="rounded-xl border border-gray-100 p-3 text-center">
                  <Code2 className="mx-auto mb-2" size={20} />
                  <b className="text-xs">{a}</b>
                  <p className="mt-1 text-[10px] text-gray-400">{b}</p>
                </div>
              ))}
            </div>

            <div className="my-4 rounded-xl bg-gray-100 p-3 text-center text-sm font-semibold">
              ↻ Fix & retest
            </div>

            <div className="rounded-xl border border-green-100 bg-green-50 p-4 text-center text-sm font-semibold text-green-700">
              <CheckCircle2 className="mr-2 inline" />
              Ready for verification
            </div>
          </div>
        </div>
      </section>

      <section id="features" className="border-t border-gray-100 bg-gray-50 px-6 py-20">
        <div className="mx-auto max-w-7xl">
          <p className="text-xs font-bold uppercase tracking-widest text-gray-400">
            Everything in one place
          </p>
          <h2 className="mt-3 text-3xl font-bold tracking-tight">
            From first prompt to working product.
          </h2>

          <div className="mt-10 grid gap-4 md:grid-cols-3">
            {[
              ["Plan with clarity", "Turn your idea into an actionable technical plan."],
              ["Generate real code", "Create project files with an AI coding agent."],
              ["Test and improve", "Review code, surface issues, and iterate on fixes."],
            ].map(([a, b], i) => (
              <div className="card p-6" key={a}>
                <div className="mb-5 grid h-11 w-11 place-items-center rounded-xl bg-gray-100">
                  {[BrainCircuit, Code2, CheckCircle2].map((Icon, index) =>
                    index === i ? <Icon key={index} size={22} /> : null
                  )}
                </div>
                <h3 className="font-semibold">{a}</h3>
                <p className="mt-2 text-sm leading-6 text-gray-500">{b}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section id="workflow" className="mx-auto max-w-7xl px-6 py-20">
        <h2 className="text-3xl font-bold">A coordinated team of agents.</h2>
        <p className="mt-3 text-gray-500">
          Each agent has a clear responsibility, coordinated by the AI Manager.
        </p>

        <div id="agents" className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {["AI Manager", "Planner", "Coder", "Tester"].map((x, i) => (
            <div className="card p-5" key={x}>
              <div className="mb-3 text-xs text-gray-400">AI agent</div>
              <b>{x}</b>
              <p className="mt-2 text-sm text-gray-500">
                {[
                  "Coordinates the workflow",
                  "Breaks requirements into tasks",
                  "Creates and updates source files",
                  "Reviews code and proposes tests",
                ][i]}
              </p>
            </div>
          ))}
        </div>
      </section>

      <footer className="border-t border-gray-100 px-6 py-8 text-center text-xs text-gray-400">
        © 2026 DevRely AI · Build thoughtfully.
      </footer>
    </main>
  );
}
