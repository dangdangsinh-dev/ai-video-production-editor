import test from 'node:test';
import assert from 'node:assert/strict';
import { unzipSync } from 'three/examples/jsm/libs/fflate.module.js';
import { encodeHandoffZip } from './externalHandoffZip.ts';

test('handoff archive round trips real ZIP entries', () => {
    const bytes = new TextEncoder().encode('Đinh & Ninh');
    const zipped = encodeHandoffZip([{name: 'HUONG-DAN.txt', data: bytes}]);
    const extracted = unzipSync(zipped);
    assert.deepEqual(extracted['HUONG-DAN.txt'], bytes);
});
test('archive rejects traversal and duplicate paths', () => {
    const data = new Uint8Array([1]);
    assert.throws(() => encodeHandoffZip([{name: '../secret.txt', data}]));
    assert.throws(() => encodeHandoffZip([{name: 'a.txt', data}, {name:'a.txt', data}]));
});
