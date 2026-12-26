import test from 'node:test';
import assert from 'node:assert/strict';
import { parseAssemblyCommand, filesForAssemblyPlan } from './assemblyCommand.ts';
const f=(name:string)=>({name,size:100,type:'video/mp4'});
test('Vietnamese command selects 5 clips, original mute and vertical ratio',()=>{
 assert.deepEqual(parseAssemblyCommand('Dựng 5 clip theo tên; tắt âm thanh gốc; tỷ lệ 9:16',5,false),{count:5,order:'asc',muteOriginalAudio:true,ratio:'9:16'});
 assert.deepEqual(parseAssemblyCommand('Ghép tất cả clip, giữ nguyên âm thanh gốc và 16:9',3,true),{count:3,order:'asc',muteOriginalAudio:false,ratio:'16:9'});
});
test('orders numerically in reverse without modifying inputs or omitting any clip',()=>{
 const files=[f('shot-2.mp4'),f('shot-10.mp4'),f('shot-1.mp4')];
 const plan=parseAssemblyCommand('Nối 3 cảnh theo tên giảm dần; giữ tỷ lệ gốc',3,false);
 assert.deepEqual(filesForAssemblyPlan(files,plan).map(f=>f.name),['shot-10.mp4','shot-2.mp4','shot-1.mp4']);
 assert.equal(files[0].name,'shot-2.mp4');assert.throws(()=>filesForAssemblyPlan(files.slice(1),plan));
});
test('rejects unsupported, conflicting or mismatched commands rather than partial execution',()=>{
 for(const bad of ['Dựng 5 clip; tạo giọng nữ','Dựng 5 clip; xuất MP4','Dựng 5 clip; tắt âm thanh gốc; giữ âm thanh gốc','Dựng 5 clip; 9:16; 16:9','Dựng 4 clip','Dựng 5 clip; dùng AI trả phí','Tắt âm thanh gốc','Dựng 5 clip; xóa dự án','Dựng 5 clip theo tên; tên giảm dần'])assert.throws(()=>parseAssemblyCommand(bad,5,true),bad);
 assert.throws(()=>parseAssemblyCommand('Dựng clip',0,true));
});
