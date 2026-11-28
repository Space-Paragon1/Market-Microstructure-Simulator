// Runs the simulator off the main thread (a module worker): Pyodide (CPython
// compiled to WebAssembly) + the microbook wheel + demo.py. Messages:
//   in:  {type: "run", params}         out: {type: "status" | "ready" | "result" | "error", ...}
import { loadPyodide } from "https://cdn.jsdelivr.net/npm/pyodide@314.0.7/pyodide.mjs";

const PYODIDE = "https://cdn.jsdelivr.net/npm/pyodide@314.0.7/";

let ready = null;

async function init() {
  postMessage({ type: "status", text: "Loading Python in your browser…" });
  const py = await loadPyodide({ indexURL: PYODIDE });
  postMessage({ type: "status", text: "Installing microbook…" });
  const [wheel, source] = await Promise.all([fetch("microbook.whl"), fetch("demo.py")]);
  if (!wheel.ok) throw new Error(`could not download microbook.whl (HTTP ${wheel.status})`);
  if (!source.ok) throw new Error(`could not download demo.py (HTTP ${source.status})`);
  py.unpackArchive(await wheel.arrayBuffer(), "wheel");
  py.FS.writeFile("/home/pyodide/demo.py", await source.text());
  const demo = py.pyimport("demo");
  postMessage({ type: "ready", version: py.runPython("import microbook; microbook.__version__") });
  return demo;
}

onmessage = async (event) => {
  if (event.data.type !== "run") return;
  try {
    ready ??= init();
    let demo;
    try {
      demo = await ready;
    } catch (err) {
      ready = null; // loading failed: try again on the next run
      throw err;
    }
    postMessage({ type: "status", text: "Simulating…" });
    const out = demo.run_json(JSON.stringify(event.data.params));
    postMessage({ type: "result", data: JSON.parse(out) });
  } catch (err) {
    postMessage({ type: "error", message: String((err && err.message) || err) });
  }
};
