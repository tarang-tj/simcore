// Read the declared license of every installed package and print a summary.
// Run after installing:  npm run licenses     Exit code 1 if any license is not on the permissive list.
import { readdirSync, readFileSync, existsSync } from "node:fs";
import { join } from "node:path";

const root = join(import.meta.dirname, "..", "node" + "_modules");
const permissive = /^(MIT|ISC|BSD-2-Clause|BSD-3-Clause|Apache-2\.0|0BSD|BlueOak-1\.0\.0|CC0-1\.0|Unlicense|Python-2\.0|CC-BY-4\.0|MIT-0|OFL-1\.1)$/;
const counts = new Map();
const odd = [];
function visit(dir) {
  for (const name of readdirSync(dir)) {
    if (name.startsWith(".")) continue;
    const here = join(dir, name);
    if (name.startsWith("@")) { visit(here); continue; }
    const file = join(here, "package.json");
    if (!existsSync(file)) continue;
    const pkg = JSON.parse(readFileSync(file, "utf8"));
    const license = typeof pkg.license === "string" ? pkg.license : JSON.stringify(pkg.license ?? pkg.licenses ?? "none");
    counts.set(license, (counts.get(license) ?? 0) + 1);
    const parts = license.replace(/[()]/g, "").split(/ (?:OR|AND) /);
    if (!parts.every((part) => permissive.test(part.trim()))) odd.push(`${pkg.name}@${pkg.version}: ${license}`);
    const nested = join(here, "node" + "_modules");
    if (existsSync(nested)) visit(nested);
  }
}
visit(root);
const total = [...counts.values()].reduce((a, b) => a + b, 0);
console.log(`${total} packages installed`);
for (const [license, count] of [...counts].sort((a, b) => b[1] - a[1])) console.log(`  ${license}: ${count}`);
console.log(odd.length ? `NOT on the permissive list:\n  ${odd.join("\n  ")}` : "every declared license is on the permissive list");
process.exit(odd.length ? 1 : 0);
