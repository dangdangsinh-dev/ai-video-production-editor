import test from 'node:test';
import assert from 'node:assert/strict';
import { studyAiTimes, validateStudyAiRequest, studyAiInstruction, parseStudyAiReport } from './referenceStudyAi.ts';
const f = { time: 1, base64: '/9j/AAAA' };
test('sample times are bounded and strictly inside the clip', () => {
    assert.equal(studyAiTimes(1000).length, 6);
    assert.deepEqual(studyAiTimes(.2), [.1]);
    assert.ok(studyAiTimes(10).every(t => t > 0 && t < 10));
    assert.throws(() => studyAiTimes(Infinity));
});
test('explicit consent, specific Gemini model and bounded JPEG selection are required', () => {
    assert.equal(validateStudyAiRequest(' models/gemini-3.1-flash-preview ',[f],true),'gemini-3.1-flash-preview');
    assert.throws(() => validateStudyAiRequest('gemini-test',[f],false));
    assert.throws(() => validateStudyAiRequest('auto',[f],true));
    assert.throws(() => validateStudyAiRequest('gemini-test',[],true));
    assert.throws(() => validateStudyAiRequest('gemini-test',Array(7).fill(f),true));
    assert.throws(() => validateStudyAiRequest('gemini-test',[{...f,base64:'video'}],true));
    assert.throws(() => validateStudyAiRequest('gemini-test',[{...f,base64:'/9j/'+'A'.repeat(350001)}],true));
});
test('analysis instructions distinguish stills and preserve project continuity', () => {
    assert.match(studyAiInstruction(),/Không khẳng định chuyển động/);
    assert.match(studyAiInstruction(),/giữ nguyên kịch bản, nhân vật/);
});
test('structured report is validated and never uses malformed content', () => {
    const report = {composition:'Bố cục',camera:'Góc máy',lighting:'Ánh sáng',editing:'Nhịp',performance:'Diễn xuất',limitations:'Ảnh tĩnh',direction:'Giữ bố cục rõ'};
    assert.deepEqual(parseStudyAiReport(JSON.stringify(report)),report);
    assert.throws(() => parseStudyAiReport('not json'));
    assert.throws(() => parseStudyAiReport(JSON.stringify({...report,direction:'x'.repeat(1501)})));
    assert.throws(() => parseStudyAiReport(JSON.stringify({...report,limitations:''})));
});
