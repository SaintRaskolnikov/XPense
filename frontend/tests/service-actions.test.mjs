import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import ts from "typescript";

test("service creation and editing submit the selected employee, or null when unassigned", async () => {
  const source = readFileSync(new URL("../src/app/(app)/tracker/company/services/actions.ts", import.meta.url), "utf8");
  const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText;
  const requests = [];
  const exports = {};
  const modules = {
    "next/cache": {},
    "next/navigation": {},
    "@/lib/django/mutations": {
      djangoJsonMutation: async (path, method, body) => {
        requests.push({ path, method, body });
        return { ok: false, payload: {} };
      },
      mutationError: (_payload, fallback) => ({ status: "error", message: fallback }),
    },
  };
  vm.runInNewContext(code, { exports, require: (name) => {
    if (!(name in modules)) throw new Error(`Unexpected import: ${name}`);
    return modules[name];
  } });

  for (const [id, employee] of [[null, "12"], [42, "34"], [null, ""]]) {
    const form = new FormData();
    form.set("counterparty", "7");
    form.set("service_date", "2026-12-03");
    form.set("employee", employee);
    form.append("description", "Procedure");
    await exports.saveService(id, {}, form);
  }
  assert.deepEqual(requests.map(({ path, method, body }) => [path, method, body.employee]), [
    ["/api/v1/company/services/", "POST", "12"],
    ["/api/v1/company/services/42/", "PATCH", "34"],
    ["/api/v1/company/services/", "POST", null],
  ]);
});
