// 在 Node 里加载 Pagefind 的浏览器包，对本地站点跑一组查询。
// 用法: node tests/search_smoke.mjs <站点 URL> <查询 JSON 文件> <输出 JSON 文件>
// 输出: {查询: {n, urls, top}}。只访问给定的站点 URL，不联网；不写仓库目录。
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";

const [base, queriesFile, outFile] = process.argv.slice(2);
if (!base || !queriesFile || !outFile) {
  console.error("用法: node search_smoke.mjs <站点 URL> <查询 JSON 文件> <输出 JSON 文件>");
  process.exit(2);
}

const realFetch = globalThis.fetch;
globalThis.fetch = (u, o) => realFetch(new URL(String(u), base), o);
globalThis.window = globalThis;
globalThis.location = new URL(base);
globalThis.document = {
  querySelector: () => ({ getAttribute: () => "zh-cn" }),
  currentScript: null,
  documentElement: { lang: "zh-cn" },
};

// Node 不能直接 import http URL：把 pagefind.js 取到系统临时目录再加载。
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "pf-smoke-"));
let code = 0;
try {
  const res = await fetch(base + "pagefind/pagefind.js");
  if (!res.ok) throw new Error("取不到 pagefind.js: HTTP " + res.status);
  const file = path.join(tmp, "pagefind.mjs");
  fs.writeFileSync(file, await res.text());
  const pagefind = await import(pathToFileURL(file).href);
  await pagefind.options({ basePath: base + "pagefind/", baseUrl: "/" });
  await pagefind.init();
  const queries = JSON.parse(fs.readFileSync(queriesFile, "utf8"));
  const out = {};
  for (const q of queries) {
    const r = await pagefind.search(q);
    const data = await Promise.all(r.results.map((x) => x.data()));
    out[q] = {
      n: r.results.length,
      urls: data.map((d) => d.url),
      top: data.slice(0, 3).map((d) => d.excerpt.replace(/\s+/g, " ").slice(0, 90)),
    };
  }
  fs.writeFileSync(outFile, JSON.stringify(out));
} catch (e) {
  console.error("search_smoke 失败:", e && e.message ? e.message : e);
  code = 1;
} finally {
  fs.rmSync(tmp, { recursive: true, force: true });
}
// Pagefind 的 wasm/worker 可能让事件循环不退出，显式结束。
process.exit(code);
