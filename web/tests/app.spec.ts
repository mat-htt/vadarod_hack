import { expect, test, type Page } from '@playwright/test';

const OP = process.env.OPERATOR_TOKEN || 'local-operator';
const SHOTS = 'test-results/screens/';

test.beforeEach(async ({ request }) => {
  const r = await request.post('/api/operator/reset', { headers: { 'X-Operator-Token': OP } });
  expect(r.ok(), 'operator reset (OPERATOR_TOKEN)').toBeTruthy();
});

async function ask(page: Page, text: string) {
  const box = page.getByRole('textbox', { name: /Напишите|Напішыце|Type what/ });
  await box.fill(text);
  await box.press('Enter');
}

test('desktop 1440: живой телефон, поиск → уточнение → повтор → подтверждение кнопкой', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/#/home');
  await expect(page.locator('.device-frame')).toBeVisible();
  await expect(page.locator('.device-frame .balance')).toContainText('BYN');
  await page.screenshot({ path: SHOTS + 'desktop-1440-home.png' });
  await page.locator('.device-frame').getByRole('button', { name: 'Спросить AI' }).click();
  await page.locator('.device-frame').getByRole('button', { name: 'Новый чат' }).click();
  await ask(page, 'Найди мой последний платёж поставщику');
  await page.locator('.chip-btn.opt', { hasText: 'ООО Альфа' }).last().click();
  await expect(page.locator('.card.doc').last()).toContainText('840,50');
  await ask(page, 'повтори его');
  const card = page.locator('.card.confirm').last();
  await expect(card).toContainText('ООО Альфа');
  await expect(card).toContainText('Остаток после');
  await expect(page.locator('.rail.right')).toContainText('POST confirmation');
  await page.screenshot({ path: SHOTS + 'desktop-1440-draft.png' });
  // «да» в чате не отправляет платёж — только кнопка
  await ask(page, 'да');
  await expect(page.locator('.bubble.agent').last()).toContainText(/кнопк/i);
  await card.getByRole('button', { name: /SMS/ }).click();
  await card.getByLabel('SMS', {exact:true}).fill(await card.locator('.sms-notice strong').innerText());
  await card.getByRole('button', { name: 'Подтвердить демо-платёж' }).click();
  await expect(page.getByText(/принят банком/i).first()).toBeVisible();
  await ask(page, 'почему?');
  await expect(page.locator('.card.explanation').last()).toBeVisible();
  await page.screenshot({ path: SHOTS + 'desktop-1440-why.png' });
});

test('mobile 390: полноэкранное приложение, нижняя навигация, оплата пальцем и отмена', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/#/home');
  await expect(page.locator('.device-frame')).toHaveCount(0);
  const nav = page.getByRole('navigation', { name: 'Navigation' });
  for (const n of ['Главная', 'Документы', 'Ассистент', 'Ещё']) await expect(nav.getByRole('button', { name: n })).toBeVisible();
  await page.screenshot({ path: SHOTS + 'mobile-390-home.png' });
  await nav.getByRole('button', { name: 'Ассистент' }).click();
  await page.getByRole('button', { name: 'Новый чат' }).click();
  await ask(page, 'заплати Гамме 500 за материалы');
  const card = page.locator('.card.confirm').last();
  await expect(card).toContainText('500,00');
  await page.screenshot({ path: SHOTS + 'mobile-390-draft.png' });
  await card.getByRole('button', { name: 'Отменить' }).click();
  await expect(page.getByText(/отозван/i).first()).toBeVisible();
});

test('mobile 390: «где мои деньги» показывает, где зависли деньги', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/#/assistant');
  await page.getByRole('button', { name: 'Новый чат' }).click();
  await ask(page, 'где мои деньги?? не пришло!!');
  await expect(page.locator('.bubble.agent').last()).toContainText(/нет|не наш|не вижу/i);
  await page.screenshot({ path: SHOTS + 'mobile-390-where-money.png' });
});

test('ошибки: отрицательная сумма, сбой банка 502 и повтор', async ({ page, request }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/#/assistant');
  await page.getByRole('button', { name: 'Новый чат' }).click();
  await ask(page, 'переведи Альфе -50');
  await expect(page.locator('.card.error').last()).toContainText('INVALID_AMOUNT');
  await request.post('/api/operator/fail-next', { headers: { 'X-Operator-Token': OP }, data: { status: 502 } });
  await ask(page, 'какой баланс?');
  const err = page.locator('.card.error').last();
  await expect(err).toContainText('BANK_UNAVAILABLE');
  await expect(err).not.toContainText('Traceback');
  await err.getByRole('button').first().click();
  await expect(page.locator('.card.list').last()).toContainText('BYN');
});

test('язык: BE/RU/EN без сброса чата, атрибут lang', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/#/assistant');
  await page.getByRole('button', { name: 'Новый чат' }).first().click();
  await ask(page, 'Хватит ли денег до конца месяца?');
  await expect(page.locator('.card.forecast').last()).toBeVisible();
  await page.getByRole('radio', { name: 'BE' }).click();
  await expect(page.locator('html')).toHaveAttribute('lang', 'be-BY');
  await expect(page.locator('.card.forecast').last()).toBeVisible();
  await expect(page.locator('.tabbar')).toContainText('Галоўная');
  await page.getByRole('radio', { name: 'EN' }).click();
  await expect(page.locator('html')).toHaveAttribute('lang', 'en');
  await ask(page, 'Where is my money?');
  await expect(page.locator('.bubble.agent').last()).toContainText(/money/i);
  await page.getByRole('radio', { name: 'RU' }).click();
  await expect(page.locator('html')).toHaveAttribute('lang', 'ru-BY');
});

