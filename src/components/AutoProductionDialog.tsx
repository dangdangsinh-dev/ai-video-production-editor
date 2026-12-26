import React, { useEffect, useRef, useState } from 'react';
import type { MediaItem, ShotPrompt } from '../types';
import { productionReadiness, productionShotSignature, inspectProductionVideos } from '../services/autoProduction';
import { readClipMetadata, externalClipMime } from '../services/externalFilming';
import { chooseRoughCutAspectRatio } from '../services/roughCutTimeline';
import { orderDirectVideos } from '../services/directVideoAssembly';
import { parseAssemblyCommand, filesForAssemblyPlan, type AssemblyCommandPlan } from '../services/assemblyCommand';
import { createOllamaPlan, listInstalledOllamaModels } from '../services/ollamaPlanning';
import { VIDEO_SKILLS, getVideoSkill, suggestVideoSkill } from '../services/videoSkills';
import { loadCustomSkills, saveCustomSkills, type VideoSkillSelection } from '../services/customVideoSkills';
import CustomVideoSkillManager from './CustomVideoSkillManager';
import { EXTERNAL_VIDEO_TOOLS, externalVideoTool } from '../services/externalVideoTools';
import { planBatchVideoImport } from '../services/externalHandoffPack';
import { fastPlanRequest, parseFastPlan, fastShotPrompt, fastMissingShotPack, type FastRatio } from '../services/fastProduction';
import { ProductionCostControls, useProductionCostControls, confirmExternalCost } from './ProductionCostControls';
import { assessProductionCost } from '../services/productionCostPolicy';
import FreeAiFinder, { loadSavedAiTools, saveAiTools } from './FreeAiFinder';
import type { AiEntry } from '../services/freeAiDirectory';
import { getBase64FromUrl } from '../utils/helpers';
import { LOCAL_VIDEO_MODEL, localVideoOrigin, localBatchShots, runLocalVideoBatch, readLocalVideo } from '../services/localVideoBatch';
import { getComfyBaseUrl, getLocalModel, checkModelInstalled, runLocalModel } from '../services/localModelService';
import { videoSizeForAspect } from '../services/localWorkflowFill';

