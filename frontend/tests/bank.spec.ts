import { expect, test, type Page } from '@playwright/test';

async function open(page: Page) {
  await page.goto('/');
  await expect(page.getByRole('button', { name: 'Переключить роль' })).toBeEnabled();
}

async function newChat(page: Page) {
  await page.getByRole('button', { name: 'Новый диалог' }).click();
}

async function send(page: Page, text: string) {
  await page.getByRole('textbox', { name: 'Сообщение ассистенту' }).fill(text);
  await page.getByRole('button', { name: 'Отправить' }).click();
}

async function role(page: Page, name: string) {
  await page.getByRole('button', { name: 'Переключить роль' }).click();
  await page.getByRole('option', { name, exact: true }).click();
  await expect(page.getByRole('button', { name: 'Переключить роль' })).toHaveText(name);
}

test('баланс, выписка и крупнейшие плательщики', async ({ page }, testInfo) => {
  await open(page);
  const rail = page.getByRole('complementary', { name: 'Сведения о счёте' });
  await expect(rail.getByRole('list', { name: 'Недавние операции по счёту' }).getByRole('listitem')).toHaveCount(4);
  const nav = page.getByRole('navigation', { name: 'Рабочее пространство' });
  await expect(nav.getByRole('button', { name: 'Настройки' })).toBeVisible();
  const frame = await page.locator('.device-frame').boundingBox();
  const chat = await page.locator('.main-panel').boundingBox();
  const details = await rail.boundingBox();
  const navigation = await nav.boundingBox();
  expect(frame && frame.width > 350 && frame.width < 460 && Math.abs(frame.x + frame.width / 2 - 720) < 1).toBe(true);
  expect(frame && chat && details && navigation && frame.x + frame.width < details.x
    && chat.x >= frame.x && navigation.y >= chat.y + chat.height
    && navigation.x + navigation.width <= frame.x + frame.width).toBe(true);
  await expect(page.locator('.device-camera')).toBeVisible();
  await expect(rail).toHaveCSS('backdrop-filter', /blur/);
  await expect(rail.getByRole('progressbar', { name: 'Выполнено шагов' })).toHaveAttribute('aria-valuenow', '0');
  await expect(page.locator('.app-shell')).toHaveCSS('color-scheme', 'dark');
  await expect(page.locator('.fiber-canvas[data-renderer]')).toBeVisible();
  expect(await (await page.request.get('/api/health')).json()).toEqual({ status: 'ok' });
  await expect(page.locator('.composer-dock img')).toHaveCount(0);
  await page.screenshot({ path: testInfo.outputPath('desktop-welcome.png'), animations: 'disabled' });
  await page.getByRole('button', { name: 'Проверить баланс' }).click();
  await expect(page.getByText('На основном расчётном счёте доступно')).toBeVisible();
  await send(page, 'Покажи выписку за неделю');
  await expect(page.getByRole('list', { name: 'Операции', exact: true })).toBeVisible();
  await send(page, 'Кто больше всех платит за неделю?');
  await expect(page.getByRole('list', { name: 'Крупнейшие плательщики' })).toContainText('ООО Формат');
  await expect(rail.getByRole('progressbar', { name: 'Выполнено шагов' })).toHaveAttribute('aria-valuenow', '3');
  const history = page.getByRole('button', { name: 'История диалогов' });
  await history.click();
  const sheet = page.getByRole('dialog', { name: 'История диалогов' });
  await expect(sheet.getByText('Сколько на расчётном счёте?')).toBeVisible();
  const sheetBounds = await sheet.boundingBox();
  expect(frame && sheetBounds && sheetBounds.x >= frame.x && sheetBounds.y + sheetBounds.height <= frame.y + frame.height).toBe(true);
  await page.keyboard.press('Escape');
  await expect(history).toBeFocused();
});