test('320px: нет горизонтального переполнения', async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 640 });
  for (const tab of ['home', 'documents', 'assistant', 'more']) {
    await page.goto('/#/' + tab);
    await page.waitForTimeout(500);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, tab).toBeLessThanOrEqual(0);
  }
  await page.goto('/#/home');
  await page.waitForTimeout(500);
  await page.screenshot({ path: SHOTS + 'mobile-320-home.png' });
});

test('1024: телефон без правой панели', async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 768 });
  await page.goto('/#/home');
  await expect(page.locator('.device-frame')).toBeVisible();
  await page.screenshot({ path: SHOTS + 'desktop-1024.png' });
});

test('офлайн: запись заблокирована, есть «Повторить подключение»', async ({ page, context }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/#/assistant');
  await context.setOffline(true);
  await page.evaluate(() => window.dispatchEvent(new Event('offline')));
  await expect(page.getByRole('button', { name: /Повторить подключение/ })).toBeVisible();
  await page.getByRole('textbox').fill('заплати Гамме 10');
  await expect(page.getByRole('button', { name: 'Отправить' })).toBeDisabled();
  await context.setOffline(false);
});

test('PWA: manifest, иконки, service worker', async ({ request }) => {
  const m = await (await request.get('/manifest.webmanifest')).json();
  expect(m.display).toBe('standalone');
  expect(m.start_url).toContain('/#/home');
  for (const i of m.icons) expect((await request.get(i.src)).ok()).toBeTruthy();
  expect((await request.get('/sw.js')).ok()).toBeTruthy();
});

test('оператор: без токена — отказ', async ({ request }) => {
  expect((await request.post('/api/operator/reset')).status()).toBe(401);
});

test('правило из справочника создаётся и явно активируется',async ({page})=>{
  await page.setViewportSize({width:390,height:844}); await page.goto('/#/more/rules');
  const dialog=page.getByRole('dialog'); const config=dialog.locator('.rule-config');
  await config.locator('select[name=counterpartyId]').selectOption('CP-001');
  await config.locator('input[name=amount]').fill('2.34'); await config.locator('input[name=purpose]').fill('Проверка расписания');
  await config.locator('input[name=startDate]').fill('2027-12-01'); await config.getByRole('button',{name:'Сохранить правило'}).click();
  const rule=dialog.locator('.card.rule').filter({hasText:'Проверка расписания'});
  await expect(rule).toContainText('pending'); await rule.getByRole('button').click(); await expect(rule).toContainText('active');
});

test('реквизиты остаются открыты, отдельное копирование, PDF и тема', async ({page,context}) => {
  await context.grantPermissions(['clipboard-read','clipboard-write']);
  await page.setViewportSize({width:390,height:844}); await page.goto('/#/home');
  await page.getByRole('button',{name:'Реквизиты',exact:true}).click();
  const sheet=page.getByRole('dialog'); await expect(sheet).toBeVisible();
  await sheet.getByRole('button',{name:/IBAN/}).click();
  expect(await page.evaluate(()=>navigator.clipboard.readText())).toMatch(/^BY[A-Z0-9]+$/);
  await page.waitForTimeout(3600); await expect(sheet).toBeVisible(); await page.keyboard.press('Escape');
  await page.getByRole('button',{name:'Выписка',exact:true}).click();
  const download=page.waitForEvent('download'); await page.getByRole('button',{name:'PDF',exact:true}).click();
  expect((await download).suggestedFilename()).toMatch(/\.pdf$/); await page.keyboard.press('Escape');
  await page.locator('.demo-tools summary').click(); await page.getByRole('button',{name:'Тёмная тема'}).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme','dark');
});

test('частый платёж можно сохранить и открыть как новый черновик', async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  await page.goto('/#/assistant');
  await ask(page,'Оплати Гамме 25 за материалы');
  const confirm = async () => {
    const card = page.locator('.card.confirm').last();
    await card.getByRole('button',{name:/SMS/}).click();
    await card.getByLabel('SMS',{exact:true}).fill(await card.locator('.sms-notice strong').innerText());
    await card.getByRole('button',{name:'Подтвердить демо-платёж'}).click();
  };
  await confirm();
  await expect(page.locator('.template-offer')).toHaveCount(1);
  await ask(page,'оплати ещё раз');
  await expect(page.getByText(/Повторю документ/)).toBeVisible();
  await confirm();
  const offer = page.locator('.template-offer').last();
  await expect(offer).toContainText('Вы уже подтверждали такой платёж');
  await offer.locator('summary').click();
  await offer.getByRole('textbox').fill('Материалы · Гамма');
  await offer.getByRole('button',{name:'Сохранить как шаблон'}).click();
  await expect(offer.getByRole('status')).toContainText('Шаблон сохранён');
  await page.goto('/#/more/templates');
  await page.getByRole('button',{name:'Подготовить черновик'}).click();
  await expect(page).toHaveURL(/#\/assistant/);
  await expect(page.getByText(/Беру заготовку/)).toBeVisible();
  await expect(page.locator('.card.confirm').last()).toContainText('25,00');
});
