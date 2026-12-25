#!/usr/bin/env node
// Browser smoke for Drive sharing. Run only against a throwaway server with:
//   --shr /links -a u1:pw1 -a u2:pw2 -v /path/to/fixture:pub:r:r,u2:rwmd,u1
// Fixture: pub contains `reports & notes/sub/inside.txt` and `single # file.txt`.
//   node scripts/test/drive-share-smoke.js http://127.0.0.1:3923
// Leaves synthetic links in the scratch share DB. See drive-smoke.js for Playwright setup.
"use strict";

const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const BASE = process.argv[2] || 'http://127.0.0.1:3923';
const VOL = '/pub/';
const DIR = 'reports & notes';
const SUB = VOL + encodeURIComponent(DIR) + '/';
const FILE = 'single # file.txt';
const PASSWORD = 'share-smoke-' + Date.now();

function item(page, name) {
	return page.locator(`#pane [data-i]:has(.t[title="${name}"])`);
}

async function signIn(page, password) {
	await page.goto(BASE + VOL);
	await page.locator('#acct .chip').click();
	await page.locator('#l_p').fill(password);
	await page.locator('#sheet button[type=submit]').click();
	await page.locator('#acct .avatar').waitFor();
}

async function openMenu(page, name) {
	await item(page, name).click({ button: 'right' });
	await page.locator('#ctxmenu').waitFor();
}

async function review(page, name, password) {
	await openMenu(page, name);
	await page.locator('#ctxmenu [data-a=share]').click();
	await page.locator('#sharepw').fill(password);
	await page.getByRole('button', { name: 'Review', exact: true }).click();
	await page.getByRole('heading', { name: 'Create a read-only link?' }).waitFor();
}

async function create(page, name, password, vpath) {
	await review(page, name, password);
	const pending = page.waitForRequest(r => r.method() === 'POST' && r.url().endsWith('/?share'));
	await page.getByRole('button', { name: 'Create share' }).click();
	const req = (await pending).postDataJSON();
	assert.match(req.k, /^[0-9a-f]{36}$/);
	assert.deepEqual(req, { k: req.k, vp: [vpath], pw: password, exp: '10080', perms: ['read'] });
	const field = page.getByRole('textbox', { name: 'Share link' });
	await field.waitFor();
	const link = await field.inputValue();
	assert.equal(new URL(link).origin, BASE);
	await page.getByRole('button', { name: 'Done', exact: true }).click();
	return link;
}

(async () => {
	const browser = await chromium.launch(process.env.PW_CHROME ? { executablePath: process.env.PW_CHROME } : {});
	try {
		const owner = await browser.newPage();
		const other = await browser.newPage();
		const guest = await browser.newPage();
		const errors = [];
		for (const page of [owner, other, guest]) page.on('pageerror', e => errors.push(e.message));
		await guest.goto(BASE + VOL);
		await openMenu(guest, DIR);
		assert.equal(await guest.locator('#ctxmenu [data-a=share]').count(), 0);
		await signIn(owner, 'pw1');
		await review(owner, DIR, '');
		await owner.getByRole('button', { name: 'Cancel', exact: true }).click();
		assert.equal(await item(owner, DIR).locator('.sharebadge').count(), 0);
		console.log('PASS: guest has no Share action; cancelling review creates no badge');

		const locked = await create(owner, DIR, PASSWORD, '/pub/' + DIR + '/');
		const lockedResponse = await guest.request.get(locked + '?ls');
		assert.ok([401, 403].includes(lockedResponse.status()));
		assert.equal((await guest.request.get(locked + '?ls&pw=' + encodeURIComponent(PASSWORD))).status(), 200);
		const badge = item(owner, DIR).locator('.sharebadge');
		await badge.waitFor();
		assert.equal(await badge.textContent(), 'password');
		const open = await create(owner, DIR, '', '/pub/' + DIR + '/');
		await owner.waitForFunction(() => [...document.querySelectorAll('#pane .sharebadge')].some(e => e.textContent === 'link-only + password'));
		assert.equal((await guest.request.get(open + '?ls')).status(), 200);
		assert.notEqual((await guest.request.put(open + 'should-not-write.txt', { data: 'deny' })).status(), 201);
		console.log('PASS: confirmed links are read-only; anonymous locked vs. open behavior and mixed badge');

		const file = await create(owner, FILE, '', VOL + FILE);
		assert.equal(await (await guest.request.get(file)).text(), 'file-only smoke\n');
		assert.ok(!(await guest.request.get(new URL('reports%20%26%20notes/sub/inside.txt', file).href)).ok());
		await owner.goto(BASE + SUB);
		const inherited = item(owner, 'sub').locator('.sharebadge');
		await inherited.waitFor();
		assert.equal(await inherited.textContent(), 'inherited link-only + inherited password');
		await owner.keyboard.press('g');
		await owner.locator('#pane .card .sharebadge').waitFor();
		await signIn(other, 'pw2');
		await item(other, DIR).waitFor();
		assert.equal(await item(other, DIR).locator('.sharebadge').count(), 0);
		assert.deepEqual(errors, []);
		console.log('PASS: exact file target; inherited badge in list and grid; another account sees no badge; no JS errors');
	} finally {
		await browser.close();
	}
})().catch(err => { console.error(err); process.exitCode = 1; });
