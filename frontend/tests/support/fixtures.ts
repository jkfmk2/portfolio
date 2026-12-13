import { test as base, expect } from "@playwright/test";

export interface Seed {
  broker: number;
  bank: number;
  usd: number;
  instrument: number;
}

export const test = base.extend<{ seed: Seed }>({
  seed: [async ({ request }, use) => {
    const health = await request.get("http://127.0.0.1:5012/__e2e/health");
    expect(await health.json()).toEqual({ suite: "portfolio-e2e" });
    const response = await request.post("http://127.0.0.1:5012/__e2e/reset", {
      headers: { "X-E2E-Token": process.env.PORTFOLIO_E2E_TOKEN! },
    });
    expect(response.ok()).toBeTruthy();
    await use(await response.json() as Seed);
  }, { auto: true }],
});

export { expect };
