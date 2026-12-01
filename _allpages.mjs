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

  const pages = [
    ["/emissions", "Emissions"],
    ["/credits", "Credits"],
    ["/reports", "Reports"],
    ["/assistant", "Assistant"],
    ["/profile", "Profile"],
    ["/dashboard", "Dashboard"],
  ];

  const results = [];
  for (const [path, label] of pages) {
    try {
      await page.goto("http://localhost:5173" + path, {
        waitUntil: "networkidle",
        timeout: 30000,
      });
      await page.waitForTimeout(1800);
      const body = await page.locator("body").innerText();
      results.push({
        path,
        ok: body.length > 120,
        chars: body.length,
        h: (await page.locator("h1,h2").allInnerTexts()).slice(0, 4),
        hasErrorText:
          /Failed to fetch|NetworkError|Cannot read|is not a function|undefined is not/i.test(
            body,
          ),
      });
    } catch (e) {
      results.push({ path, error: String(e).slice(0, 200) });
    }
  }

  return { results, failed };
}
