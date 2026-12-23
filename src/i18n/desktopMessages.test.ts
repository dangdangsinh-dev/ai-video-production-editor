import { test } from 'node:test';
import { strict as assert } from 'node:assert';
import { parseDesktopLanguage, translateDesktop } from './desktopMessages.ts';
test('Vietnamese default, English selection, invalid values', () => { assert.equal(parseDesktopLanguage(null), 'vi'); assert.equal(parseDesktopLanguage('vi'), 'vi'); assert.equal(parseDesktopLanguage('en'), 'en'); assert.equal(parseDesktopLanguage('bogus'), 'vi'); });
test('desktop translations and English fallback', () => { assert.equal(translateDesktop('vi','Settings'),'Cài đặt'); assert.equal(translateDesktop('en','Settings'),'Settings'); assert.equal(translateDesktop('vi','Unknown content'),'Unknown content'); assert.equal(translateDesktop('vi','constructor'),'constructor'); });
