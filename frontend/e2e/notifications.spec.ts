import { expect, test } from '@playwright/test';
import { signInWithCookie } from './helpers/api';
import { seedMention } from './helpers/seed';

test.describe('notification bell', () => {
  // The poll interval is 30 s and the default assertion timeout is 20 s, so this only passes when
  // the hook fetches once on mount (R9.16, FE-28).
  test('shows the unread count at page load, without waiting for the poll', async ({
    page,
    context,
    baseURL,
  }) => {
    const { recipient } = await seedMention();
    await signInWithCookie(context, baseURL as string, recipient);

    await page.goto('/');

    await expect(page.getByTestId('notification-badge')).toHaveText('1');
  });
});
