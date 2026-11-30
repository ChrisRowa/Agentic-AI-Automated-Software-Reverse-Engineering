/**
 * Standalone Headless Mermaid Syntax Validator
 * Invokes official Mermaid.js parser inside a lightweight JSDOM environment.
 * Accepts Mermaid markup via:
 * 1. File path argument: --file <path>
 * 2. Raw string argument: <code>
 * 3. Stdin (if no arguments provided)
 * Returns JSON: { valid: boolean, error?: string }
 */
import fs from 'fs';
import path from 'path';
import { fileURLToPath, pathToFileURL } from 'url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

async function main() {
  let code = '';

  const args = process.argv.slice(2);
  if (args.includes('--file')) {
    const fileIdx = args.indexOf('--file') + 1;
    if (fileIdx < args.length) {
      code = fs.readFileSync(args[fileIdx], 'utf-8');
    }
  } else if (args.length > 0) {
    code = args[0];
  } else {
    // Read from stdin
    code = fs.readFileSync(0, 'utf-8');
  }

  code = (code || '').trim();
  if (!code) {
    console.log(JSON.stringify({ valid: false, error: 'Empty Mermaid diagram input' }));
    process.exit(0);
  }

  try {
    const frontendDir = path.resolve(__dirname, '../frontend/node_modules');
    const jsdomUrl = pathToFileURL(path.join(frontendDir, 'jsdom/lib/api.js')).href;
    const dompurifyUrl = pathToFileURL(path.join(frontendDir, 'dompurify/dist/purify.es.mjs')).href;
    const mermaidUrl = pathToFileURL(path.join(frontendDir, 'mermaid/dist/mermaid.core.mjs')).href;

    const { JSDOM } = await import(jsdomUrl);
    const dom = new JSDOM('<!DOCTYPE html><html><body></body></html>');

    global.window = dom.window;
    global.document = dom.window.document;
    global.Element = dom.window.Element;
    global.SVGElement = dom.window.SVGElement;
    global.DOMParser = dom.window.DOMParser;

    const createDOMPurify = (await import(dompurifyUrl)).default;
    global.DOMPurify = createDOMPurify(dom.window);

    const mermaid = (await import(mermaidUrl)).default;
    mermaid.initialize({ startOnLoad: false, suppressErrorRendering: true });

    await mermaid.parse(code);
    console.log(JSON.stringify({ valid: true, error: null }));
    process.exit(0);
  } catch (err) {
    const errMsg = err?.message || err?.str || String(err);
    console.log(JSON.stringify({ valid: false, error: errMsg }));
    process.exit(0);
  }
}

main().catch((err) => {
  console.log(JSON.stringify({ valid: false, error: String(err) }));
  process.exit(0);
});
