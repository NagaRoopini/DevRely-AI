"use client";
import {useSearchParams} from "next/navigation";
import Link from "next/link";
import {Heading} from "@/components/Blocks";
export default function Preview(){const id=useSearchParams().get("project");return <><Heading eyebrow="Workspace" title="Application preview" sub="Available in the local edition"/><div className="card p-6"><p className="text-sm leading-6 text-gray-600">For safety, the public demonstration does not launch generated code or a Docker worker. Download the sample source in the editor and run it in your own isolated local environment.</p><Link className="btn btn-primary mt-4" href={id?`/editor?project=${id}`:"/projects"}>Browse saved projects</Link></div></>}