type Props = {
    projectName?: string | null;
    scriptReady: boolean;
    referenceReady: boolean;
    shots: ShotPrompt[];
    script: string;
    referenceDirection: string;
    onCreatePlan: (shots: ShotPrompt[]) => void;
    onAttachVideos: (items: { shot: number; url: string }[]) => void;
    timelineCount: number;
    canAssemble: boolean;
    onReference: () => void;
    onGo: (phase: 'script' | 'storyboard' | 'filming' | 'edit') => void;
    onAssemble: (media: MediaItem[], ratio: string, muteOriginalAudio?: boolean) => void;
    onClose: () => void;
};
export default function AutoProductionDialog(props: Props) {
    const { shots, timelineCount, canAssemble, scriptReady, referenceReady } = props;
    const readiness = productionReadiness(shots, timelineCount);
    const latest = useRef(props); latest.current = props;
    const dialog = useRef<HTMLDialogElement>(null);
    const active = useRef<object | null>(null);
    const [busy, setBusy] = useState(false);
    const [progress, setProgress] = useState(0);
    const [status, setStatus] = useState('');
    const [ratio, setRatio] = useState<FastRatio>('9:16');
    const [idea, setIdea] = useState(props.script);
    const [skillChoice, setSkillChoice] = useState<string>('auto');
    const [customSkills,setCustomSkills] = useState(loadCustomSkills);
    const suggested=skillChoice==='auto'?suggestVideoSkill(idea || props.script || props.projectName || ''):skillChoice;
    const skill=customSkills.find(item=>item.id===suggested)||getVideoSkill(suggested);
    const skillId:VideoSkillSelection='keywords' in skill?skill.id:skill;
    const [count, setCount] = useState(8);
    const [planInput, setPlanInput] = useState('');
    const [ollamaModels, setOllamaModels] = useState<string[]>([]);
    const [ollamaModel, setOllamaModel] = useState('');
    const [ollamaCloudDisabled, setOllamaCloudDisabled] = useState(false);
    const ollamaAbort = useRef<AbortController|null>(null);
    const cost = useProductionCostControls();
    const latestCost = useRef(cost); latestCost.current = cost;
    const localRunning = useRef(false);
    const localCancelled = useRef(false);
    const [localBusy, setLocalBusy] = useState(false);
    const [localSeconds, setLocalSeconds] = useState(5);
    const paidJobs = Math.max(1, shots.length ? readiness.missing.length : count);
    const costDecision = assessProductionCost(cost.mode, cost.kind, cost.budget, cost.estimate, paidJobs);
    const [toolId, setToolId] = useState('flow');
    const [savedAi, setSavedAi] = useState(loadSavedAiTools);
    const updateSavedAi = (entries: AiEntry[]) => {
        setSavedAi(entries);
        if (toolId.startsWith('saved:') && !entries.some(entry=>entry.id===toolId && entry.webVideo)) {
            setToolId('flow'); cost.setEstimate('');
        }
        return saveAiTools(entries);
    };
    const [selectedShot, setSelectedShot] = useState<number | null>(null);
    const [importing, setImporting] = useState(false);
    const [dragging, setDragging] = useState(false);
    const [autoAssemble, setAutoAssemble] = useState(false);
    const assembleAfterImport = useRef(false);
    const videoInput = useRef<HTMLInputElement>(null);
    const directInput = useRef<HTMLInputElement>(null);
    const [directFiles, setDirectFiles] = useState<File[]>([]);
    const [muteOriginalAudio, setMuteOriginalAudio] = useState(true);
    const [directBusy, setDirectBusy] = useState(false);
    const [assemblyCommand,setAssemblyCommand]=useState('Dựng clip theo tên; tắt âm thanh gốc; tỷ lệ 9:16');
    const [commandPreview,setCommandPreview]=useState<{plan:AssemblyCommandPlan;files:File[];command:string;defaultMute:boolean}|null>(null);
    const selected = shots.find(s => s.shot === selectedShot) || shots.find(s => !s.videoUrl) || shots[0];
    const tool = externalVideoTool(toolId) || savedAi.find(entry=>entry.id===toolId && entry.webVideo);
    const copy = async (value: string) => {
        await navigator.clipboard.writeText(value);
        setStatus('Đã sao chép câu lệnh.');
    };
    const preparePlan = async () => {
        try { await copy(fastPlanRequest(idea, props.referenceDirection, count, ratio, skillId)); }
        catch (error) { setStatus(error instanceof Error ? error.message : String(error)); }
    };
    const createPlan = () => {
        if (busy || shots.length || timelineCount) return;
        try {
            const plan = parseFastPlan(planInput);
            props.onCreatePlan(plan);
            setStatus('Đã tạo ' + plan.length + ' cảnh. Chọn công cụ tạo video.');
        } catch (error) { setStatus(error instanceof Error ? error.message : String(error)); }
    };
    const runOllama = async (generate: boolean) => {
        if (active.current || timelineCount || shots.length || !canAssemble) return;
        const token = {}; active.current = token;
        const controller=new AbortController(); ollamaAbort.current=controller;
        setBusy(true);setStatus(generate?'Ollama đang tạo danh sách cảnh trên máy…':'Đang kiểm tra mô hình Ollama đã cài…');
        const valid=()=>active.current===token && !controller.signal.aborted && latest.current.canAssemble && !latest.current.shots.length && !latest.current.timelineCount;
        try {
            if (generate) {
                const plan=await createOllamaPlan({idea,direction:props.referenceDirection,count,ratio,model:ollamaModel,cloudDisabledConfirmed:ollamaCloudDisabled,skillId},controller.signal);
                if(!valid()) throw new Error('Đã dừng hoặc dự án thay đổi.');
                latest.current.onCreatePlan(plan);
                setStatus('Đã tạo '+plan.length+' cảnh bằng Ollama cục bộ.');
            } else {
                const models=await listInstalledOllamaModels(controller.signal);
                if(!valid()) throw new Error('Đã dừng hoặc dự án thay đổi.');
                setOllamaModels(models);
                setOllamaModel(previous=>models.includes(previous)?previous:models[0]||'');
                setStatus(models.length?'Tìm thấy '+models.length+' mô hình GGUF cục bộ.':'Không tìm thấy mô hình GGUF đã cài.');
            }
        } catch(error) {
            if(active.current===token) setStatus(error instanceof Error?error.message:String(error));
        } finally {
            if(active.current===token){active.current=null;ollamaAbort.current=null;setBusy(false);}
        }
    };
    const copyShot = async () => {
        if (!selected) return;
        try { await copy(fastShotPrompt(selected, ratio, props.referenceDirection, skillId)); }
        catch (error) { setStatus(error instanceof Error ? error.message : String(error)); }
    };
    const exportMissingPrompts = async (download: boolean) => {
        try {
            const pack = fastMissingShotPack(shots, ratio, props.referenceDirection, skillId);
            if (!pack.count) { setStatus('Không còn cảnh thiếu video.'); return; }
            if (download) {
                const url = URL.createObjectURL(new Blob([pack.text], {type:'text/plain;charset=utf-8'}));
                try {
                    const a = document.createElement('a');
                    a.href = url; a.download = 'creative-studio-missing-prompts.txt'; a.click();
                } finally { setTimeout(()=>URL.revokeObjectURL(url), 1000); }
            } else { await navigator.clipboard.writeText(pack.text); }
            setStatus((download ? 'Đã yêu cầu tải tệp prompt ' : 'Đã sao chép prompt ') + pack.count + ' cảnh chưa có video.');
        } catch (error) { setStatus(error instanceof Error ? error.message : String(error)); }
    };
    const downloadFrame = async () => {
        const image = selected?.startFrameUrl || selected?.imageUrl;
        if (!selected || !image) return;
        try {
            const { base64, mimeType } = await getBase64FromUrl(image);
            if (!/^image\/(png|jpeg|webp)$/i.test(mimeType)) throw new Error('Ảnh chưa phải PNG, JPEG hoặc WebP.');
            const a = document.createElement('a');
            a.href = `data:${mimeType};base64,${base64}`;
            a.download = `shot-${String(selected.shot).padStart(3,'0')}-reference.${mimeType === 'image/jpeg' ? 'jpg' : mimeType.split('/')[1]}`;
            a.click();
        } catch (error) { setStatus(error instanceof Error ? error.message : String(error)); }
    };
    const renderLocalBatch = async () => {
        if (active.current || !canAssemble || timelineCount || cost.kind !== 'free') return;
        const token = {}; active.current = token; localRunning.current = true; localCancelled.current = false;
        setBusy(true); setLocalBusy(true); setProgress(0); setStatus('Kiểm tra AI cục bộ…');
        const valid = () => active.current === token && !localCancelled.current && latest.current.canAssemble &&
            !latest.current.timelineCount && latest.current.shots === shots && latestCost.current.kind === 'free';
        const staged: { shot: number; url: string }[] = [];
        const ownedUrls = new Set<string>();
        let committed = false;
        let bytes = 0;
        try {
            const origin = localVideoOrigin(getComfyBaseUrl());
            const pending = localBatchShots(shots);
            if (!pending.length || pending.length > 30 || !Number.isInteger(localSeconds) || localSeconds < 2 || localSeconds > 5)
                throw new Error('Cần 1–30 cảnh chưa có video và thời lượng 2–5 giây.');
            const model = getLocalModel(LOCAL_VIDEO_MODEL);
            if (!model || !(await checkModelInstalled(model)).installed) throw new Error('Cài Wan 2.2 5B trong AI cục bộ và chọn đúng thư mục mô hình ComfyUI trước.');
            for (const shot of pending) {
                const frame = shot.startFrameUrl || shot.imageUrl;
                if (frame && !/^(data:image\/|blob:|file:\/\/)/i.test(frame))
                    throw new Error('Cảnh ' + shot.shot + ': hãy nhập ảnh tham chiếu từ máy trước; chế độ cục bộ không tải ảnh web.');
            }
            const [width,height] = videoSizeForAspect(ratio);
            let failure: unknown;
            try {
                await runLocalVideoBatch(shots, async shot => {
                    const frame = shot.startFrameUrl || shot.imageUrl;
                    const image = frame ? await getBase64FromUrl(frame) : undefined;
                    if (image && (!/^image\/(png|jpeg|webp)$/i.test(image.mimeType) || image.base64.length > 20 * 1024 * 1024)) throw new Error('Ảnh tham chiếu không hợp lệ hoặc quá lớn.');
                    if (!valid()) throw new Error('Đã dừng.');
                    const result = await runLocalModel(LOCAL_VIDEO_MODEL, image ? 'i2v' : 't2v', {
                        prompt: fastShotPrompt(shot,ratio,props.referenceDirection,skillId), width,height,durationSeconds:localSeconds,fps:24,
                        images:image?[image]:undefined, enhance:false,
                    }, message=>{ if(valid()) setStatus('Cảnh '+shot.shot+': '+message); }, {baseUrl:origin,current:valid});
                    if (!valid()) throw new Error('Đã dừng.');
                    const blob = await readLocalVideo(result.url, origin);
                    if (bytes + blob.size > 500 * 1024 * 1024) throw new Error('Đã đạt giới hạn bộ nhớ 500 MiB mỗi đợt; tiếp tục các cảnh còn lại sau.');
                    const url = URL.createObjectURL(blob);
                    ownedUrls.add(url);
                    try {
                        await readClipMetadata(url);
                        if (!valid()) throw new Error('Đã dừng.');
                        return {url,size:blob.size};
                    } catch(error) { URL.revokeObjectURL(url); ownedUrls.delete(url); throw error; }
                },valid,(shot,result)=>{
                    staged.push({shot:shot.shot,url:result.url}); bytes+=result.size; setProgress(staged.length);
                });
            } catch(error) { failure = error; }
            if (!valid()) throw new Error('Đã dừng hoặc dự án thay đổi. Không nhập video; công việc đang chạy trên ComfyUI có thể vẫn tiếp tục.');
            if (staged.length) { latest.current.onAttachVideos(staged); committed = true; }
            if (failure) {
                setStatus((staged.length ? 'Đã nhập '+staged.length+' cảnh thành công. ' : '') + (failure instanceof Error ? failure.message : String(failure)));
            } else {
                assembleAfterImport.current = autoAssemble;
                setStatus('Đã tự tạo và nhập '+staged.length+' video cục bộ.');
            }
        } catch(error) { if(active.current===token) setStatus(error instanceof Error ? error.message : String(error)); }
        finally {
            const retained = new Set(committed ? staged.map(item=>item.url) : []);
            for (const url of ownedUrls) if(!retained.has(url)) URL.revokeObjectURL(url);
            if(active.current===token) { active.current=null; localRunning.current=false; setBusy(false); setLocalBusy(false); }
        }
    };
    const chooseDirectFiles = (files: File[]) => {
        if (active.current || !canAssemble || timelineCount || !files.length) return;
        setCommandPreview(null);
        try { setDirectFiles(orderDirectVideos(files)); setStatus(''); }
        catch(error) { setDirectFiles([]); setStatus(error instanceof Error ? error.message : String(error)); }
    };
    const previewCommand = () => {
        setCommandPreview(null);
        try {
            const plan=parseAssemblyCommand(assemblyCommand,directFiles.length,muteOriginalAudio);
            setCommandPreview({plan,files:directFiles,command:assemblyCommand,defaultMute:muteOriginalAudio});
            setStatus('Đã lập kế hoạch cục bộ. Kiểm tra rồi bấm Dựng theo lệnh.');
        } catch(error) { setStatus(error instanceof Error ? error.message : String(error)); }
    };
    const assembleDirect = async (commandPlan?:AssemblyCommandPlan) => {
        if (active.current || !canAssemble || timelineCount || !directFiles.length) return;
        const token = {}; active.current = token;
        setBusy(true); setDirectBusy(true); setProgress(0); setStatus('');
        const ownedUrls: string[] = [];
        let committed = false;
        const valid = () => active.current === token && latest.current.canAssemble && !latest.current.timelineCount;
        try {
            const ordered = commandPlan?filesForAssemblyPlan(directFiles,commandPlan):orderDirectVideos(directFiles);
            const media: MediaItem[] = [];
            const frames: {width:number;height:number}[] = [];
            for (const [index,file] of ordered.entries()) {
                if (!valid()) throw new Error('Đã dừng hoặc Timeline đã thay đổi.');
                const url = URL.createObjectURL(file.slice(0,file.size,externalClipMime(file)));
                ownedUrls.push(url);
                const metadata = await readClipMetadata(url);
                if (!valid()) throw new Error('Đã dừng hoặc Timeline đã thay đổi.');
                frames.push(metadata);
                media.push({id:'direct-video-'+Date.now()+'-'+index,name:file.name,type:'video',source:'upload',url,duration:metadata.duration});
                setProgress(index+1);
            }
            if (!valid()) throw new Error('Đã dừng hoặc Timeline đã thay đổi.');
            latest.current.onAssemble(media, commandPlan&&commandPlan.ratio!=='source'?commandPlan.ratio:chooseRoughCutAspectRatio(frames,ratio),commandPlan?commandPlan.muteOriginalAudio:muteOriginalAudio);
            committed = true;
            close();
        } catch(error) {
            if (active.current === token) setStatus(error instanceof Error ? error.message : String(error));
        } finally {
            if (!committed) ownedUrls.forEach(url=>URL.revokeObjectURL(url));
            if (active.current===token) { active.current=null; setBusy(false); setDirectBusy(false); }
        }
    };
    const importVideos = async (files: File[]) => {
        if (active.current || !files.length || !canAssemble || timelineCount) return;
        const token = {}; active.current = token; setBusy(true); setImporting(true); setProgress(0); setStatus('');
        const signature = productionShotSignature(shots);
        const valid = () => active.current === token && latest.current.canAssemble && !latest.current.timelineCount &&
            productionShotSignature(latest.current.shots) === signature;
        const staged: { shot: number; url: string }[] = [];
        let committed = false;
        try {
            const plan = planBatchVideoImport(files, shots);
            if (!plan.ready.length) { setStatus('Không có video mới. ' + plan.skipped.join(' ')); return; }
            for (const item of plan.ready) {
                if (!valid()) throw new Error('Dữ liệu đã thay đổi hoặc đã dừng.');
                const url = URL.createObjectURL(item.file.slice(0, item.file.size, externalClipMime(item.file)));
                staged.push({ shot: item.shot, url });
                try { await readClipMetadata(url); } catch (error) { throw new Error('Cảnh ' + item.shot + ': ' + (error instanceof Error ? error.message : String(error))); }
                if (!valid()) throw new Error('Dữ liệu đã thay đổi hoặc đã dừng.');
                setProgress(staged.length);
            }
            latest.current.onAttachVideos(staged);
            committed = true;
            assembleAfterImport.current = autoAssemble;
            setSelectedShot(null);
            setStatus('Đã nhập ' + staged.length + ' video. Bỏ qua ' + plan.skipped.length + ' cảnh đã có video.');
        } catch (error) {
            if (active.current === token) setStatus(error instanceof Error ? error.message : String(error));
        } finally {
            if (!committed) for (const item of staged) URL.revokeObjectURL(item.url);
            if (active.current === token) { active.current = null; setBusy(false); setImporting(false); }
        }
    };
    useEffect(() => {
        if (dialog.current && !dialog.current.open) dialog.current.showModal();
        return () => { active.current = null; ollamaAbort.current?.abort(); };
    }, []);
    const stop = () => {
        ollamaAbort.current?.abort(); ollamaAbort.current=null;
        assembleAfterImport.current = false;
        if(localRunning.current) { localCancelled.current=true; setStatus('Đang dừng đợt tạo. Cảnh đang chạy trên ComfyUI có thể vẫn tiếp tục; không gửi cảnh mới.'); return; }
        active.current = null; setBusy(false); setImporting(false); setDirectBusy(false); setStatus('Đã dừng. Không thay đổi Timeline.');
    };
    const close = () => { ollamaAbort.current?.abort(); active.current = null; dialog.current?.close(); props.onClose(); };
    const run = async () => {
        if (active.current || readiness.state !== 'ready' || !canAssemble) return;
        const token = {}; active.current = token; setBusy(true); setStatus(''); setProgress(0);
        const signature = productionShotSignature(shots);
        const valid = () => active.current === token && latest.current.canAssemble &&
            latest.current.timelineCount === 0 && productionShotSignature(latest.current.shots) === signature;
        try {
            const results = await inspectProductionVideos(shots, readClipMetadata, valid, done => setProgress(done));
            if (!valid()) throw new Error('Dữ liệu đã thay đổi. Hãy kiểm tra lại.');
            const media: MediaItem[] = results.map(({ shot, metadata }) => ({
                id: 'auto-video-shot-' + shot.shot + '-' + Date.now(),
                name: 'Cảnh ' + shot.shot + ': ' + (shot.description || '').slice(0,40),
                type: 'video', source: 'generated', url: shot.videoUrl!, duration: metadata.duration,
            }));
            latest.current.onAssemble(media, chooseRoughCutAspectRatio(results.map(r => r.metadata), ratio));
            close();
        } catch (error) {
            if (active.current === token) setStatus(error instanceof Error ? error.message : String(error));
        } finally { if (active.current === token) { active.current = null; setBusy(false); } }
    };
    useEffect(() => {
        if (assembleAfterImport.current && !busy && readiness.state === 'ready' && canAssemble && autoAssemble) {
            assembleAfterImport.current = false;
            void run();
        }
    }, [busy, readiness.state, canAssemble, autoAssemble]);
    return <dialog ref={dialog} className="reference-study-dialog" aria-labelledby="auto-production-title" onCancel={event => {event.preventDefault(); close();}}>
        <header className="reference-study-dialog__head">
            <div><h2 id="auto-production-title">Sản xuất nhanh</h2><p>{props.projectName || 'Dự án chưa đặt tên'}</p></div>
            <button type="button" className="app-button app-secondary" onClick={close}>Đóng</button>
        </header>
        <div className="reference-study-dialog__body space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
                <span>Video {readiness.videoCount}/{readiness.total} · Timeline {timelineCount} clip</span>
                <label>Tỷ lệ <select className="app-input ml-2" value={ratio} disabled={busy} onChange={event => setRatio(event.target.value as FastRatio)}><option>9:16</option><option>16:9</option><option>1:1</option><option>4:3</option><option>3:4</option></select></label>
            </div>
            <div className="flex flex-wrap gap-2">
                <button type="button" className="app-button app-secondary" disabled={busy} onClick={props.onReference}>Học từ video mẫu{referenceReady ? ' ✓' : ''}</button>
                <button type="button" className="app-button app-secondary" disabled={busy} onClick={() => props.onGo('script')}>Kịch bản{scriptReady ? ' ✓' : ''}</button>
                <button type="button" className="app-button app-secondary" disabled={busy} onClick={() => props.onGo('storyboard')}>Ảnh storyboard</button>
                <button type="button" className="app-button app-secondary" disabled={busy || !canAssemble} onClick={() => props.onGo('edit')}>Biên tập / âm thanh / phụ đề</button>
            </div>
            {!timelineCount && <section className="space-y-2 border rounded-lg p-3">
                <strong>Dựng nhanh từ video có sẵn</strong>
                <p className="text-xs">Không cần kịch bản hay storyboard. Tự sắp xếp theo tên tệp (1, 2, 3…), nối liền các clip và giữ nguyên video gốc. Chạy trên máy, không gọi AI.</p>
                <input ref={directInput} type="file" accept=".mp4,.webm,video/mp4,video/webm" multiple className="hidden"
                    onChange={event=>{const files=Array.from(event.currentTarget.files||[]);event.currentTarget.value='';chooseDirectFiles(files);}} />
                <button type="button" className="app-button app-secondary w-full" disabled={busy || !canAssemble}
                    onClick={()=>directInput.current?.click()}
                    onDragOver={event=>{if(Array.from(event.dataTransfer.types).includes('Files')) {event.preventDefault();event.stopPropagation();}}}
                    onDrop={event=>{event.preventDefault();event.stopPropagation();chooseDirectFiles(Array.from(event.dataTransfer.files));}}>
                    Chọn hoặc kéo thả video có sẵn {directFiles.length ? '· '+directFiles.length+' clip' : ''}
                </button>
                {directFiles.length>0 && <ol className="list-decimal pl-6 text-sm max-h-36 overflow-auto">{directFiles.map(file=><li key={file.name}>{file.name}</li>)}</ol>}
                <label className="flex items-center gap-2"><input type="checkbox" checked={muteOriginalAudio} disabled={busy} onChange={event=>setMuteOriginalAudio(event.target.checked)}/> Tắt âm thanh gốc để lồng tiếng sau</label>
                <button className="app-button app-primary" disabled={busy || !canAssemble || !directFiles.length} type="button" onClick={()=>void assembleDirect()}>Dựng ngay {directFiles.length || ''} clip</button>
                <p className="text-xs">Tỷ lệ nguồn đồng nhất sẽ được giữ nguyên khi dựng ngay. Không tự thay bản dựng đã có; chuyển cảnh, giọng đọc và xuất phim vẫn là bước riêng.</p>
                <div className="space-y-2 border rounded-lg p-2">
                    <strong>Dựng theo câu lệnh tiếng Việt (cục bộ)</strong>
                    <textarea aria-label="Câu lệnh dựng phim" className="app-input w-full" rows={2} maxLength={500} disabled={busy} value={assemblyCommand}
                        onChange={event=>{setAssemblyCommand(event.target.value);setCommandPreview(null);}}/>
                    <p className="text-xs">Lệnh hỗ trợ: dựng/ghép N clip theo tên tăng hoặc giảm dần; tắt/giữ âm thanh gốc; tỷ lệ 9:16, 16:9, 1:1, 4:3, 3:4 hoặc gốc. Ngăn cách các phần bằng dấu chấm phẩy. Chưa hiểu lệnh tự do ngoài các thao tác này, không gửi dữ liệu tới AI.</p>
                    <button className="app-button app-secondary" type="button" disabled={busy||!canAssemble||!directFiles.length||!assemblyCommand.trim()} onClick={previewCommand}>Kiểm tra câu lệnh</button>
                    {commandPreview&&commandPreview.files===directFiles&&commandPreview.command===assemblyCommand&&commandPreview.defaultMute===muteOriginalAudio&&<div className="space-y-2 border rounded p-2" aria-label="Kế hoạch dựng phim">
                        <p>{commandPreview.plan.count} clip · {commandPreview.plan.ratio==='source'?'Giữ tỷ lệ nguồn nếu đồng nhất':commandPreview.plan.ratio} · {commandPreview.plan.muteOriginalAudio?'Tắt âm thanh gốc':'Giữ âm thanh gốc'}</p>
                        <ol className="list-decimal pl-6 text-sm max-h-36 overflow-auto">{filesForAssemblyPlan(directFiles,commandPreview.plan).map(file=><li key={file.name}>{file.name}</li>)}</ol>
                        <button className="app-button app-primary" disabled={busy||!canAssemble} type="button" onClick={()=>void assembleDirect(commandPreview.plan)}>Dựng theo lệnh</button>
                    </div>}
                </div>
            </section>}
            <section className="space-y-2 border rounded-lg p-3">
                <label className="flex flex-wrap gap-2 items-center"><strong>Kỹ năng theo chủ đề</strong>
                    <select className="app-input" aria-label="Kỹ năng video" value={skillChoice} disabled={busy} onChange={event=>setSkillChoice(event.target.value)}>
                        <option value="auto">Tự gợi ý từ ý tưởng</option>
                        {VIDEO_SKILLS.map(item=><option key={item.id} value={item.id}>{item.title}</option>)}
                        {customSkills.map(item=><option key={item.id} value={item.id}>{item.title} (Riêng)</option>)}
                    </select>
                </label>
                <p className="text-sm">{skillChoice==='auto'?'Đề xuất: ':''}<strong>{skill.title}</strong> — {skill.summary}</p>
                <details><summary className="cursor-pointer text-xs">Xem hướng dẫn của kỹ năng</summary><p className="text-xs">{skill.planning}</p></details>
                <CustomVideoSkillManager skills={customSkills} busy={busy} selectedId={skillChoice} onSelect={setSkillChoice} onChange={items=>{setCustomSkills(items);return saveCustomSkills(items);}}/>
                <p className="text-xs">Áp dụng khi tạo danh sách cảnh (Ollama hoặc AI web) và chuẩn bị prompt video. Không thay các cảnh đã lưu, không tự gọi thêm AI; có thể chọn lại chủ đề trong phiên này.</p>
            </section>
            <ProductionCostControls cost={cost} busy={busy} jobs={paidJobs}/>
            <FreeAiFinder saved={savedAi} onChange={updateSavedAi} busy={busy} onSelectVideo={id=>{setToolId(id);cost.setEstimate('');}}/>
            {!shots.length && !timelineCount && <section className="space-y-2 border rounded-lg p-3">
                <strong>Ý tưởng → danh sách cảnh</strong>
                <textarea className="app-input w-full" rows={3} value={idea} disabled={busy} placeholder="Nhập ý tưởng hoặc kịch bản..." onChange={e => setIdea(e.target.value)} />
                <div className="flex flex-wrap items-center gap-2">
                    <label>Số cảnh <input className="app-input w-20" type="number" min={1} max={30} value={count} onChange={e=>setCount(Number(e.target.value))}/></label>
                    <button className="app-button app-primary" type="button" disabled={!idea.trim() || busy} onClick={() => void preparePlan()}>Sao chép yêu cầu tạo cảnh</button>
                    <a className="app-button app-secondary" href="https://gemini.google.com/" target="_blank" rel="noopener noreferrer">Mở Gemini Web</a>
                </div>
                <div className="space-y-2 border rounded-lg p-2">
                    <strong>AI cục bộ Ollama — tạo cảnh tự động</strong>
                    <p className="text-xs">Cần Ollama và mô hình GGUF đã cài trên máy. Không tự tải mô hình, không dùng khóa API, không chuyển sang AI trả phí. Trước khi gửi ý tưởng, hãy tắt tính năng cloud trong Ollama và khởi động lại.</p>
                    <a className="app-button app-secondary" href="https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features" target="_blank" rel="noopener noreferrer">Hướng dẫn tắt Ollama Cloud</a>
                    <label className="flex items-center gap-2"><input type="checkbox" checked={ollamaCloudDisabled} disabled={busy} onChange={event=>setOllamaCloudDisabled(event.target.checked)}/> Tôi đã tắt Ollama Cloud và khởi động lại (Creative Studio chưa thể tự xác minh cài đặt này).</label>
                    <div className="flex flex-wrap gap-2 items-center">
                        <button className="app-button app-secondary" type="button" disabled={busy || !canAssemble} onClick={()=>void runOllama(false)}>Tìm mô hình trên máy</button>
                        <select aria-label="Mô hình Ollama" className="app-input" disabled={busy || !ollamaModels.length} value={ollamaModel} onChange={event=>setOllamaModel(event.target.value)}><option value="">Chọn mô hình</option>{ollamaModels.map(model=><option key={model}>{model}</option>)}</select>
                        <button type="button" className="app-button app-primary" disabled={busy || !canAssemble || !idea.trim() || !ollamaModel || !ollamaCloudDisabled || !Number.isInteger(count) || count<1 || count>30} onClick={()=>void runOllama(true)}>AI tự tạo {count} cảnh</button>
                    </div>
                </div>
                <p className="text-xs">Dán yêu cầu vào AI web bạn chọn; sao chép mảng JSON trả về và dán bên dưới. Không gọi API.</p>
                <textarea className="app-input w-full" rows={3} value={planInput} disabled={busy} placeholder="Dán JSON danh sách cảnh..." onChange={e=>setPlanInput(e.target.value)}/>
                <button className="app-button app-primary" type="button" disabled={!planInput.trim() || busy || !canAssemble} onClick={createPlan}>Nhập danh sách cảnh</button>
            </section>}
            {shots.length > 0 && !timelineCount && <section className="space-y-2 border rounded-lg p-3">
                <strong>Tự tạo và nhập video · Wan 2.2 5B cục bộ</strong>
                <p className="text-xs">Cần ComfyUI chạy trên chính máy này và mô hình đã cài trong AI cục bộ. Không gửi prompt tới Flow/Muse, không gọi API đám mây hay tự tải mô hình. GPU và dung lượng đĩa là điều kiện bắt buộc. Chỉ dùng ảnh đã nhập từ máy.</p>
                <div className="flex flex-wrap gap-2 items-center">
                    <label>Giây/cảnh <input className="app-input w-20" type="number" min={2} max={5} step={1} value={localSeconds} disabled={busy} onChange={e=>setLocalSeconds(Number(e.target.value))}/></label>
                    <button className="app-button app-primary" type="button" disabled={busy || !canAssemble || cost.kind!=='free' || !readiness.missing.length} onClick={()=>void renderLocalBatch()}>Tự tạo {readiness.missing.length} video cục bộ</button>
                </div>
                <p className="text-xs">Dừng chỉ ngừng gửi cảnh tiếp theo; tác vụ hiện tại trên ComfyUI có thể vẫn chạy. Nếu xảy ra lỗi, giữ các cảnh đã tạo thành công khi dự án chưa thay đổi. Không ghi đè video có sẵn.</p>
            </section>}
            {shots.length > 0 && <section className="space-y-2 border rounded-lg p-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                    <strong>Tạo video từng cảnh</strong>
                    <select className="app-input" value={toolId} disabled={busy} onChange={e=>{setToolId(e.target.value);cost.setEstimate('');}}>
                        {EXTERNAL_VIDEO_TOOLS.map(t=><option key={t.id} value={t.id}>{t.label} — Web</option>)}
                        {savedAi.filter(t=>t.webVideo).map(t=><option key={t.id} value={t.id}>{t.label} — Web (đã lưu)</option>)}
                    </select>
                </div>
                <div className="flex flex-wrap gap-2">
                    <button className="app-button app-secondary" type="button" disabled={busy || !readiness.missing.length} onClick={()=>void exportMissingPrompts(false)}>Sao chép tất cả prompt còn thiếu ({readiness.missing.length})</button>
                    <button className="app-button app-secondary" type="button" disabled={busy || !readiness.missing.length} onClick={()=>void exportMissingPrompts(true)}>Tải tệp prompt TXT</button>
                </div>
                <div className="flex flex-wrap gap-1">
                    {shots.map(s=><button type="button" key={s.shot} className={'app-button ' + (selected?.shot===s.shot?'app-primary':'app-secondary')} disabled={busy} aria-pressed={selected?.shot===s.shot} onClick={()=>setSelectedShot(s.shot)} title={s.videoUrl?'Đã có video':'Chưa có video'}>{s.shot}{s.videoUrl?' ✓':''}</button>)}
                </div>
                {selected && <>
                    <div className="flex gap-2 items-start">
                        {(selected.startFrameUrl || selected.imageUrl) && <img className="h-20 w-14 object-contain rounded" src={selected.startFrameUrl || selected.imageUrl} alt={'Ảnh cảnh '+selected.shot}/>}
                        <div><strong>Cảnh {selected.shot}</strong><p>{selected.description}</p><p className="text-xs">Tên video cần lưu: shot-{String(selected.shot).padStart(3,'0')}.mp4</p></div>
                    </div>
                    <div className="flex flex-wrap gap-2">
                        <button className="app-button app-primary" type="button" disabled={busy} onClick={()=>void copyShot()}>Sao chép prompt</button>
                        {tool && <a className="app-button app-secondary" href={tool.url} target="_blank" rel="noopener noreferrer" aria-disabled={busy || !costDecision.allowed} onClick={e=>{if(busy || !confirmExternalCost(cost,paidJobs)) e.preventDefault();}}>Mở {tool.label} để tạo</a>}
                        {tool && cost.kind === 'paid' && <a className="app-button app-secondary" href={tool.url} target="_blank" rel="noopener noreferrer">Xem báo giá {tool.label}</a>}
                        <button className="app-button app-secondary" type="button" disabled={busy || !(selected.startFrameUrl || selected.imageUrl)} onClick={()=>void downloadFrame()}>Tải ảnh cảnh</button>
                        <button className="app-button app-secondary" type="button" disabled={busy} onClick={()=>props.onGo('filming')}>Thay video / quay nâng cao</button>
                    </div>
                    <p className="text-xs">Prompt yêu cầu không tự sinh lời thoại hoặc nhạc; lồng tiếng Việt sau. Nếu chưa có ảnh, dùng prompt văn bản và ảnh nhân vật của bạn nếu công cụ hỗ trợ.</p>
                </>}
                <input ref={videoInput} type="file" accept=".mp4,.webm,video/mp4,video/webm" multiple className="hidden" onChange={event=>{const files=Array.from(event.currentTarget.files||[]);event.currentTarget.value='';void importVideos(files);}}/>
                <button type="button" className="app-button app-secondary w-full" style={{borderStyle:'dashed',outline:dragging?'2px solid #0ea5e9':undefined}}
                    aria-disabled={busy || !canAssemble || !!timelineCount}
                    onClick={()=>{if(!busy && canAssemble && !timelineCount) videoInput.current?.click();}}
                    onDragOver={e=>{if(!Array.from(e.dataTransfer.types).includes('Files'))return;e.preventDefault();e.stopPropagation();e.dataTransfer.dropEffect=busy||!canAssemble||timelineCount?'none':'copy';setDragging(!busy&&canAssemble&&!timelineCount);}}
                    onDragLeave={()=>setDragging(false)}
                    onDrop={e=>{e.preventDefault();e.stopPropagation();setDragging(false);void importVideos(Array.from(e.dataTransfer.files));}}>
                    {importing?'Đang kiểm tra video…':'Nhập / kéo thả video theo số cảnh'} · {readiness.videoCount}/{readiness.total}
                </button>
                <p className="text-xs">Chỉ nhập MP4/WebM có tên shot-001…; không thay clip đã có. Không gửi video lên mạng.</p>
                <label className="flex items-center gap-2"><input type="checkbox" checked={autoAssemble} disabled={busy || !!timelineCount || !canAssemble} onChange={e=>{setAutoAssemble(e.target.checked);if(!e.target.checked)assembleAfterImport.current=false;}}/> Tự dựng khi nhập đủ video</label>
            </section>}
            {readiness.state === 'needs-storyboard' && <p role="status">Nhập ý tưởng hoặc kịch bản để tạo danh sách cảnh.</p>}
            {readiness.state === 'needs-video' && <p role="status">Đang chờ video các cảnh: {readiness.missing.join(', ')}. Tạo video bằng công cụ web, sau đó kéo thả vào đây.</p>}
            {readiness.state === 'invalid-shots' && <p role="alert">Danh sách cảnh bị trùng số. Kiểm tra storyboard trước.</p>}
            {readiness.state === 'existing-timeline' && <p role="status">Timeline đã có dữ liệu. Bảo toàn bản dựng hiện tại; không tự ghi đè.</p>}
            {readiness.state === 'ready' && <p role="status">Đủ video để kiểm tra và dựng bản nháp.</p>}
            <button type="button" className="app-button app-primary" disabled={busy || !canAssemble || readiness.state !== 'ready'} onClick={() => void run()}>Bắt đầu dựng tự động</button>
            {busy && <><progress className="w-full" value={progress} max={Math.max(1,directBusy ? directFiles.length : readiness.total)} /><p role="status">{localBusy ? 'Đã tạo cục bộ: ' : importing ? 'Đã kiểm tra tệp nhập: ' : 'Đã kiểm tra video: '}{progress}/{directBusy ? directFiles.length : readiness.total}</p><button type="button" className="app-button app-secondary" onClick={stop}>Dừng</button></>}
            {status && <p role="status">{status}</p>}
            <p className="text-xs">Lựa chọn chi phí áp dụng cho chuyển giao video web và Muse API ở Quay phim; không kiểm soát các API khác. Tạo video web bằng tài khoản của bạn hoặc tự tạo bằng mô hình cục bộ đã cài. Giới hạn miễn phí tùy dịch vụ. Chưa tự động gửi prompt sang Flow/Muse; âm thanh và phụ đề hoàn thiện ở Biên tập.</p>
        </div>
    </dialog>;
}
