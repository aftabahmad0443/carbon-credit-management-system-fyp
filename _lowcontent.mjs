export default async function run(page, ui) {
  const failed = [];
  page.on("response", (r) => {
    if (r.status() >= 400) failed.push({ url: r.url(), status: r.status() });
  });

  await page.locator("input").first().fill("demo.qa00@example.com");
  await page.locator("input[type=password]").first().fill("DemoPassword123");
  await page
    .getByRole("button", { name: /sign in/i })
    .first()
    .click();
  await page.waitForURL("**/dashboard", { timeout: 30000 }).catch(() => {});
  await page.waitForTimeout(2000);

  const out = {};
  for (const path of ["/credits", "/reports", "/assistant"]) {
    await page.goto("http://localhost:5173" + path, {
      waitUntil: "networkidle",
      timeout: 30000,
    });
    await page.waitForTimeout(2500);
    out[path] = (await page.locator("body").innerText())
      .replace(/\n{2,}/g, " | ")
      .slice(0, 900);
  }
  await page.screenshot({
    path: "c:\\Users\\TABI\\Downloads\\FYP_complete_project\\_credits.png",
    fullPage: true,
  });
  return { out, failed };
}

