// Compile Python sources to bytecode with the very interpreter the page will run, so visitors do not wait for it.
// Usage: node precompile.mjs ENGINE_DIR FILE...   Rewrites each .whl or .zip in place, with .pyc files instead of .py.
import { readFileSync, writeFileSync } from 'node:fs'
import { join, resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const [dir, ...files] = process.argv.slice(2)
const { loadPyodide } = await import(pathToFileURL(join(resolve(dir), 'pyodide.mjs')).href)
const py = await loadPyodide({ indexURL: resolve(dir) + '/' })
py.runPython(`
import importlib.util, io, marshal, zipfile

def convert(raw):
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(raw.to_bytes())) as src, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            data, name = src.read(item), item.filename
            if name.endswith(".py"):
                try:
                    code = compile(data, name, "exec", dont_inherit=True)
                except SyntaxError:  # templates and examples stay as they are
                    pass
                else:
                    # Bytecode header: magic number, "unchecked hash" flag, unused hash.
                    name, data = name + "c", importlib.util.MAGIC_NUMBER + (1).to_bytes(4, "little") + bytes(8) + marshal.dumps(code)
            dst.writestr(zipfile.ZipInfo(name), data, zipfile.ZIP_DEFLATED)
    return out.getvalue()
`)
const convert = py.globals.get('convert')
for (const f of files) {
  const out = convert(new Uint8Array(readFileSync(f)))
  writeFileSync(f, out.toJs())
  out.destroy()
}
process.exit(0)
