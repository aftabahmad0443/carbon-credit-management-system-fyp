// Full UI drive: register via API, log in through the UI, run a prediction via the real form.
export default async function run(page, ui) {
  const email = `uiflow-${Date.now()}@example.com`;
  const password = "Password123";

  // Register through the real API (same account the UI will log into).
  const reg = await page.evaluate(
    async ({ email, password }) => {
      const r = await fetch("http://127.0.0.1:8012/auth/signup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password, full_name: "UI Flow" }),
      });
      return r.status;
    },
    { email, password },
  );

  await page.goto("http://localhost:5173/login");
  await page.waitForTimeout(1500);
  let snap = await ui.snapshot();
  const fields = [...snap.matchAll(/@(e\d+) textbox "([^"]*)"/g)];
  const emailRef = fields.find((m) => /email/i.test(m[2]))?.[1];
  const passRef = fields.find((m) => /password/i.test(m[2]))?.[1];
  await ui.fill(emailRef, email);
  await ui.fill(passRef, password);
  const signIn = (await ui.snapshot()).match(/@(e\d+) button "Sign in"/i);
  await ui.click(signIn[1]);
  await page.waitForTimeout(3000);

  const afterLogin = await page.evaluate(() => document.body.innerText);

  // Navigate to the Emissions & AI page and submit the real form.
  await page.goto("http://localhost:5173/emissions");
  await page.waitForTimeout(1500);
  const emissionsSnap = await ui.snapshot();
  const submit = emissionsSnap.match(/@(e\d+) button "Predict emissions"/i);
  if (submit) {
    await ui.click(submit[1]);
    await page.waitForTimeout(3500);
  }
  const emissionsText = await page.evaluate(() => document.body.innerText);

  return {
    registerHttp: reg,
    landeAfterLogin: /Welcome/i.test(afterLogin),
    dashboardMetricsShown:
      /Predicted emissions|Risk score|Carbon credits/i.test(afterLogin),
    predictionSubmitted: !!submit,
    showsPredictedValue: /Predicted emissions[\s\S]{0,80}\d/.test(
      emissionsText,
    ),
    predictionModelShown: /xgboost|random_forest|\.pkl/i.test(emissionsText),
    emissionsSnippet: emissionsText.slice(0, 700),
  };
}
