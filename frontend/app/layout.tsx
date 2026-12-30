import {Suspense} from "react";
import "./globals.css";
export const metadata = {title:"DevRely AI", description:"Build, test and preview applications with an AI development team."};
export default function RootLayout({children}:{children:React.ReactNode}) {return <html lang="en"><body><Suspense fallback={<div className="p-8 text-sm">Loading DevRely AI…</div>}>{children}</Suspense></body></html>;}
