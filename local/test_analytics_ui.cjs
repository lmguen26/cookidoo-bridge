const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');

async function main() {
  const fixture = String.raw`
import pathlib, sys, tempfile
from http.server import ThreadingHTTPServer
sys.path.insert(0, "local")
import analytics_dashboard as dashboard
import family_memory as memory

with tempfile.TemporaryDirectory() as tmp:
    db = memory.initialize(pathlib.Path(tmp) / "family.sqlite3")
    recipes = [{"id": "r1", "kind": "official", "title": "Soupe synthétique"},
               {"id": "r2", "kind": "official", "title": "Mouture du café"},
               {"id": "r3", "kind": "official", "title": "Salade synthétique"}]
    days = ["2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04"]
    entries = [recipes, recipes, [], []]
    memory.import_calendar(db, {"days": [{"date": day, "known": i != 2, "entries": entries[i]}
                           for i, day in enumerate(days)]}, days)
    with ThreadingHTTPServer(("127.0.0.1", 0), dashboard.handler(db)) as server:
        port = server.server_address[1]
        server.RequestHandlerClass = dashboard.handler(db, port)
        print(port, flush=True)
        import threading
        reader = threading.Thread(target=lambda: (sys.stdin.read(), server.shutdown()), daemon=True)
        reader.start()
        server.serve_forever()
`;
  const server = spawn('python', ['-B', '-c', fixture], { stdio: ['pipe', 'pipe', 'inherit'] });
  const exited = once(server, 'exit');
  let browser;
  try {
    const port = await Promise.race([
      once(server.stdout, 'data').then(([output]) => Number(output.toString().trim())),
      exited.then(([code]) => { throw new Error('Fixture exited before startup: ' + code); }),
    ]);
    assert.ok(Number.isInteger(port) && port > 0);
    browser = await chromium.launch({ headless: true });
    const page = await browser.newPage({ viewport: { width: 390, height: 844 } });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto('http://127.0.0.1:' + port);
    await page.getByText('Analyse terminée.').waitFor();
    assert.equal(await page.locator('.cell.unknown').count(), 1);
    assert.equal(await page.locator('.cell.active').count(), 2);
    assert.equal(await page.locator('.cell.empty').count(), 1);
    await page.getByText('Associations de recettes').locator('..').getByText('Salade synthétique').waitFor();
    await page.getByText('Saisonnalité — mois agrégés').locator('..').getByText('01', { exact: true }).waitFor();
    await page.getByRole('button', { name: 'Confirmer technique' }).click();
    await page.getByText('Règles enregistrées').locator('..').getByText('r2', { exact: true }).waitFor();
    await page.getByLabel('Début', { exact: true }).last().fill('2024-01-02');
    await page.getByLabel('Fin', { exact: true }).fill('2024-01-02');
    await page.getByLabel('Motif').fill('Absence synthétique');
    await page.getByRole('button', { name: "Exclure de l'analyse" }).click();
    await page.locator('.cell.atypical').waitFor();
    assert.equal(await page.locator('.cell.active').count(), 1);
    if (await page.locator('#plan').count()) {
      await page.locator('#plan-start').fill('2024-01-08');
      await page.locator('#horizon').selectOption('30');
      await page.getByRole('button', { name: 'Générer' }).click();
      await page.getByText('Scénarios calculés.').waitFor();
      assert.equal(await page.locator('#scenarios details').count(), 3);
      assert.equal(await page.locator('#scenarios details').first().locator('tr').count(), 31);
      await page.getByRole('button', { name: 'Verrouiller', exact: true }).first().click();
      await page.getByRole('button', { name: 'Déverrouiller', exact: true }).waitFor();
      for (const box of await page.locator('#scenarios details').all()) {
        assert.equal(await box.getByRole('button', { name: 'Déverrouiller', exact: true, includeHidden: true }).count(), 1);
      }
      await page.getByRole('button', { name: 'Choisir Continuité' }).click();
      await page.getByText('Plan enregistré localement.').waitFor();
      await page.getByText('Plan local enregistré').waitFor();
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    }
    assert.deepEqual(errors, []);
    console.log('PASS: calendrier thermique, associations, saisonnalité, exclusions et tableau mobile');
  } finally {
    if (browser) await browser.close();
    server.stdin.end();
    const [code] = await exited;
    assert.equal(code, 0);
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
