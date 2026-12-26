import test from 'node:test';
import assert from 'node:assert/strict';
import { installedOllamaModels, listInstalledOllamaModels, createOllamaPlan } from './ollamaPlanning.ts';
const local={name:'qwen2.5:7b',size:4000000000,details:{format:'gguf'}};
const cloud={name:'example:cloud',size:100,details:{format:'gguf'}};
const input={idea:'Đinh và Ninh đón năm mới',direction:'',count:1,ratio:'9:16' as const,model:local.name,cloudDisabledConfirmed:true,skillId:'celebration' as const};
const signal=()=>new AbortController().signal;
const ok=(v:unknown)=>new Response(JSON.stringify(v));
const shot={description:'Đinh và Ninh nhìn pháo hoa',prompt:'An original festive scene',motionPrompt:'Slow camera move',characters:['Đinh','Ninh'],environment:'Phố đêm'};
test('only locally installed GGUF names, excludes cloud, remote aliases and duplicates',()=>{
 assert.deepEqual(installedOllamaModels({models:[local,local,cloud,{...local,name:'alias',remote_host:'cloud.example'},{...local,name:'alias2',size:0},{...local,name:'alias3',details:{format:''}}]}),[local.name]);
});
test('uses only fixed loopback endpoints, validates fresh model list and parses structured shots',async()=>{
 const calls:string[]=[];
 const request:typeof fetch=async (url,init)=>{
   calls.push(String(url)); assert.equal(init?.redirect,'error');assert.equal(init?.credentials,'omit');
   if(String(url).endsWith('/tags')) return ok({models:[local]});
   const body=JSON.parse(String(init?.body));
   assert.match(body.messages[1].content,/Kỹ năng chủ đề: Chúc mừng/);assert.equal(body.model,local.name);assert.equal(body.stream,false);assert.equal(body.format.properties.shots.minItems,1);
   return ok({done:true,message:{content:JSON.stringify({shots:[shot]})}});
 };
 const plan=await createOllamaPlan(input,signal(),request);
 assert.equal(plan[0].shot,1);assert.equal(plan[0].description,shot.description);
 assert.deepEqual(calls,['http://127.0.0.1:11434/api/tags','http://127.0.0.1:11434/api/chat']);
});
test('no request without local-only confirmation or when cloud model chosen',async()=>{
 let calls=0;const request:typeof fetch=async()=>{calls++;return ok({});};
 await assert.rejects(createOllamaPlan({...input,cloudDisabledConfirmed:false},signal(),request));
 await assert.rejects(createOllamaPlan({...input,model:cloud.name},signal(),request));
 assert.equal(calls,0);
});
test('never calls chat when model missing, fails closed on bad output',async()=>{
 let calls=0;const missing:typeof fetch=async()=>{calls++;return ok({models:[]});};
 await assert.rejects(createOllamaPlan(input,signal(),missing));assert.equal(calls,1);
 const bad:typeof fetch=async url=>String(url).endsWith('/tags')?ok({models:[local]}):ok({done:true,message:{content:'{"shots":[]}'}});
 await assert.rejects(createOllamaPlan(input,signal(),bad));
});
test('honors cancellation and HTTP errors without fallback',async()=>{
 const controller=new AbortController();controller.abort();let calls=0;
 const request:typeof fetch=async()=>{calls++;return new Response('error',{status:500});};
 await assert.rejects(listInstalledOllamaModels(controller.signal,request));assert.equal(calls,0);
 await assert.rejects(listInstalledOllamaModels(signal(),request));assert.equal(calls,1);
});
