import { build } from "esbuild";
import fs from "node:fs";
import path from "node:path";
const root = "/tmp/devrely/source/frontend";
const out = "/tmp/devrely/preview";
const entry = ["src/main.jsx", "src/main.tsx", "src/main.js", "src/index.jsx", "src/index.js", "src/index.tsx"].find(p => fs.existsSync(path.join(root,p)));
if (!entry) throw Error("React entry point was not found");
fs.mkdirSync(out, { recursive: true });
await build({
  absWorkingDir: root,
  entryPoints: [path.join(root,entry)],
  bundle: true,
  platform: "browser",
  format: "iife",
  jsx: "automatic",
  nodePaths: ["/tmp/devrely/toolchain/node_modules"],
  outfile: path.join(out, "bundle.js"),
  loader: {".js":"jsx", ".svg":"dataurl", ".png":"dataurl", ".jpg":"dataurl", ".jpeg":"dataurl", ".woff2":"dataurl"},
  define: {"process.env.NODE_ENV": '"production"', "import.meta.env.VITE_API_URL": '"http://localhost:8000"', "import.meta.env.DEV": "false"},
  logLimit: 5,
});
if (!fs.existsSync(path.join(out,"bundle.css"))) {
  const css = ["src/style.css", "src/index.css", "src/App.css"].find(p => fs.existsSync(path.join(root,p)));
  fs.writeFileSync(path.join(out,"bundle.css"), css ? fs.readFileSync(path.join(root,css)) : "");
}
fs.copyFileSync("/tmp/devrely/toolchain/bootstrap.js",path.join(out,"bootstrap.js"));
fs.writeFileSync(path.join(out,"index.html"), '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>DevRely Preview</title><link rel="stylesheet" href="./bundle.css"></head><body><div id="root"></div><script src="./bootstrap.js"></script><script src="./bundle.js"></script></body></html>');
