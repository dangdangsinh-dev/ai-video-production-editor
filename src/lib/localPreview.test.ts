import test from 'node:test';
import assert from 'node:assert/strict';
import { isLocalPreviewRuntime } from './localPreview.ts';

const local = {protocol: 'http:',hostname: '127.0.0.1',port: '8766',pathname: '/local-preview.html'};
test('standalone preview requires the explicit build flag and the exact loopback route', () => {
    assert.equal(isLocalPreviewRuntime(true, local), true);
    assert.equal(isLocalPreviewRuntime(true, {...local, hostname:'localhost'}), true);
    assert.equal(isLocalPreviewRuntime(false, local), false);
    assert.equal(isLocalPreviewRuntime(true, undefined), false);
    for (const patch of [{hostname:'example.com'}, {hostname:'127.0.0.1.example.com'}, {port:'8765'}, {protocol:'https:'}, {pathname:'/studio.html'}]) {
        assert.equal(isLocalPreviewRuntime(true, {...local, ...patch}), false);
    }
});
