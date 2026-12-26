import assert from 'node:assert/strict';
import { chromium } from 'playwright-core';

const base = 'http://127.0.0.1:8766';
const browser = await chromium.launch({channel:'chrome',headless:true});
try {
    const local = await browser.newContext();
    const page = await local.newPage();
    const errors = [];
    const external = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('request', request => {
        if (/^https?:/.test(request.url()) && !request.url().startsWith(base + '/')) external.push(request.url());
    });
    await page.goto(base + '/local-preview.html', {waitUntil:'domcontentloaded'});
    await page.locator('[data-local-preview="true"]').waitFor({state:'visible', timeout:45000});
    await page.locator('[data-studio-action="workspace:project"]').waitFor({state:'visible', timeout:15000});
    await page.waitForTimeout(1000);
    assert.equal(await page.locator('#fatal-error-overlay').count(), 0);
    assert.deepEqual(errors, []);
    assert.deepEqual(external, []);
    // A deliberate probe must be blocked by CSP, not merely fail DNS.
    // Block the test route too, so no external request can actually leave CI.
    let probeIntercepted = false;
    await local.route('https://example.invalid/**', route => {
        probeIntercepted = true;
        return route.abort();
    });
    const result = await page.evaluate(async () => {
        const violation = new Promise(resolve => {
            document.addEventListener('securitypolicyviolation', event => {
                if (event.effectiveDirective === 'connect-src' && event.blockedURI.startsWith('https://example.invalid')) resolve(true);
            }, {once: true});
            setTimeout(() => resolve(false), 3000);
        });
        const allowed = await fetch('https://example.invalid/').then(() => true, () => false);
        return {allowed, violation: await violation};
    });
    assert.deepEqual(result, {allowed: false, violation: true});
    assert.equal(probeIntercepted, false);
    assert.deepEqual(external.filter(url => url !== 'https://example.invalid/'), []);
    // Verify actual form contrast in the editor, including focused fields.
    await page.locator('[data-studio-action="workspace:edit"]').click();
    await page.getByRole('button', {name:'+ Phụ đề', exact:true}).click();
    const caption = page.getByRole('dialog', {name:'Thêm phụ đề thủ công'});
    await caption.waitFor({state:'visible'});
    const captionText = caption.getByRole('textbox', {name:'Nội dung phụ đề'});
    const duration = caption.getByRole('spinbutton');
    await captionText.fill('Chúc mừng năm mới!');
    await duration.fill('6');
    const assertReadable = async (field, name, state) => {
        const {foreground, background, theme} = await field.evaluate(element => {
            const style = getComputedStyle(element);
            return {foreground: style.color, background: style.backgroundColor, theme: document.body.dataset.theme};
        });
        const rgba = value => value.match(/[\d.]+/g).map(Number);
        const lum = rgb => {
            const linear = rgb.slice(0,3).map(n => n / 255).map(n => n <= .04045 ? n / 12.92 : ((n+.055)/1.055)**2.4);
            return .2126*linear[0]+.7152*linear[1]+.0722*linear[2];
        };
        const fg = rgba(foreground), bg = rgba(background);
        const label = `${name} (${theme}, ${state}): ${foreground} on ${background}`;
        assert.equal(fg[3] ?? 1, 1, `Caption foreground must be opaque: ${label}`);
        assert.equal(bg[3] ?? 1, 1, `Caption background must be opaque: ${label}`);
        const a = lum(fg), b = lum(bg);
        const contrast = (Math.max(a,b)+.05)/(Math.min(a,b)+.05);
        assert.ok(contrast >= 4.5, `Caption field must be readable: ${label}; contrast ${contrast.toFixed(2)}:1`);
    };
    for (const [name, field] of [['caption text', captionText], ['caption duration', duration]]) {
        await field.focus();
        await assertReadable(field, name, 'focused');
        await field.blur();
        await assertReadable(field, name, 'unfocused');
    }
    await caption.getByRole('button',{name:'Đóng',exact:true}).click();
    assert.equal(await page.locator('#fatal-error-overlay').count(),0);
    assert.deepEqual(errors,[]);
    await local.close();
    const hosted = await browser.newContext();
    await hosted.route('**/*', route => route.request().url().startsWith(base + '/') ? route.continue() : route.abort());
    const hostedPage = await hosted.newPage();
    await hostedPage.goto(base + '/studio.html', {waitUntil:'domcontentloaded'});
    await hostedPage.getByRole('button', {name:/Google/i}).waitFor({state:'visible',timeout:45000});
    assert.equal(await hostedPage.locator('[data-local-preview="true"]').count(),0);
    console.log('PASS: standalone preview opens, external requests blocked, hosted studio retains login');
} finally { await browser.close(); }
