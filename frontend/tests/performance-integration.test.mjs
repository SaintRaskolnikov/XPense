import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import http from "node:http";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const frontend = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

test("correlates dashboard fetches and proxied exports without logging private inputs", async () => {
  const requests = [];
  const backend = http.createServer((request, response) => {
    requests.push({ path: request.url, headers: request.headers });
    response.setHeader("Content-Type", "application/json");
    if (request.url.startsWith("/api/v1/bootstrap/")) {
      response.end(JSON.stringify({
        user: { id: 1, username: "test", language: "en", profilePictureUrl: "" },
        notifications: { teamNotificationsUnreadCount: 0 },
        companyAccess: null, companies: [], translations: {},
      }));
    } else if (request.url.startsWith("/api/v1/personal/dashboard/")) {
      response.end(JSON.stringify({
        currentBalance: "42.00", startDate: "2026-01-01", endDate: "2026-01-31",
        transactions: [], subscriptionWarnings: [],
      }));
    } else if (request.url.startsWith("/api/v1/reports/balance-data/")) {
      setTimeout(() => response.end(JSON.stringify([{ date: "2026-01-01", balance: "42.00" }])), 50);
    } else if (request.url.startsWith("/tracker/company/export/")) {
      response.end("export");
    } else {
      response.writeHead(404).end("{}");
    }
  });
  backend.listen(0, "127.0.0.1");
  await once(backend, "listening");
  const probe = http.createServer();
  probe.listen(0, "127.0.0.1");
  await once(probe, "listening");
  const port = probe.address().port;
  await new Promise((resolve) => probe.close(resolve));

  const server = spawn(process.execPath, ["node_modules/next/dist/bin/next", "start", "-p", String(port)], {
    cwd: frontend,
    env: {
      ...process.env,
      PERFORMANCE_LOGGING: "true",
      NEXT_TELEMETRY_DISABLED: "1",
      DJANGO_BACKEND_URL: `http://127.0.0.1:${backend.address().port}`,
    },
    stdio: ["ignore", "pipe", "pipe"],
  });
  let output = "";
  server.stdout.on("data", (chunk) => { output += chunk; });
  server.stderr.on("data", (chunk) => { output += chunk; });

  try {
    await Promise.race([
      new Promise((resolve, reject) => {
        server.stdout.on("data", (chunk) => { if (chunk.toString().includes("Ready")) resolve(); });
        server.once("exit", (code) => reject(new Error(`Next exited: ${code}`)));
      }),
      new Promise((_, reject) => setTimeout(() => reject(new Error("Next startup timed out")), 15000).unref()),
    ]);
    const base = `http://127.0.0.1:${port}`;
    const page = await fetch(`${base}/tracker/dashboard/?start=secret-value`, {
      headers: { "x-performance-id": "client-supplied" },
    });
    assert.equal(page.status, 200);
    const navigationId = page.headers.get("x-performance-id");
    assert.match(navigationId, /^[0-9a-f-]{36}$/);
    assert.ok((await page.text()).includes("Your money, at a glance"));
    const pageRequests = requests.filter((request) => request.path.startsWith("/api/v1/"));
    assert.equal(pageRequests.length, 3);
    assert.ok(pageRequests.every((request) => request.headers["x-performance-id"] === navigationId));
    assert.equal(new Set(pageRequests.map((request) => request.headers["x-performance-fetch-id"])).size, 3);

    const exported = await fetch(`${base}/tracker/company/export/2026/7/?private=secret-value`);
    assert.equal(await exported.text(), "export");
    const exportId = exported.headers.get("x-performance-id");
    const exportRequest = requests.find((request) => request.path.startsWith("/tracker/company/export/"));
    assert.equal(exportRequest.headers["x-performance-id"], exportId);
    assert.match(exportRequest.headers["x-performance-fetch-id"], /^[0-9a-f-]{36}$/);
    assert.notEqual(exportId, navigationId);

    const events = output.split("\n").filter((line) => line.startsWith("{")).map((line) => JSON.parse(line));
    const fetches = events.filter((event) => event.event === "next_django_fetch");
    for (const request of pageRequests) {
      assert.ok(fetches.some((event) => event.fetch_id === request.headers["x-performance-fetch-id"] && event.phase === "body"));
    }
    assert.ok(fetches.some((event) => event.fetch_id === exportRequest.headers["x-performance-fetch-id"] && event.phase === "headers"));
    assert.ok(events.some((event) => event.event === "next_request" && event.navigation_id === exportId));
    assert.doesNotMatch(output, /secret-value|client-supplied/);
  } finally {
    if (server.exitCode === null && server.signalCode === null) {
      server.kill();
      await once(server, "exit");
    }
    backend.closeAllConnections();
    await new Promise((resolve) => backend.close(resolve));
  }
});