test('выбор из однофамильцев, смена ролей и явное подтверждение', async ({ page }) => {
  await open(page);
  await page.getByRole('button', { name: 'Оплатить контрагенту' }).click();
  await expect(page.getByText('Найдено несколько совпадений')).toBeVisible();
  await page.getByRole('button', { name: /ИП Сидоров Александр/ }).click();
  await expect(page.getByRole('button', { name: 'Подтвердить', exact: true })).toBeVisible();
  await role(page, 'Администратор');
  await expect(page.getByRole('complementary', { name: 'Трассировка' })).toContainText('search_counterparty');
  await role(page, 'Предприниматель');
  await expect(page.getByRole('button', { name: 'Администрирование' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Подтвердить', exact: true }).click();
  await expect(page.getByText('Платёж выполнен.')).toBeVisible();
  await expect(page.getByRole('region', { name: 'Карточка платежа' }).last().getByText('Проведено', { exact: true })).toBeVisible();
});

test('пакет с минимальным остатком, нехватка средств и отказ банка', async ({ page }, testInfo) => {
  await open(page);
  await page.getByRole('button', { name: 'Оплатить пакет' }).click();
  const batch = page.getByRole('region', { name: 'Карточка пакета' });
  await expect(batch.getByText('Минимальный остаток')).toBeVisible();
  await expect(batch.getByText(/9.000,00/)).toBeVisible();
  const steps = batch.getByRole('list', { name: 'Шаги операции' });
  await expect(steps.getByRole('listitem')).toHaveCount(4);
  await expect(steps.locator('.step-done')).toHaveCount(2);
  await expect(steps.locator('.step-pending')).toHaveCount(2);
  const rail = page.getByRole('complementary', { name: 'Сведения о счёте' });
  await expect(rail.getByRole('heading', { name: 'Детали операции' })).toBeVisible();
  await expect(rail.getByRole('heading', { name: 'Ход выполнения' })).toBeVisible();
  const progress = rail.getByRole('progressbar', { name: 'Выполнено шагов' });
  await expect(progress).toHaveAttribute('aria-valuenow', '2');
  await expect(rail.getByText('Требуется подтверждение')).toBeVisible();
  await batch.getByText('Реквизиты и суммы').click();
  await expect(batch.getByText(/УНП [0-9]/).first()).toBeVisible();
  await batch.getByText('Реквизиты и суммы').click();
  await page.screenshot({ path: testInfo.outputPath('desktop-action.png'), animations: 'disabled' });
  await page.getByRole('button', { name: 'Подтвердить', exact: true }).click();
  await expect(page.getByText('Пакет выполнен.')).toBeVisible();
  await expect(batch.last().locator('.step-done')).toHaveCount(4);
  await expect(progress).toHaveAttribute('aria-valuenow', '4');
  await newChat(page);
  await send(page, 'Оплати ООО Вектор 20 000 рублей');
  await expect(page.getByText('Для платежа не хватает')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Подтвердить', exact: true })).toHaveCount(0);
  await newChat(page);
  await send(page, 'Оплати ООО Стоп Сервис 100 рублей');
  await page.getByRole('button', { name: 'Подтвердить', exact: true }).click();
  await expect(page.getByText('Банк отклонил операцию. Списаний нет.')).toBeVisible();
});

test('молчание, отказ, неизвестный получатель и неверный УНП', async ({ page }) => {
  await open(page);
  await send(page, 'Оплати ООО Вектор 100 рублей');
  await expect(page.getByRole('button', { name: 'Подтвердить', exact: true })).toBeVisible();
  const prior = await page.locator('.balance').innerText();
  await page.reload();
  await expect(page.getByRole('button', { name: 'Подтвердить', exact: true })).toBeVisible();
  await send(page, 'нет');
  await expect(page.getByText('Операция отменена пользователем. Черновик сохранён.')).toBeVisible();
  await expect(page.locator('.balance')).toHaveText(prior);
  await newChat(page);
  await send(page, 'Оплати ООО Полярная Звезда 100 рублей');
  await expect(page.getByText('Контрагент не найден.')).toBeVisible();
  await page.getByRole('button', { name: 'Отменить подготовку' }).click();
  await send(page, 'Оплати 100 рублей УНП 111111111');
  await expect(page.getByText('Проверьте УНП:')).toBeVisible();
});

test('аналитика и доступные состояния без зелёных цветов', async ({ page }, testInfo) => {
  await open(page);
  await page.screenshot({ path: testInfo.outputPath('desktop.png'), animations: 'disabled' });
  await role(page, 'Администратор');
  await page.getByRole('button', { name: 'Примеры запросов' }).click();
  await page.getByRole('button', { name: 'Расходы по категориям' }).click();
  await expect(page.locator('.chart-track')).not.toHaveCount(0);
  await expect(page.locator('.chart-track > span').first()).toHaveCSS('background-color', 'rgb(216, 9, 87)');
  await page.getByRole('button', { name: 'Администрирование' }).click();
  await expect(page.getByRole('heading', { name: 'Журнал аудита' })).toBeVisible();
  const trace = page.getByRole('complementary', { name: 'Трассировка' });
  const timedCall = trace.locator('summary').filter({ hasText: 'get_spending_categories' }).first();
  await expect(timedCall).toContainText('мс');
  await timedCall.click();
  await expect(trace.locator('details[open]').getByRole('heading', { name: 'Аргументы', exact: true })).toBeVisible();
  await expect(trace.locator('.status-done').first()).toHaveCSS('color', 'rgb(255, 121, 172)');
  const switcher = page.getByRole('switch', { name: 'Работа ассистента' });
  await expect(switcher).toBeChecked();
  await switcher.click();
  await expect(switcher).not.toBeChecked();
  await switcher.click();
  await expect(switcher).toBeChecked();
  await page.screenshot({ path: testInfo.outputPath('admin.png'), animations: 'disabled' });
  const denied = await page.evaluate(() => {
    const properties = ['color', 'backgroundColor', 'borderTopColor', 'outlineColor', 'fill', 'stroke',
      'accentColor', 'backgroundImage', 'boxShadow', 'textShadow', 'scrollbarColor'];
    const forbiddenHue = (str: string) => Array.from(str.matchAll(/rgba?\((\d+),\s*(\d+),\s*(\d+)/g))
      .some(([, r, g, b]) => {
        const [red, green, blue] = [Number(r), Number(g), Number(b)];
        const high = Math.max(red, green, blue);
        const delta = high - Math.min(red, green, blue);
        if (delta < 10) return false;
        const hue = 60 * (high === red ? (green - blue) / delta : high === green ? (blue - red) / delta + 2 : (red - green) / delta + 4);
        return hue >= 59 && hue <= 192;
      });
    return Array.from(document.querySelectorAll('body *')).flatMap((element) => {
      const styles = getComputedStyle(element);
      return properties.filter((property) => forbiddenHue(styles[property as keyof CSSStyleDeclaration] as string))
        .map((property) => [element.tagName, property]);
    });
  });
  expect(denied).toEqual([]);
  await expect(page.locator('select, input[type=checkbox], input[type=range]')).toHaveCount(0);
});

test('правило с расписанием требует подтверждения отдельно от платежа', async ({ page }) => {
  await open(page);
  const prior = await page.locator('.balance').innerText();
  await page.getByRole('button', { name: 'Настройки', exact: true }).click();
  await page.getByRole('button', { name: 'Правило', exact: true }).click();
  await page.getByLabel('Контрагент', { exact: true }).fill('ООО Вектор');
  await page.getByLabel('Сумма, BYN').fill('12,50');
  await page.getByLabel('Назначение').fill('Демо правило');
  await page.getByRole('button', { name: 'Подготовить правило' }).click();
  const rule = page.locator('.recurring-list li').filter({ hasText: 'Демо правило' }).last();
  await expect(rule.getByText('Ожидает подтверждения')).toBeVisible();
  await rule.getByRole('button', { name: 'Подтвердить правило' }).click();
  await rule.getByRole('button', { name: 'Открыть черновик' }).click();
  await expect(page.getByRole('button', { name: 'Подтвердить', exact: true })).toBeVisible();
  await expect(page.locator('.balance')).toHaveText(prior);
});

test('чёрные настройки, выбор налога с клавиатуры и видимый фокус', async ({ page }, testInfo) => {
  await open(page);
  const quick = page.getByRole('button', { name: 'Проверить баланс' });
  await quick.hover();
  await expect(quick).toHaveCSS('background-color', 'rgb(34, 18, 25)');
  await page.getByRole('button', { name: 'Настройки', exact: true }).click();
  await expect(page.locator('.settings-column .admin-card')).toHaveCount(2);
  for (const card of await page.locator('.settings-column .admin-card').all()) {
    await expect(card).toHaveCSS('background-color', 'rgb(13, 13, 13)');
  }
  await page.screenshot({ path: testInfo.outputPath('desktop-settings.png'), animations: 'disabled' });
  const settings = page.getByRole('button', { name: 'Тип расчёта налога' });
  await expect(settings).toHaveCSS('background-color', 'rgb(9, 9, 9)');
  await settings.focus();
  await settings.press('ArrowDown');
  const option = page.getByRole('option', { name: /С прибыли/ });
  await expect(option).toBeVisible();
  await page.keyboard.press('End');
  await expect(option).toBeFocused();
  await expect(option).toHaveCSS('outline-color', 'rgb(255, 121, 172)');
  await page.keyboard.press('Enter');
  await expect(settings).toHaveText(/С прибыли/);
});

for (const [width, height] of [[375, 812], [390, 844], [768, 1024]]) {
  test('мобильная сетка, ввод и панели при ширине ' + width, async ({ page }, testInfo) => {
    await page.setViewportSize({ width, height });
    await open(page);
    const navigation = page.getByRole('navigation', { name: 'Рабочее пространство' });
    await expect(navigation).toBeVisible();
    await expect(page.locator('.device-camera')).toHaveCount(1);
    if (width < 768) {
      await expect(page.locator('.device-camera')).toBeHidden();
      await expect(page.locator('.main-panel')).toHaveCSS('width', width + 'px');
    } else {
      await expect(page.locator('.device-camera')).toBeVisible();
      await expect(page.locator('.device-frame')).toHaveCSS('width', '456px');
    }
    await page.screenshot({ path: testInfo.outputPath('mobile-welcome.png'), animations: 'disabled' });
    await navigation.getByRole('button', { name: 'История диалогов' }).click();
    const nav = page.getByRole('dialog', { name: 'История диалогов' });
    await expect(nav.getByRole('button', { name: 'Новый диалог' })).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(nav).not.toBeVisible();
    await send(page, 'Оплати ООО Вектор 100 рублей');
    const payment = page.getByRole('region', { name: 'Карточка платежа' });
    await expect(payment.getByRole('heading', { name: 'Цепочка действий' })).toBeVisible();
    await expect(payment.getByRole('button', { name: 'Подтвердить', exact: true })).toBeEnabled();
    const composer = await page.locator('.composer').boundingBox();
    await expect(page.locator('.composer-dock img')).toHaveCount(0);
    const screen = await page.locator('.device-screen').boundingBox();
    expect(screen && composer && composer.width > screen.width * .9).toBe(true);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    await page.screenshot({ path: testInfo.outputPath('mobile-action.png'), animations: 'disabled' });
    const detailTrigger = page.getByRole('button', { name: 'Открыть бизнес-счёт' });
    await detailTrigger.click();
    const account = page.getByRole('dialog', { name: 'Сведения о счёте' });
    await expect(account.getByRole('heading', { name: 'Детали операции' })).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(account).not.toBeVisible();
    await expect(detailTrigger).toBeFocused();
    if (width === 390) {
      await page.getByRole('textbox', { name: 'Сообщение ассистенту' }).focus();
      await page.setViewportSize({ width, height: 480 });
      await expect.poll(async () => {
        const box = await page.locator('.composer').boundingBox();
        return box ? box.y + box.height <= 480 : false;
      }).toBe(true);
      await page.setViewportSize({ width, height });
      await payment.getByRole('button', { name: 'Подтвердить', exact: true }).click();
      await expect(page.getByText('Платёж выполнен.')).toBeVisible();
      await detailTrigger.click();
      await expect(account.getByRole('progressbar', { name: 'Выполнено шагов' })).toHaveAttribute('aria-valuenow', '4');
      await page.keyboard.press('Escape');
    }
    await role(page, 'Администратор');
    await page.getByRole('button', { name: 'Открыть трассировку' }).click();
    const sheet = page.getByRole('dialog', { name: 'Трассировка' });
    await expect(sheet).toBeVisible();
    await expect.poll(async () => {
      const bounds = await sheet.boundingBox();
      return bounds && Math.round(bounds.y + bounds.height);
    }).toBe(Math.round(screen!.y + screen!.height));
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    await page.screenshot({ path: testInfo.outputPath('mobile-trace.png'), animations: 'disabled' });
    await page.keyboard.press('Escape');
    await expect(sheet).not.toBeVisible();
  });
}
