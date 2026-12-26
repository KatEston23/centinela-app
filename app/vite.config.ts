import { createHash } from "node:crypto";
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { join, relative } from "node:path";
import preact from "@preact/preset-vite";
import { defineConfig, type Plugin } from "vite";

const CSP =
  "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; " +
  "worker-src 'self'; object-src 'none'; base-uri 'self'; form-action 'none'";

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? files(path) : [path];
  });
}

/** Añade la CSP y escribe en sw.js la lista de ficheros que se guardan para usar sin conexión. */
function offline(): Plugin {
  let out = "dist";
  return {
    name: "centinela-offline",
    apply: "build",
    configResolved(config) {
      out = join(config.root, config.build.outDir);
    },
    transformIndexHtml: (html) =>
      html.replace("<head>", `<head>\n    <meta http-equiv="Content-Security-Policy" content="${CSP}">`),
    closeBundle() {
      const list = files(out)
        .map((f) => relative(out, f).replaceAll("\\", "/"))
        .filter((f) => f !== "sw.js" && f !== "data.enc.json")
        .sort();
      const hash = createHash("sha256");
      for (const f of list) hash.update(f).update(readFileSync(join(out, f)));
      const sw = readFileSync(join(out, "sw.js"), "utf8")
        .replace("__VERSION__", hash.digest("hex").slice(0, 12))
        .replace("__PRECACHE__", JSON.stringify(["./", ...list]));
      writeFileSync(join(out, "sw.js"), sw);
    },
  };
}

export default defineConfig({
  // Durante la semana en paralelo se compila con VITE_BASE=/centinela-app/v2/
  base: process.env.VITE_BASE ?? "/centinela-app/",
  plugins: [preact(), offline()],
  build: { target: "es2022", chunkSizeWarningLimit: 800 },
  test: { include: ["tests/unit/**/*.test.ts"] },
} as never);
