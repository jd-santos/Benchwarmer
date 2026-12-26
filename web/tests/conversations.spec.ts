import { test, expect } from '@playwright/test';
import { startFoundation, type Foundation } from './support/foundation';

let foundation: Foundation;

test.beforeAll(async () => {
	foundation = await startFoundation({ conversations: true });
});

test.afterAll(async () => {
	await foundation?.stop();
});

test('filters, sorts, and groups the table on desktop and restores URL state on Back', async ({
	page
}) => {
	await page.setViewportSize({ width: 1280, height: 900 });
	await page.goto(`${foundation.webUrl}/conversations`);
	const table = page.getByRole('table');
	await expect(table.getByRole('columnheader', { name: 'Last activity' })).toHaveAttribute(
		'aria-sort',
		'descending'
	);

	await page.getByLabel('Group by').selectOption('source');
	await page.getByLabel('Sort by').selectOption('messages_asc');
	await page.getByRole('button', { name: 'Apply' }).click();
	await expect(table).toHaveAccessibleName('Conversations grouped by source');
	const groups = table.locator('th[scope="rowgroup"]');
	await expect(groups).toHaveText(['Synthetic Hermes profile', 'Synthetic Pi profile']);
	await expect(page).toHaveURL(/sort=messages_asc&group=source/);

	const source = page.getByLabel('Source', { exact: true });
	await source.selectOption({ label: 'Synthetic Pi profile' });
	await page.getByRole('button', { name: 'Apply' }).click();
	await expect(groups).toHaveText(['Synthetic Pi profile']);
	await page.goBack();
	await expect(groups).toHaveCount(2);
	await expect(source).toHaveValue('');
	await expect(page.getByLabel('Sort by')).toHaveValue('messages_asc');
});

test('keeps the phone table readable and opens a search hit using the keyboard', async ({
	page
}) => {
	await page.setViewportSize({ width: 375, height: 812 });
	await page.goto(`${foundation.webUrl}/conversations`);
	const query = page.getByRole('searchbox');
	await query.fill('duplicate');
	await query.press('Enter');

	const table = page.getByRole('table');
	await expect(table.getByRole('columnheader')).toHaveText(['Conversation', 'Last activity']);
	const compact = table.locator('.conversation-table__compact').first();
	await expect(compact).toBeVisible();
	const metadata = await compact.ariaSnapshot();
	expect(metadata).toContain('Source:');
	expect(metadata).toContain('Synthetic Pi profile');
	expect(metadata).toMatch(/[0-9]+ messages/);
	const width = await page.evaluate(() => ({
		client: document.documentElement.clientWidth,
		scroll: document.documentElement.scrollWidth
	}));
	expect(width.scroll).toBeLessThanOrEqual(width.client);

	const hit = table.locator('.search-hits a[href*="#"]').first();
	await expect(hit).toBeVisible();
	const href = await hit.getAttribute('href');
	await hit.focus();
	await page.keyboard.press('Enter');
	await expect(page).toHaveURL(new URL(href!, foundation.webUrl).href);
	const anchor = decodeURIComponent(new URL(page.url()).hash.slice(1));
	await expect(
		page.locator('[data-event]').and(page.locator(`[id=${JSON.stringify(anchor)}]`))
	).toBeVisible();
});
