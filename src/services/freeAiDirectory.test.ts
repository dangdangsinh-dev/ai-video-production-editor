import test from 'node:test';
import assert from 'node:assert/strict';
import { AI_DIRECTORY, aiSearchUrl, findAiEntries, normalizeUserAiEntry, readUserAiEntries, safeDirectoryUrl } from './freeAiDirectory.ts';
test('free filter excludes one-time and paid plans; trial separate',()=>{
    assert.deepEqual(findAiEntries(AI_DIRECTORY,'video','free','').map(x=>x.id),['flow','comfy']);
    assert.deepEqual(findAiEntries(AI_DIRECTORY,'video','trial','').map(x=>x.id),['runway']);
    assert.deepEqual(findAiEntries(AI_DIRECTORY,'all','all','phu de').map(x=>x.id),['whisper']);
});
test('custom entries never become verified official offers; normalize and dedupe',()=>{
    const row={label:' Test ',url:'https://example.com/tool',categories:['video','x','video'],access:'limited'};
    const entry=normalizeUserAiEntry(row);
    assert.deepEqual(entry.categories,['video']);
    assert.equal(entry.userAdded,true);
    assert.equal(entry.webVideo,true);
    assert.equal(readUserAiEntries(JSON.stringify([row,row,{...row,url:'bad'}])).length,1);
    assert.equal(readUserAiEntries('broken').length,0);
    assert.equal(normalizeUserAiEntry({...row,access:'local'}).webVideo,false);
    assert.equal(normalizeUserAiEntry({...row,access:'invalid'}).access,'unknown');
});
test('reject unsafe or credential-bearing URLs; search request only uses entered keywords',()=>{
    for (const bad of ['javascript:alert(1)','http://example.com','https://user:pass@example.com/','https://example.com/?token=abc','https://example.com/#secret','https://localhost/','https://127.0.0.1/']) assert.throws(()=>safeDirectoryUrl(bad));
    const url=new URL(aiSearchUrl('video','AI miễn phí & test'));
    assert.equal(url.host,'www.google.com');
    assert.match(url.searchParams.get('q')!,/video generation.*AI miễn phí & test/);
});
