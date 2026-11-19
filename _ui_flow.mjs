// Drives the REAL app: signup -> login -> dashboard -> reload.
// Reports the rendered text, console errors and failed network requests.
export default async function run(page, ui) {
  const report = { steps: [], consoleErrors: [], failedRequests: [] }

  const stamp = Date.now()
  const email = `ui-${stamp}@example.com`
  const password = 'Password123'

  // ---- Step 1: register a brand new account -------------------------------
  await page.goto('http://localhost:5173/register')
  await page.waitForSelector('input#email', { timeout: 15000 })

  const reg = await ui.snapshot()
  report.steps.push({ at: 'register', snapshot: reg })

  await ui.fill('input#email', email)
  await ui.fill('input#password', password)

  const nameBox = await page.$('input#full_name, input#fullName, input[name="full_name"]')
  if (nameBox) await nameBox.fill('UI Flow Check')

  await page.click('button[type="submit"]')
  await page.waitForTimeout(2500)
  report.steps.push({ at: 'after-register', url: page.url(), body: (await page.innerText('body')).slice(0, 400) })

  // ---- Step 2: login ------------------------------------------------------
  await page.goto('http://localhost:5173/login')
  await page.waitForSelector('input#email', { timeout: 15000 })
  await ui.fill('input#email', email)
  await ui.fill('input#password', password)
  await page.click('button[type="submit"]')
  await page.waitForTimeout(3000)

  report.steps.push({ at: 'after-login', url: page.url() })

  const token = await page.evaluate(() => localStorage.getItem('carbon_session_token'))
  report.tokenStored = !!token
  report.tokenPrefix = token ? token.slice(0, 25) : null

  // ---- Step 3: what the dashboard actually shows --------------------------
  await page.waitForTimeout(1500)
  const dashText = await page.innerText('body')
  report.dashboardText = dashText.slice(0, 1200)

  report.dashboard = {
    showsUnavailable: dashText.includes('Unavailable'),
    showsConnected: dashText.includes('Connected'),
    showsWelcome: dashText.includes('Welcome'),
    showsChecking: dashText.includes('Checking'),
  }

  // ---- Step 4: reload with the stored token -------------------------------
  await page.reload()
  await page.waitForTimeout(3000)
  const reloadText = await page.innerText('body')
  report.afterReload = {
    url: page.url(),
    showsUnavailable: reloadText.includes('Unavailable'),
    showsWelcome: reloadText.includes('Welcome'),
    showsLoginForm: reloadText.includes('Sign in'),
  }
  report.afterReloadText = reloadText.slice(0, 900)

  return report
}
