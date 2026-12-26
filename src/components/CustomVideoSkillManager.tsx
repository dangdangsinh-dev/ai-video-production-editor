import React,{useEffect,useRef,useState} from 'react';
import { CUSTOM_SKILL_LIMIT, exportCustomSkillPack, importCustomSkillPack, normalizeCustomSkill, upsertCustomSkill, type CustomVideoSkill } from '../services/customVideoSkills';
type Draft={title:string;summary:string;planning:string;visual:string};
const empty:Draft={title:'',summary:'',planning:'',visual:''};
export default function CustomVideoSkillManager({skills,busy,onChange,onSelect,selectedId}:{
    skills:CustomVideoSkill[];busy:boolean;onChange:(skills:CustomVideoSkill[])=>boolean;onSelect:(id:string)=>void;selectedId:string;
}){
 const [draft,setDraft]=useState<Draft>(empty);
 const [editing,setEditing]=useState<string|undefined>();
 const [status,setStatus]=useState('');
 const fileInput=useRef<HTMLInputElement>(null);
 const latest=useRef({skills,busy});latest.current={skills,busy};
 const active=useRef(true);useEffect(()=>{active.current=true;return()=>{active.current=false;};},[]);
 const edit=(skill:CustomVideoSkill)=>{setDraft({title:skill.title,summary:skill.summary,planning:skill.planning,visual:skill.visual});setEditing(skill.id);setStatus('');};
 const reset=()=>{setDraft(empty);setEditing(undefined);};
 const save=()=>{
    if(busy)return;
    try{
       const list=upsertCustomSkill(skills,draft,editing);const next=normalizeCustomSkill(draft);
       const persisted=onChange(list);onSelect(next.id);reset();setStatus(persisted?'Đã lưu kỹ năng riêng.':'Đã cập nhật trong phiên nhưng chưa lưu được trên máy.');
    }catch(error){setStatus(error instanceof Error?error.message:String(error));}
 };
 const remove=(id:string)=>{
    if(busy)return;
    if(!window.confirm('Xóa kỹ năng riêng khỏi thư viện? Các cảnh đã tạo không bị xóa.'))return;
    const persisted=onChange(skills.filter(item=>item.id!==id));
    if(selectedId===id)onSelect('auto');
    if(editing===id)reset();
    setStatus(persisted?'Đã xóa kỹ năng.':'Đã xóa trong phiên nhưng chưa lưu được trên máy.');
 };
 const importFile=async(file:File)=>{
    if(busy)return;
    try{
       if(file.size>500000)throw new Error('Tệp quá lớn.');
       const raw=await file.text();
       if(!active.current)return;
       if(latest.current.busy||latest.current.skills!==skills)throw new Error('Dữ liệu đã thay đổi. Hãy nhập lại tệp.');
       const updated=importCustomSkillPack(raw,skills);
       const persisted=onChange(updated);
       setStatus(persisted?'Đã nhập '+(updated.length-skills.length)+' kỹ năng mới.':'Đã nhập trong phiên nhưng chưa lưu được trên máy.');
    }catch(error){setStatus(error instanceof Error?error.message:String(error));}
 };
 const download=()=>{
    const url=URL.createObjectURL(new Blob([exportCustomSkillPack(skills)],{type:'application/json;charset=utf-8'}));
    try{const a=document.createElement('a');a.href=url;a.download='creative-studio-video-skills.json';a.click();}
    finally{setTimeout(()=>URL.revokeObjectURL(url),1000);}
 };
 return <details className="space-y-2 border rounded-lg p-2">
    <summary className="cursor-pointer font-medium">Thư viện kỹ năng riêng ({skills.length}/{CUSTOM_SKILL_LIMIT})</summary>
    <p className="text-xs">Tạo hoặc nhập hướng dẫn dạng văn bản. Không cài plugin, chạy mã, tự gọi API hoặc gửi dữ liệu khi lưu kỹ năng.</p>
    <div className="flex flex-wrap gap-2">
       <input ref={fileInput} type="file" accept=".json,application/json" className="hidden" onChange={event=>{const file=event.currentTarget.files?.[0];event.currentTarget.value='';if(file)void importFile(file);}}/>
       <button className="app-button app-secondary" type="button" disabled={busy} onClick={()=>fileInput.current?.click()}>Nhập JSON</button>
       <button className="app-button app-secondary" type="button" disabled={busy||!skills.length} onClick={download}>Xuất JSON sao lưu</button>
    </div>
    {skills.map(item=><div key={item.id} className="flex flex-wrap items-center gap-2 border rounded p-2">
       <strong>{item.title}</strong>
       <button className="app-button app-secondary" type="button" disabled={busy} onClick={()=>onSelect(item.id)}>Chọn</button>
       <button className="app-button app-secondary" type="button" disabled={busy} onClick={()=>edit(item)}>Sửa</button>
       <button className="app-button app-secondary" type="button" disabled={busy} onClick={()=>remove(item.id)}>Xóa</button>
    </div>)}
    <strong>{editing?'Sửa kỹ năng':'Thêm kỹ năng'}</strong>
    <label className="block text-xs">Tên kỹ năng<input className="app-input w-full" maxLength={80} disabled={busy} value={draft.title} onChange={e=>setDraft({...draft,title:e.target.value})}/></label>
    <label className="block text-xs">Mô tả ngắn<input className="app-input w-full" maxLength={250} disabled={busy} value={draft.summary} onChange={e=>setDraft({...draft,summary:e.target.value})}/></label>
    <label className="block text-xs">Kịch bản / cấu trúc câu chuyện<textarea className="app-input w-full" rows={3} maxLength={4000} disabled={busy} value={draft.planning} onChange={e=>setDraft({...draft,planning:e.target.value})}/></label>
    <label className="block text-xs">Hình ảnh / góc máy / chuyển động<textarea className="app-input w-full" rows={3} maxLength={4000} disabled={busy} value={draft.visual} onChange={e=>setDraft({...draft,visual:e.target.value})}/></label>
    <div className="flex gap-2">
       <button className="app-button app-primary" type="button" disabled={busy||!draft.title.trim()||!draft.planning.trim()||!draft.visual.trim()} onClick={save}>Lưu kỹ năng</button>
       {editing&&<button className="app-button app-secondary" type="button" disabled={busy} onClick={reset}>Hủy sửa</button>}
    </div>
    {status&&<p role="status">{status}</p>}
 </details>;
}
