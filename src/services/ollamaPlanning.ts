import { fastPlanRequest, parseFastPlan, type FastRatio } from './fastProduction.ts';
import type { VideoSkillSelection } from './customVideoSkills.ts';

const ORIGIN = 'http://127.0.0.1:11434';
type Fetcher = typeof fetch;
function isRecord(value: unknown): value is Record<string,unknown> {
    return Boolean(value && typeof value === 'object' && !Array.isArray(value));
}
function localModelName(value: unknown): value is string {
    return typeof value === 'string' && /^[a-zA-Z0-9][a-zA-Z0-9._/-]*(?::[a-zA-Z0-9._-]+)?$/.test(value) &&
        value.length <= 160 && !/(?:^|[:/._-])cloud(?:$|[:/._-])/i.test(value);
}
/** Only offer locally installed GGUF models. Cloud-disabled server configuration remains required. */
export function installedOllamaModels(data: unknown): string[] {
    if (!isRecord(data) || !Array.isArray(data.models)) throw new Error('Phản hồi Ollama không hợp lệ.');
    const models = data.models.filter(row=>isRecord(row) && localModelName(row.name) &&
        typeof row.size === 'number' && Number.isFinite(row.size) && row.size > 0 &&
        !row.remote_host && !row.remote_model && !row.remoteHost && !row.remoteModel &&
        isRecord(row.details) && row.details.format === 'gguf').map(row=>row.name as string);
    return [...new Set(models)].sort();
}
async function withTimeout<T>(signal: AbortSignal, ms: number, work: (signal:AbortSignal)=>Promise<T>): Promise<T> {
    const controller = new AbortController();
    const cancel = ()=>controller.abort();
    signal.addEventListener('abort',cancel,{once:true});
    if (signal.aborted) cancel();
    const timeout=setTimeout(cancel,ms);
    try { return await work(controller.signal); }
    finally { clearTimeout(timeout); signal.removeEventListener('abort',cancel); }
}
async function localJson(path: '/api/tags'|'/api/chat', init: RequestInit, signal: AbortSignal, request: Fetcher): Promise<unknown> {
    if(signal.aborted) throw new Error('Đã dừng.');
    let response:Response;
    try { response=await request(ORIGIN+path,{...init,signal,redirect:'error',credentials:'omit',cache:'no-store'}); }
    catch { throw new Error(signal.aborted?'Đã dừng hoặc hết thời gian.':'Không kết nối được Ollama trên máy (127.0.0.1:11434). Hãy kiểm tra ứng dụng và quyền truy cập cục bộ.'); }
    if(!response.ok) throw new Error('Ollama trả lỗi HTTP '+response.status+'. Không chuyển sang AI khác.');
    const body=await response.text();
    if(body.length>1000000) throw new Error('Phản hồi Ollama quá lớn.');
    try { return JSON.parse(body); } catch { throw new Error('Phản hồi Ollama không phải JSON hợp lệ.'); }
}
export async function listInstalledOllamaModels(signal:AbortSignal, request:Fetcher=fetch):Promise<string[]> {
    return withTimeout(signal,8000,async s=>installedOllamaModels(await localJson('/api/tags',{method:'GET'},s,request)));
}
export async function createOllamaPlan(input:{idea:string;direction:string;count:number;ratio:FastRatio;model:string;cloudDisabledConfirmed:boolean;skillId?:VideoSkillSelection},
    signal:AbortSignal,request:Fetcher=fetch) {
    if(!input.cloudDisabledConfirmed) throw new Error('Cần xác nhận đã tắt Ollama Cloud trước khi gửi kịch bản.');
    if(!localModelName(input.model)) throw new Error('Chỉ chọn mô hình cục bộ.');
    const prompt=fastPlanRequest(input.idea,input.direction,input.count,input.ratio,input.skillId);
    if(!(await listInstalledOllamaModels(signal,request)).includes(input.model)) throw new Error('Mô hình không có sẵn trên máy. Không tự tải hoặc dùng cloud.');
    const format={type:'object',additionalProperties:false,required:['shots'],properties:{shots:{type:'array',minItems:input.count,maxItems:input.count,items:{
        type:'object',additionalProperties:false,required:['description','prompt','motionPrompt','characters','environment'],properties:{
            description:{type:'string'},prompt:{type:'string'},motionPrompt:{type:'string'},characters:{type:'array',items:{type:'string'}},environment:{type:'string'}
        }
    }}}};
    const result=await withTimeout(signal,180000,s=>localJson('/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
        model:input.model,stream:false,format,options:{temperature:0.2,num_predict:8192},messages:[{role:'system',content:'Return only a JSON object with a shots array matching the requested schema. No tools, no external calls.'},{role:'user',content:prompt+'\n\nĐịnh dạng cuối cùng là một đối tượng JSON có khóa shots chứa mảng trên.'}]
    })},s,request));
    if(signal.aborted) throw new Error('Đã dừng.');
    if(!isRecord(result)||result.done!==true||result.done_reason==='length'||!isRecord(result.message)||typeof result.message.content!=='string') throw new Error('Ollama chưa trả đủ danh sách cảnh.');
    let envelope:unknown;
    try { envelope=JSON.parse(result.message.content); } catch { throw new Error('AI trả JSON không hợp lệ.'); }
    if(!isRecord(envelope)||!Array.isArray(envelope.shots)||envelope.shots.length!==input.count) throw new Error('Số cảnh AI trả về không đúng yêu cầu.');
    return parseFastPlan(JSON.stringify(envelope.shots));
}
