import test from 'node:test';
import assert from 'node:assert/strict';
import { youtubeStudyUrl, linkStudyRequest, parseLinkStudyResponse } from './referenceLinkAnalysis.ts';
const id='abcde12345_';
const canonical='https://www.youtube.com/watch?v='+id;
test('canonical video URLs strip tracking and reject other hosts', () => {
    for(const url of [canonical+'&t=10', 'https://youtu.be/'+id+'?si=secret', 'https://www.youtube.com/shorts/'+id]) assert.equal(youtubeStudyUrl(url), canonical);
    for(const url of ['https://www.youtube.com.evil.example/watch?v='+id, 'https://user@youtube.com/watch?v='+id, 'https://tiktok.com/x', 'http://youtube.com/watch?v='+id, 'https://youtube.com/playlist?list='+id, 'https://youtube.com/watch?v=wrong']) assert.equal(youtubeStudyUrl(url), null);
});
test('request requires explicit authorization and sends only canonical URL, prompt, and chosen model', () => {
    assert.throws(()=>linkStudyRequest(canonical,'gemini-helium','idea',false));
    assert.throws(()=>linkStudyRequest('https://tiktok.com/x','gemini-helium','idea',true));
    assert.throws(()=>linkStudyRequest(canonical,'https://evil','idea',true));
    const request=linkStudyRequest(canonical+'&t=4','gemini-helium','idea',true);
    assert.equal(request.store,false);
    assert.deepEqual(request.input[1],{type:'video',uri:canonical});
    assert.match(request.input[0].text!,/idea/);
});
test('only completed valid reports can be applied', () => {
    const report={composition:'a',camera:'b',lighting:'c',editing:'d',performance:'e',limitations:'f',direction:'g'};
    const response=(text:string,status='completed')=>({status,steps:[{type:'thought',content:[{type:'text',text:'ignore'}]},{type:'model_output',content:[{type:'text',text}]}]});
    assert.deepEqual(parseLinkStudyResponse(response(JSON.stringify(report))),report);
    assert.throws(()=>parseLinkStudyResponse(response('KHONG_TRUY_CAP')));
    assert.throws(()=>parseLinkStudyResponse(response('{}')));
    assert.throws(()=>parseLinkStudyResponse(response(JSON.stringify(report),'in_progress')));
});
