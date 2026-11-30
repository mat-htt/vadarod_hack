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
  await page.getByRole('button', { name, exact: true }).click();
  await expect(page.getByRole('button', { name: 'Переключить роль' })).toHaveText(name);
}

test('баланс, выписка и крупнейшие плательщики', async ({ page }) => {
  await open(page);
  await page.getByRole('button', { name: 'Проверить баланс' }).click();
  await expect(page.getByText('На основном расчётном счёте доступно')).toBeVisible();
  await send(page, 'Покажи выписку за неделю');
  await expect(page.getByRole('list', { name: 'Операции' })).toBeVisible();
  await send(page, 'Кто больше всех платит за неделю?');
  await expect(page.getByRole('list', { name: 'Крупнейшие плательщики' })).toContainText('ООО Формат');
});

test('выбор из однофамильцев, смена ролей и явное подтверждение', async ({ page }) => {
  await open(page);
  await page.getByRole('button', { name: 'Оплатить контрагенту' }).click();
  await expect(page.getByText('Найдено несколько совпадений')).toBeVisible();
  await page.getByRole('button', { name: /ИП Сидоров Александр/ }).click();
  await expect(page.getByRole('button', { name: 'Подтвердить', exact: true })).toBeVisible();
  await role(page, 'Администратор');
  await page.getByRole('button', { name: 'Открыть трассировку' }).click();
  await expect(page.getByRole('complementary', { name: 'Трассировка' })).toContainText('search_counterparty');
  await role(page, 'Предприниматель');
  await expect(page.getByRole('button', { name: 'Администрирование' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Подтвердить', exact: true }).click();
  await expect(page.getByText('Платёж выполнен.')).toBeVisible();
  await expect(page.getByText('Проведено', { exact: true })).toBeVisible();
});

test('пакет с минимальным остатком, нехватка средств и отказ банка', async ({ page }) => {
  await open(page);
  await page.getByRole('button', { name: 'Оплатить пакет' }).click();
  await expect(page.getByText('Минимальный остаток')).toBeVisible();
  await expect(page.getByText(/9.000,00/)).toBeVisible();
  await page.getByRole('button', { name: 'Подтвердить', exact: true }).click();
  await expect(page.getByText('Пакет выполнен.')).toBeVisible();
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
  await page.getByRole('button', { name: 'Примеры запросов' }).click();
  await page.getByRole('button', { name: 'Расходы по категориям' }).click();
  await expect(page.locator('.chart-track')).not.toHaveCount(0);
  await role(page, 'Администратор');
  await page.getByRole('button', { name: 'Администрирование' }).click();
  await expect(page.getByRole('heading', { name: 'Журнал аудита' })).toBeVisible();
  await page.getByRole('button', { name: 'Открыть трассировку' }).click();
  await page.locator('.trace-desktop summary').first().click();
  await expect(page.locator('.trace-desktop').getByText('Аргументы', { exact: true }).first()).toBeVisible();
  await expect(page.locator('.status-success').first()).toHaveCSS('color', 'rgb(68, 68, 68)');
  await page.screenshot({ path: testInfo.outputPath('admin.png'), animations: 'disabled' });
  const denied = await page.evaluate(() => {
    const properties = ['color', 'backgroundColor', 'borderTopColor', 'outlineColor', 'fill', 'stroke',
      'accentColor', 'backgroundImage', 'boxShadow', 'textShadow', 'scrollbarColor'];
    const green = (str: string) => Array.from(str.matchAll(/rgba?\((\d+),\s*(\d+),\s*(\d+)/g))
      .some(([, red, green, blue]) => Number(green) > Number(red) + 5 && Number(green) > Number(blue) + 5);
    return Array.from(document.querySelectorAll('body *')).flatMap((element) => {
      const styles = getComputedStyle(element);
      return properties.filter((property) => green(styles[property as keyof CSSStyleDeclaration] as string))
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

test('на ширине 375 пикселей trace открывается нижней панелью', async ({ page }, testInfo) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await open(page);
  await page.screenshot({ path: testInfo.outputPath('mobile.png'), animations: 'disabled' });
  await send(page, 'Оплати ООО Вектор 100 рублей');
  await expect(page.getByRole('region', { name: 'Карточка платежа' })).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375);
  await page.screenshot({ path: testInfo.outputPath('mobile-payment.png'), animations: 'disabled' });
  await role(page, 'Администратор');
  await page.getByRole('button', { name: 'Открыть трассировку' }).click();
  const sheet = page.getByRole('dialog', { name: 'Трассировка' });
  await expect(sheet).toBeVisible();
  const bounds = await sheet.boundingBox();
  expect(bounds && Math.round(bounds.y + bounds.height)).toBe(812);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(375);
  await page.screenshot({ path: testInfo.outputPath('mobile-trace.png'), animations: 'disabled' });
  await page.keyboard.press('Escape');
  await expect(sheet).not.toBeVisible();
});
