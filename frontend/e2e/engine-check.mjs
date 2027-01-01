// Runs every terminal function on the browser edition's own Python and libraries, against the made-up test world.
// The browser runtime carries other library versions than the server, so passing backend tests is not enough.
// Usage, after scripts/build_browser.py: node e2e/engine-check.mjs [part/of], e.g. 1/3
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'

const [part, of] = (process.argv[2] ?? '1/1').split('/').map(Number)
const dir = resolve(import.meta.dirname, '../dist-browser/engine') + '/'
const tests = resolve(import.meta.dirname, '../../backend/tests') + '/'
const { loadPyodide } = await import(`${dir}pyodide.mjs`)
const info = JSON.parse(readFileSync(dir + 'engine.json', 'utf8'))
const py = await loadPyodide({ indexURL: dir, stderr: () => {} })
for (const p of [...info.first, ...info.later]) await py.loadPackage(p, { messageCallback: () => {} })
py.unpackArchive(new Uint8Array(readFileSync(dir + info.code)), 'zip', { extractDir: '/app' })
py.FS.writeFile('/app/fakeworld.py', readFileSync(tests + 'fakeworld.py'))
py.globals.set('source', readFileSync(tests + 'test_functions.py', 'utf8'))
py.globals.set('part', part)
py.globals.set('of', of)
const failed = await py.runPythonAsync(`
import ast, json, logging, sys, time
from types import SimpleNamespace
sys.path.insert(0, "/app")
import fakeworld, httpx
from aperture.browser import engine, transport
from aperture.functions import load_all
from aperture.functions.base import FUNCTIONS

async def fake(url, headers, timeout):
    r = fakeworld.respond(httpx.Request("GET", url, headers={**headers, "User-Agent": "Check (tests@example.org)"}))
    return r.status_code, dict(r.headers), r.content

engine._fetch = fake
transport.CLOSED.clear()  # here every source answers; the closed ones have their own tests
load_all()
commands = next(ast.literal_eval(n.value) if isinstance(n.value, ast.Dict) and not any(isinstance(v, ast.BinOp) for v in n.value.values) else eval(compile(ast.Expression(n.value), "commands", "eval"))
                for n in ast.parse(source).body if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "COMMANDS")
e = engine.Engine("/home/check", "", "{}", None, lambda _: None)
await e.start()
logging.disable(logging.CRITICAL)
t = e.app.state.terminal
for p in t.providers.items.values():
    p.http._limiter.per_second, p.http._limiter.burst, p.http._limiter._tokens = 1e6, 10**6, 1e6
t.live.feeds = {}
await t.sync_universe(force=True)
t.portfolio.add("MAIN", "ETH", 2, 40)
t.portfolio.add("MAIN", "WTI", 5, None)
failed = []
for i, code in enumerate(FUNCTIONS):
    line = commands.get(code, code)
    if not line or i % of != part - 1:
        continue
    begun = time.time()
    _, _, body = await e._call("POST", "/api/command", json.dumps({"line": line, "context": "BTC"}).encode())
    status = 0
    if "code" in (c := json.loads(body)):
        try:
            status, _, body = await e._call("POST", "/api/run/" + c["code"], json.dumps({"params": c["params"]}).encode())
        except Exception as exc:
            body = f"{type(exc).__name__}: {exc}".encode()
    ok = status == 200 and json.loads(body)["blocks"]
    print("ok  " if ok else "FAIL", line, f"{time.time() - begun:.1f}s", "" if ok else body.decode()[:300])
    if not ok:
        failed.append(code)
len(failed)
`)
console.log(failed ? `${failed} failed` : 'All passed')
process.exit(failed ? 1 : 0)
