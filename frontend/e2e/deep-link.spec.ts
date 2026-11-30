import { expect, test } from '@playwright/test';
import { signInWithCookie } from './helpers/api';
import { seedMention } from './helpers/seed';

test.describe('card deep link (?card=)', () => {
  test('clicking a notification opens the Card Detail Modal', async ({
    page,
    context,
    baseURL,
  }) => {
    const { recipient, boardId, cardId, cardTitle } = await seedMention();
    await signInWithCookie(context, baseURL as string, recipient);
    await page.goto('/');
    await expect(page.getByTestId('notification-badge')).toHaveText('1');

    await page.getByRole('button', { name: 'Notifications' }).click();
    await page.getByRole('link', { name: /mentioned you/ }).click();

    await expect(page).toHaveURL(new RegExp(`/boards/${boardId}\\?card=${cardId}`));
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();
    await expect(dialog).toContainText(cardTitle);
  });

  test('a direct ?card= URL opens the modal and closing it removes the parameter', async ({
    page,
    context,
    baseURL,
  }) => {
    const { owner, boardId, cardId, cardTitle } = await seedMention();
    await signInWithCookie(context, baseURL as string, owner);

    await page.goto(`/boards/${boardId}?card=${cardId}`);

    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();
    await expect(dialog).toContainText(cardTitle);

    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();
    await expect(page).not.toHaveURL(/card=/);

    await page.reload();
    await expect(page.getByText(cardTitle)).toBeVisible();
    await expect(page.getByRole('dialog')).toHaveCount(0);
  });

  test('a search result on the same Board opens the Card, again after it was closed', async ({
    page,
    context,
    baseURL,
  }) => {
    const { owner, boardId, cardTitle } = await seedMention();
    await signInWithCookie(context, baseURL as string, owner);
    await page.goto(`/boards/${boardId}`);

    await page.getByLabel('Search cards').fill('release');
    const result = page.getByRole('link', { name: new RegExp(cardTitle) });
    const dialog = page.getByRole('dialog');

    await result.click();
    await expect(dialog).toBeVisible();
    await expect(dialog).toContainText(cardTitle);

    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();
    await expect(page).not.toHaveURL(/card=/);

    await result.click();
    await expect(dialog).toBeVisible();
  });
});
