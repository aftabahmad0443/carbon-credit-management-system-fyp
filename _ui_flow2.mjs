// Drives the REAL app with Playwright locators: signup -> login -> dashboard -> reload.
export default async function run(page, ui) {
  const report = { steps: [] };
  const stamp = Date.now();
  const email = `ui-${stamp}@example.com`;
  const password = "Password123";

  // ---- Step 1: register a brand new account -------------------------------
  await page.goto("http://localhost:5173/register");
  await page.waitForSelector("input#email", { timeout: 15000 });
  await page.locator("input#fullName").fill("UI Flow Check");
  await page.locator("input#email").fill(email);
  await page.locator("input#password").fill(password);
  await page.locator('button[type="submit"]').click();
  await page.waitForTimeout(2500);
  report.afterRegister = {
    url: page.url(),
    body: (await page.innerText("body")).slice(0, 250),
  };

  // ---- Step 2: login ------------------------------------------------------
  await page.goto("http://localhost:5173/login");
  await page.waitForSelector("input#email", { timeout: 15000 });
  await page.locator("input#email").fill(email);
  await page.locator("input#password").fill(password);
  await page.locator('button[type="submit"]').click();
  await page.waitForTimeout(3500);
  report.afterLoginUrl = page.url();

  const token = await page.evaluate(() =>
    localStorage.getItem("carbon_session_token"),
  );
  report.tokenStored = !!token;
  report.tokenPrefix = token ? token.slice(0, 25) : null;

  // ---- Step 3: what the dashboard actually shows --------------------------
  await page.waitForTimeout(2000);
  const dashText = await page.innerText("body");
  report.dashboardText = dashText.slice(0, 1000);
  report.dashboard = {
    showsUnavailable: dashText.includes("Unavailable"),
    showsConnected: dashText.includes("Connected"),
    showsWelcome: dashText.includes("Welcome"),
  };

  // ---- Step 4: reload with the stored token -------------------------------
  await page.reload();
  await page.waitForTimeout(3500);
  const reloadText = await page.innerText("body");
  report.afterReload = {
    url: page.url(),
    showsUnavailable: reloadText.includes("Unavailable"),
    showsWelcome: reloadText.includes("Welcome"),
    showsLoginForm: reloadText.includes("Sign in"),
  };
  report.afterReloadText = reloadText.slice(0, 600);
  return report;
}
