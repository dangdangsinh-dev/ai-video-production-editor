import test from 'node:test';
import assert from 'node:assert/strict';
import { localVideoOrigin, localVideoOutputUrl, localBatchShots, runLocalVideoBatch, readLocalVideo } from './localVideoBatch.ts';
const shots = [{shot:3,description:'three',prompt:'three'}, {shot:1,description:'one',prompt:'one'}, {shot:2,description:'two',prompt:'two',videoUrl:'existing'}];
const origin = 'http://127.0.0.1:8188';
test('only loopback ComfyUI origins, no credentials or arbitrary paths', () => {
    assert.equal(localVideoOrigin(origin+'/'),origin);
    for(const url of ['https://cloud.example','http://192.168.1.1:8188','http://localhost.evil','http://user@localhost','http://localhost/proxy']) assert.throws(()=>localVideoOrigin(url));
    assert.throws(()=>localVideoOutputUrl('http://localhost:9000/view?filename=a.mp4&type=output',origin));
    assert.throws(()=>localVideoOutputUrl(origin+'/view?filename=a.png&type=output',origin));
    assert.throws(()=>localVideoOutputUrl(origin+'/view?filename=a.mp4&type=input',origin));
});
test('batch skips existing clips and calls only one scene at a time in order', async () => {
    const calls:number[]=[]; const accepted:number[]=[];
    assert.deepEqual(localBatchShots(shots).map(s=>s.shot),[1,3]);
    await runLocalVideoBatch(shots, async s=>{calls.push(s.shot);return s.shot;},()=>true,(_s,v)=>accepted.push(v));
    assert.deepEqual(calls,[1,3]); assert.deepEqual(accepted,[1,3]);
    assert.throws(()=>localBatchShots([shots[0],shots[0]]));
});
test('stop or failure never submits another scene or accepts stale result', async () => {
    let active=true; let calls=0; let accepts=0;
    await assert.rejects(runLocalVideoBatch(shots,async()=>{calls++;active=false;return 1},()=>active,()=>accepts++),/Đã dừng/);
    assert.equal(calls,1);assert.equal(accepts,0);
    calls=0;
    await assert.rejects(runLocalVideoBatch(shots,async()=>{calls++;throw Error('GPU')},()=>true,()=>accepts++),/Cảnh 1: GPU/);
    assert.equal(calls,1);assert.equal(accepts,0);
});
test('download uses local origin, refuses redirects, validates MIME and empty or oversized responses', async () => {
    const url=origin+'/view?filename=a.mp4&type=output';
    const result=await readLocalVideo(url,origin,async (input,init)=>{assert.equal(input,url);assert.equal(init?.redirect,'error');return new Response('media',{headers:{'content-type':'video/mp4'}})});
    assert.equal(result.type,'video/mp4');assert.equal(result.size,5);
    await assert.rejects(readLocalVideo(url,origin,async()=>new Response('no',{headers:{'content-type':'text/html'}})));
    await assert.rejects(readLocalVideo(url,origin,async()=>new Response('',{headers:{'content-type':'video/mp4'}})));
    await assert.rejects(readLocalVideo(url,origin,async()=>new Response('x',{headers:{'content-type':'video/mp4','content-length':'104857601'}})));
});
