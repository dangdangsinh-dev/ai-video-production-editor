import { getVideoSkill, type VideoSkillId } from './videoSkills.ts';

export const CUSTOM_SKILL_LIMIT = 20;
export const CUSTOM_SKILL_STORAGE = 'creative-studio.video-skills.v1';
export type CustomVideoSkill = {
    id: `custom:${string}`;
    title:string; summary:string; planning:string; visual:string;
};
export type VideoSkillSelection = VideoSkillId | CustomVideoSkill;
function field(value:unknown,label:string,max:number,required=true):string {
    if(typeof value!=='string') {
        if(!required && value==null)return '';
        throw new Error(label+' phải là văn bản.');
    }
    const clean=value.trim().normalize('NFC');
    if((required&&!clean)||clean.length>max||/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/.test(clean))throw new Error(label+' trống, quá dài hoặc có ký tự không hợp lệ.');
    return clean;
}
/** Only creative text is retained. No URLs are fetched, scripts run, or tools installed. */
export function normalizeCustomSkill(value:unknown):CustomVideoSkill {
    if(!value||typeof value!=='object'||Array.isArray(value))throw new Error('Kỹ năng không hợp lệ.');
    const data=value as Record<string,unknown>;
    const title=field(data.title,'Tên kỹ năng',80);
    return {id:`custom:${encodeURIComponent(title.toLowerCase())}`,title,summary:field(data.summary,'Mô tả',250,false),
        planning:field(data.planning,'Hướng dẫn kịch bản',4000),visual:field(data.visual,'Hướng dẫn hình ảnh',4000)};
}
export function resolveVideoSkill(value:VideoSkillSelection) {
    return typeof value==='string'?getVideoSkill(value):normalizeCustomSkill(value);
}
export function upsertCustomSkill(current:readonly CustomVideoSkill[], incoming:unknown, editingId?:string):CustomVideoSkill[] {
    const next=normalizeCustomSkill(incoming);
    if(editingId&&!current.some(s=>s.id===editingId))throw new Error('Không tìm thấy kỹ năng đang sửa.');
    if(current.some(s=>s.id===next.id&&s.id!==editingId))throw new Error('Tên kỹ năng đã tồn tại.');
    if(!editingId&&current.length>=CUSTOM_SKILL_LIMIT)throw new Error('Tối đa '+CUSTOM_SKILL_LIMIT+' kỹ năng riêng.');
    return editingId?current.map(s=>s.id===editingId?next:s):[...current,next];
}
export function exportCustomSkillPack(skills:readonly CustomVideoSkill[]):string {
    return JSON.stringify({schemaVersion:1,skills:skills.map(({title,summary,planning,visual})=>({title,summary,planning,visual}))},null,2);
}
export function importCustomSkillPack(raw:string,current:readonly CustomVideoSkill[]=[]):CustomVideoSkill[] {
    if(raw.length>200000)throw new Error('Tệp kỹ năng quá lớn.');
    let parsed:unknown;
    try{parsed=JSON.parse(raw);}catch{throw new Error('Tệp kỹ năng không phải JSON hợp lệ.');}
    if(!parsed||typeof parsed!=='object'||Array.isArray(parsed))throw new Error('Định dạng tệp kỹ năng không hợp lệ.');
    const pack=parsed as Record<string,unknown>;
    if(pack.schemaVersion!==1||!Array.isArray(pack.skills)||pack.skills.length>CUSTOM_SKILL_LIMIT)throw new Error('Chỉ nhận gói kỹ năng phiên bản 1, tối đa '+CUSTOM_SKILL_LIMIT+' mục.');
    let result=[...current];
    for(const entry of pack.skills){
        const normalized=normalizeCustomSkill(entry);
        const existing=result.find(s=>s.id===normalized.id);
        if(existing){
            if(JSON.stringify(existing)!==JSON.stringify(normalized))throw new Error('Tên bị trùng với nội dung khác: '+normalized.title+'. Hãy đổi tên trước khi nhập.');
        }else result=upsertCustomSkill(result,normalized);
    }
    return result;
}
export function loadCustomSkills():CustomVideoSkill[]{
    try{return importCustomSkillPack(localStorage.getItem(CUSTOM_SKILL_STORAGE)||'{"schemaVersion":1,"skills":[]}');}catch{return [];}
}
export function saveCustomSkills(skills:readonly CustomVideoSkill[]):boolean{
    try{localStorage.setItem(CUSTOM_SKILL_STORAGE,exportCustomSkillPack(skills));return true;}catch{return false;}
}
