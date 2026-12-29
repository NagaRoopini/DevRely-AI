"use client";

import { useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { api } from "@/lib/api";
import { Heading } from "@/components/Blocks";

type SourceFile = {
  path: string;
  content: string;
};

function parseFiles(source: string): SourceFile[] {
  const sections = source.split(/^FILE:\s*/m).slice(1);

  const files = sections.map((section) => {
    const newline = section.indexOf("\n");
    if (newline === -1) return null;

    const path = section.slice(0, newline).trim();
    let content = section.slice(newline + 1).trim();

    content = content
      .replace(/^```[^\n]*\n/, "")
      .replace(/\n```\s*$/, "");

    return { path, content };
  }).filter((file): file is SourceFile => file !== null);

  if (!files.length && source.trim()) {
    return [{ path: "generated-code.txt", content: source }];
  }

  return files;
}

export default function EditorPage() {
  const params = useSearchParams();
  const id = params.get("project");

  const [project, setProject] = useState<any>(null);
  const [files, setFiles] = useState<SourceFile[]>([]);
  const [original, setOriginal] = useState<SourceFile[]>([]);
  const [selected, setSelected] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");

  useEffect(() => {
    let active = true;

    setProject(null);
    setFiles([]);
    setOriginal([]);
    setSelected("");
    setError("");
    setMessage("");

    if (!id) {
      setLoading(false);
      return;
    }

    setLoading(true);

    api(`/api/projects/${id}`)
      .then((data) => {
        if (!active) return;

        setProject(data);

        const parsed = parseFiles(data.generated_code || "");

        setFiles(parsed);
        setOriginal(parsed);
        setSelected(parsed[0]?.path || "");
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [id]);

  const current = files.find((file) => file.path === selected);

  const dirty = files.some(
    (file) =>
      file.content !==
      original.find((item) => item.path === file.path)?.content
  );

  useEffect(() => {
    if (!dirty) return;

    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };

    window.addEventListener("beforeunload", warn);

    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  function updateCode(content: string) {
    setFiles((previous) =>
      previous.map((file) =>
        file.path === selected ? { ...file, content } : file
      )
    );

    setMessage("");
  }

  const [saving, setSaving] = useState(false);
  const [downloading, setDownloading] = useState(false);

  async function saveChanges() {
    if (!id || !dirty || saving) return;

    setSaving(true);
    setMessage("");

    try {
      const generated_code = files.map((file) =>
        "FILE: " + file.path + "\n```\n" +
        file.content + "\n```"
      ).join("\n\n");

      const updated = await api(`/api/projects/${id}/code`, {
        method: "PUT",
        body: JSON.stringify({ generated_code }),
      });

      setProject(updated);
      setOriginal(files);
      setMessage("Changes saved successfully.");
    } catch (err) {
      setMessage(
        "Save failed: " +
        (err instanceof Error ? err.message : String(err))
      );
    } finally {
      setSaving(false);
    }
  }

  async function downloadZip() {
    if (!id || downloading) return;

    if (dirty) {
      setMessage("Save your changes before downloading.");
      return;
    }

    setDownloading(true);
    setMessage("");

    try {
      const token = localStorage.getItem("cp_token");

      if (!token) {
        throw new Error("Please sign in again.");
      }

      const base = "";

      const response = await fetch(
        `${base}/api/projects/${id}/download`,
        {
          headers: {
            Authorization: `Bearer ${token}`,
          },
        }
      );

      if (!response.ok) {
        throw new Error(`Download failed (${response.status})`);
      }

      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");

      link.href = url;
      link.download =
        (project?.name || "devrely-project")
          .replace(/[^a-zA-Z0-9_-]+/g, "-") + ".zip";

      document.body.appendChild(link);
      link.click();
      link.remove();

      setTimeout(() => URL.revokeObjectURL(url), 1000);

      setMessage("ZIP download started.");
    } catch (err) {
      setMessage(
        err instanceof Error ? err.message : String(err)
      );
    } finally {
      setDownloading(false);
    }
  }

  async function copyCode() {
    if (!current) return;

    try {
      await navigator.clipboard.writeText(current.content);
      setMessage("File copied successfully.");
    } catch {
      setMessage("Clipboard access failed.");
    }
  }

  function resetFile() {
    const source = original.find((file) => file.path === selected);
    if (!source) return;

    if (!window.confirm("Discard changes to this file?")) return;

    updateCode(source.content);
    setMessage("Original file restored.");
  }

  return (
    <div className="space-y-6">
      <Heading
        eyebrow="DevRely workspace"
        title="Code editor"
        sub={project?.name || "Edit your generated project files."}
      />

      {!id && (
        <div className="card p-6">
          <p>No project selected.</p>
          <Link href="/projects" className="btn btn-primary mt-4">
            Open My Projects
          </Link>
        </div>
      )}

      {loading && <p>Loading project code...</p>}
      {error && <p className="text-red-600">{error}</p>}

      {project && (
        <>
          <div className="card p-5">
            <h2 className="font-semibold">{project.name}</h2>
            <p className="mt-2 text-sm text-gray-500">
              {project.prompt}
            </p>
            <p className="mt-3 text-xs text-gray-500">
              Status: {project.status} | Files: {files.length}
            </p>
          </div>

          {dirty && (
            <div className="rounded-lg bg-yellow-100 p-3 text-sm text-yellow-800">
              Unsaved changes. Click Save Changes to save your edits permanently.
            </div>
          )}

          <div className="overflow-hidden rounded-xl border border-gray-700 bg-gray-950 text-gray-200">

            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-gray-700 p-4">
              <h2 className="font-semibold">DevRely Editor</h2>
              <div className="flex flex-wrap gap-2">
                <button
                  className="rounded bg-blue-600 px-3 py-2 text-sm text-white disabled:opacity-50"
                  onClick={saveChanges}
                  disabled={!dirty || saving || downloading}
                >
                  {saving ? "Saving..." : "Save Changes"}
                </button>

                <button
                  className="rounded bg-green-700 px-3 py-2 text-sm text-white disabled:opacity-50"
                  onClick={downloadZip}
                  disabled={!files.length || dirty || saving || downloading}
                >
                  {downloading ? "Downloading..." : "Download ZIP"}
                </button>

                <button
                  className="rounded bg-gray-700 px-3 py-2 text-sm"
                  onClick={copyCode}
                  disabled={!current || saving}
                >
                  Copy file
                </button>

                <button
                  className="rounded bg-gray-700 px-3 py-2 text-sm"
                  onClick={resetFile}
                  disabled={!current || saving}
                >
                  Reset file
                </button>
              </div>
            </div>

            {message && (
              <p className="px-4 py-2 text-sm text-green-300">
                {message}
              </p>
            )}

            <div className="flex flex-col md:flex-row">

              <aside className="w-full shrink-0 border-b border-gray-700 bg-gray-900 p-3 md:w-64 md:border-b-0 md:border-r">
                <h3 className="mb-4 text-xs font-bold tracking-widest text-gray-400">
                  EXPLORER
                </h3>

                {files.map((file) => {
                  const changed =
                    file.content !== original.find(
                      (item) => item.path === file.path
                    )?.content;

                  return (
                    <button
                      key={file.path}
                      onClick={() => {
                        setSelected(file.path);
                        setMessage("");
                      }}
                      className={`mb-1 block w-full break-all rounded px-3 py-2 text-left text-xs ${
                        selected === file.path
                          ? "bg-blue-900 text-blue-200"
                          : "text-gray-300 hover:bg-gray-800"
                      }`}
                    >
                      {file.path}{changed ? " *" : ""}
                    </button>
                  );
                })}

                {!files.length && (
                  <p className="text-sm text-gray-400">
                    No generated files.
                  </p>
                )}
              </aside>

              <section className="min-w-0 flex-1">
                <div className="border-b border-gray-700 bg-gray-900 px-4 py-3 text-sm text-blue-300">
                  {selected || "No file selected"}
                </div>

                {current ? (
                  <div className="h-[550px] overflow-auto">
                    <div className="flex min-h-full">
                      <pre
                        aria-hidden="true"
                        className="select-none border-r border-gray-800 bg-gray-900 px-3 py-4 text-right font-mono text-sm leading-6 text-gray-500"
                      >
                        {current.content.split("\n").map(
                          (_, index) => index + 1
                        ).join("\n")}
                      </pre>

                      <textarea
                        aria-label="Source code"
                        value={current.content}
                        onChange={(event) => updateCode(event.target.value)}
                        spellCheck={false} readOnly={saving}
                        wrap="off"
                        rows={Math.max(22, current.content.split("\n").length)}
                        className="min-w-0 flex-1 resize-none bg-gray-950 p-4 font-mono text-sm leading-6 text-green-300 outline-none"
                      />
                    </div>
                  </div>
                ) : (
                  <p className="p-6 text-gray-400">
                    Select a generated file to begin.
                  </p>
                )}
              </section>
            </div>
          </div>

          <div className="card p-5">
            <h2 className="font-semibold">Generated plan</h2>
            <pre className="mt-3 whitespace-pre-wrap text-sm leading-6 text-gray-600">
              {project.generated_plan || "No plan available."}
            </pre>
          </div>

          <Link
            href={`/preview?project=${id}`}
            className="btn btn-primary mr-2"
            onClick={(event) => {
              if (dirty) {
                event.preventDefault();
                setMessage("Save your changes before starting a preview.");
              }
            }}
          >
            Live preview
          </Link>

          <Link
            href={`/workspace?project=${id}`}
            className="btn btn-light inline-block"
            onClick={(event) => {
              if (dirty && !window.confirm("Leave without saving changes?")) {
                event.preventDefault();
              }
            }}
          >
            Back to workspace
          </Link>
        </>
      )}
    </div>
  );
}

