export default async function run(page, ui) {
  const failed = [];
  page.on("response", (r) => {
    if (r.status() >= 400) failed.push({ url: r.url(), status: r.status() });
  });
  page.on("requestfailed", (r) =>
    failed.push({ url: r.url(), error: r.failure()?.errorText }),
  );

  // Already on the sign-in page after navigation.
  let snap = await ui.snapshot();

  // Fill by locating inputs through Playwright directly (refs may shift).
  await page.locator("input").first().fill("demo.qa00@example.com");
  await page.locator("input[type=password]").first().fill("DemoPassword123");
  await page
    .getByRole("button", { name: /sign in/i })
    .first()
    .click();

  // Wait for navigation away from login.
  await page
    .waitForURL((u) => !/login|\/$/.test(new URL(u).pathname), {
      timeout: 30000,
    })
    .catch(() => {});
  await page.waitForTimeout(2500);

  const afterUrl = page.url();
  const afterBody = (await page.locator("body").innerText()).slice(0, 700);
  const headings = await page.locator("h1,h2,h3,h4").allInnerTexts();

  return { afterUrl, headings, bodyStart: afterBody, failed };
}
