const fs = require('fs');
const path = require('path');
const ts = require('typescript');
let count = 0, failures = 0;
function walk(dir) {
  for (const item of fs.readdirSync(dir, {withFileTypes:true})) {
    const p = path.join(dir,item.name);
    if (item.isDirectory()) walk(p);
    else if (/\.tsx?$/.test(p) && !p.endsWith('.d.ts')) {
      count++;
      const result = ts.transpileModule(fs.readFileSync(p,'utf8'), {
        fileName:p, reportDiagnostics:true,
        compilerOptions:{jsx:ts.JsxEmit.Preserve,target:ts.ScriptTarget.ES2020,module:ts.ModuleKind.ESNext,isolatedModules:true}
      });
      for (const d of result.diagnostics || []) if (d.category === ts.DiagnosticCategory.Error) {
        failures++;
        console.error(p+': '+ts.flattenDiagnosticMessageText(d.messageText,'\n'));
      }
    }
  }
}
for(const p of ['app','components','lib']) walk(p);
console.log(`Checked ${count} TypeScript/TSX files; ${failures} syntax errors.`);
process.exitCode=failures?1:0;
