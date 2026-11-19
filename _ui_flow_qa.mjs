// Drives the real React UI against the real backend: register -> login -> dashboard
export default async function run(page, ui) {
  const email = `ui-${Date.now()}@example.com`;
  const password = "Password123";

  // --- register ---------------------------------------------------------
  await page.goto("http://localhost:5173/register");
  await page.waitForTimeout(1200);
  let snap = await ui.snapshot();

  const inputs = [...snap.matchAll(/@(e\d+) textbox "([^"]*)"/g)];
  const emailRef =
    inputs.find((m) => /email/i.test(m[2]))?.[1] || inputs[0]?.[1];
  const passRefs = inputs
    .filter((m) => /password/i.test(m[2]))
    .map((m) => m[1]);
  if (!emailRef || passRefs.length === 0)
    return { stage: "register.snapshot", snap };

  await ui.fill(emailRef, email);
  for (const ref of passRefs) await ui.fill(ref, password);
  await page.waitForTimeout(300);

  snap = await ui.snapshot();
  const createBtn = snap.match(
    /@(e\d+) button "(Create account|Register|Sign up)"/i,
  );
  if (createBtn) {
    await ui.click(createBtn[1]);
    await page.waitForTimeout(2500);
  }

  // --- login ------------------------------------------------------------
  await page.goto("http://localhost:5173/login");
  await page.waitForTimeout(1200);
  snap = await ui.snapshot();
  const li = [...snap.matchAll(/@(e\d+) textbox "([^"]*)"/g)];
  const lEmail = li.find((m) => /email/i.test(m[2]))?.[1] || li[0]?.[1];
  const lPass = li.find((m) => /password/i.test(m[2]))?.[1] || li[1]?.[1];
  if (!lEmail || !lPass) return { stage: "login.snapshot", snap };

  await ui.fill(lEmail, email);
  await ui.fill(lPass, password);
  const signIn = snap.match(/@(e\d+) button "Sign in"/i);
  if (!signIn) return { stage: "login.button", snap };
  await ui.click(signIn[1]);
  await page.waitForTimeout(3000);

  const bodyText = await page.evaluate(() => document.body.innerText);
  return {
    email,
    landedUrl: page.url(),
    hasDashboardHeading: /Welcome/i.test(bodyText),
    hasMetricLabels: /Predicted emissions|Risk score|Carbon credits/i.test(
      bodyText,
    ),
    bodySnippet: bodyText.slice(0, 400),
  };
}
