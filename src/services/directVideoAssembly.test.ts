import test from 'node:test';
import assert from 'node:assert/strict';
import { orderDirectVideos } from './directVideoAssembly.ts';
const f = (name:string, size=100, type='video/mp4') => ({name,size,type});
test('sorts five unordered shots numerically without modifying the input', () => {
    const input=[f('shot-005.mp4'),f('shot-002.mp4'),f('shot-001.mp4'),f('shot-004.mp4'),f('shot-003.mp4')];
    assert.deepEqual(orderDirectVideos(input).map(v=>v.name), ['shot-001.mp4','shot-002.mp4','shot-003.mp4','shot-004.mp4','shot-005.mp4']);
    assert.equal(input[0].name,'shot-005.mp4');
});
test('natural sorting also supports descriptive filenames with no storyboard',()=>{
    assert.deepEqual(orderDirectVideos([f('Cảnh 10.mp4'),f('Cảnh 2.mp4'),f('Cảnh 1.mp4')]).map(v=>v.name), ['Cảnh 1.mp4','Cảnh 2.mp4','Cảnh 10.mp4']);
});
test('rejects duplicate names, unsupported formats, oversized and empty batches',()=>{
    assert.throws(()=>orderDirectVideos([f('a.mp4'),f('A.mp4')]));
    assert.throws(()=>orderDirectVideos([f('a.mp3',100,'audio/mp3')]));
    assert.throws(()=>orderDirectVideos([f('a.mp4',260*1024*1024)]));
    assert.throws(()=>orderDirectVideos([f('a.mp4',240*1024*1024),f('b.mp4',240*1024*1024),f('c.mp4',30*1024*1024)]));
    assert.throws(()=>orderDirectVideos([]));
    assert.throws(()=>orderDirectVideos(Array.from({length:31},(_,i)=>f(i+'.mp4'))));
});
