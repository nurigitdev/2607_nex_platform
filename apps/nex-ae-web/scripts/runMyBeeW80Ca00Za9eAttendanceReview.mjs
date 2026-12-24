#!/usr/bin/env node
// Public AE/owner-database component acceptance; never substitutes for Compose/TLS.
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { chmod, mkdir, readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium, expect } from "@playwright/test";
import { createServer } from "vite";

const root = fileURLToPath(new URL("..", import.meta.url));
const target = new URL(process.env.NEX_ATTENDANCE_COMPONENT_API || "http://invalid");
const token = process.env.NEX_ATTENDANCE_COMPONENT_TOKEN;
assert.equal(process.env.NEX_MYBEE_W80_CA00ZA9E_PLAYWRIGHT, "1");
assert.equal(target.hostname, "127.0.0.1");
assert.ok(token);
const evidence = resolve(root, "../../reports/mybee/w80-ca00za9e-attendance-review");
await mkdir(evidence, { recursive: true, mode: 0o700 });
await chmod(evidence, 0o700);
const server = await createServer({ root, logLevel: "error", server: { host: "127.0.0.1", port: 0, proxy: {
  "/ae-api": { target: target.origin, changeOrigin: true, rewrite: path => path.slice("/ae-api".length) },
} } });
let browser;
const screenshots = [];
const requests = [];
async function capture(page, name) {
  const dialog = page.getByRole("dialog");
  await expect(await dialog.count() ? dialog.getByRole("heading") : page.getByRole("heading", { level: 1 })).toBeVisible();
  if (!await dialog.count()) await expect(page.getByRole("button", { name: "새로고침", exact: true })).toBeEnabled();
  await page.screenshot({ path: resolve(evidence, name), fullPage: true });
  await chmod(resolve(evidence, name), 0o600);
  screenshots.push({ file: name, sha256: createHash("sha256").update(await readFile(resolve(evidence, name))).digest("hex"), viewport: page.viewportSize() });
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1);
  assert.equal(overflow, false, name + ": viewport overflow");
}
try {
  await server.listen();
  const origin = `http://127.0.0.1:${server.httpServer.address().port}`;
  browser = await chromium.launch({ headless: process.env.NEX_MYBEE_PLAYWRIGHT_HEADED !== "1" });
  const context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, extraHTTPHeaders: { Authorization: "Bearer " + token } });
  context.on("request", request => { const url = new URL(request.url()); if (url.pathname.startsWith("/ae-api/")) requests.push({ method: request.method(), path: url.pathname }); });
  const page = await context.newPage();
  await page.goto(origin + "/attendance-operations");
  await expect(page.getByRole("heading", { name: "근태 운영", exact: true })).toBeVisible();
  await expect(page.getByLabel("법인", { exact: true })).not.toHaveValue("");
  await page.getByLabel(/^시작일\s*\*?$/).fill("2026/11/01");
  await page.getByLabel(/^종료일\s*\*?$/).fill("2026/11/30");
  await page.getByLabel(/^종료일\s*\*?$/).blur();
  await expect(page.getByRole("cell", { name: "재개방", exact: true })).toBeVisible();
  assert.equal(await page.getByLabel("법인", { exact: true }).getAttribute("readonly"), "");
  await capture(page, "001_owner-context-and-history.png");
  await page.getByRole("button", { name: "마감 미리보기", exact: true }).click();
  await expect(page.getByRole("cell", { name: "EMP-1004", exact: true })).toBeVisible();
  await expect(page.getByRole("cell", { name: "HR-ISSUER", exact: true })).toBeVisible();
  await capture(page, "002_authoritative-employee-preview.png");
  await page.getByRole("button", { name: "월마감 확인", exact: true }).click();
  let dialog = page.getByRole("dialog", { name: "월마감 확인", exact: true });
  await expect(dialog.getByRole("button", { name: "마감 확정", exact: true })).toBeDisabled();
  await capture(page, "003_explicit-close-confirmation.png");
  await dialog.getByRole("checkbox").check();
  await dialog.getByRole("button", { name: "마감 확정", exact: true }).click();
  await expect(page.getByText("월마감이 완료되었습니다.", { exact: true })).toBeVisible();
  await expect(page.getByRole("cell", { name: "3", exact: true })).toBeVisible();
  await capture(page, "004_committed-month-close.png");
  await page.getByRole("button", { name: "마감 재개방", exact: true }).click();
  dialog = page.getByRole("dialog", { name: "월마감 재개방", exact: true });
  await expect(dialog.getByRole("button", { name: "재개방 확정", exact: true })).toBeDisabled();
  await dialog.getByLabel(/재개방 사유/).fill("승인된 근태 보정 검토");
  await capture(page, "005_latest-close-reopen-review.png");
  await dialog.getByRole("button", { name: "재개방 확정", exact: true }).click();
  await expect(page.getByText("월마감이 재개방되었습니다.", { exact: true })).toBeVisible();
  await expect(page.getByRole("cell", { name: "4", exact: true })).toBeVisible();
  await page.setViewportSize({ width: 390, height: 844 });
  await capture(page, "006_mobile-reopened-history.png");
  const self = await context.newPage();
  await self.goto(origin + "/attendance");
  await expect(self.getByRole("heading", { name: "내 근태", exact: true })).toBeVisible();
  await expect(self.getByLabel("법인", { exact: true })).not.toHaveValue("");
  await self.getByLabel(/^시작일\s*\*?$/).fill("2026/11/01");
  await self.getByLabel(/^종료일\s*\*?$/).fill("2026/11/30");
  await expect(self.getByRole("cell", { name: "2026/11/12", exact: true })).toBeVisible();
  await capture(self, "007_owner-only-daily-review.png");
  assert.equal(await self.getByRole("button", { name: "마감 미리보기", exact: true }).count(), 0);
  assert.ok(requests.some(r => r.path.endsWith("periods:close")));
  assert.ok(requests.some(r => r.path.endsWith("periods:reopen")));
  const receipt = { schema_version: "mybee.w80-ca00za9e.browser-component.v1", status: "PASS",
    evidence_level: "ACTUAL_AE_HTTP_AND_OWNER_POSTGRES_COMPONENT_TEST_JWT_NOT_COMPOSE_TLS",
    browser_network_mocks: 0, owner_http_transport: "IN_PROCESS_ASGI_ACTUAL_HANDLERS",
    screenshots, requests, credentials_included: false };
  await writeFile(resolve(evidence, "receipt.json"), JSON.stringify(receipt, null, 2) + "\n", { mode: 0o600 });
  console.log(JSON.stringify({ status: "PASS", screenshots: screenshots.length, evidence_dir: evidence }));
} finally {
  if (browser) await browser.close();
  await server.close();
}
