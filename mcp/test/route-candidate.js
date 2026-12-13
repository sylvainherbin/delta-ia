import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

export function routeCandidate(t) {
  const route = fs.mkdtempSync(path.join(os.tmpdir(), "delta-route-"));
  t.after(() => fs.rmSync(route, { recursive: true, force: true }));
  const script = fileURLToPath(new URL("../../tests/route_candidate.py", import.meta.url));
  execFileSync("python3", ["-I", "-B", script, route], { stdio: "inherit" });
  return route;
}
