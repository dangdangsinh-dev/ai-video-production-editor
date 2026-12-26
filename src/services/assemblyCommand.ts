import type { FastRatio } from './fastProduction.ts';
import { orderDirectVideos } from './directVideoAssembly.ts';

export type AssemblyCommandPlan = {
    order:'asc'|'desc';
    muteOriginalAudio:boolean;
    ratio:'source'|FastRatio;
    count:number;
};
const fold=(value:string)=>value.normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/đ/gi,'d').toLowerCase().replace(/\s+/g,' ').trim();
/** A limited, deterministic command language. Reject entire commands if any part is unsupported. */
export function parseAssemblyCommand(command:string, availableCount:number, defaultMute:boolean):AssemblyCommandPlan {
    if(!Number.isInteger(availableCount)||availableCount<1||availableCount>30)throw new Error('Chọn 1–30 clip trước.');
    if(!command.trim()||command.length>500)throw new Error('Nhập câu lệnh ngắn, tối đa 500 ký tự.');
    const clauses=fold(command.replace(/\r?\n/g,';')).replace(/[.!?]+$/,'').split(/\s*[,;\n]\s*|\s+va\s+/).filter(Boolean);
    let count=availableCount,order:'asc'|'desc'='asc',muteOriginalAudio=defaultMute,ratio:AssemblyCommandPlan['ratio']='source';
    let hasAssemble=false,hasCount=false,hasOrder=false,hasMute=false,hasRatio=false;
    for(const clause of clauses){
        const assembly=clause.match(/^(?:hay )?(?:dung|ghep|noi)(?: phim| video)?(?: (?:tat ca|\d{1,2}) (?:clip|canh|video)| (?:clip|canh|video))?(?: theo (?:thu tu )?(?:ten(?: tep)?|so)(?: (tang dan|giam dan))?| theo thu tu)?$/);
        if(assembly){
            if(hasAssemble)throw new Error('Chỉ nhập một yêu cầu dựng phim.');
            hasAssemble=true;
            const requested=clause.match(/\b(\d{1,2}) (?:clip|canh|video)\b/);
            if(requested){count=Number(requested[1]);hasCount=true;}
            if(assembly[1]||/ theo /.test(clause)){order=assembly[1]==='giam dan'?'desc':'asc';hasOrder=true;}
            continue;
        }
        const orderClause=clause.match(/^(?:sap xep )?(?:theo )?(?:ten(?: tep)?|so|thu tu)(?: (tang dan|giam dan))$/);
        if(orderClause){
            if(hasOrder)throw new Error('Thứ tự được ghi nhiều lần.');
            order=orderClause[1]==='giam dan'?'desc':'asc';hasOrder=true;continue;
        }
        if(/^(?:tat|bo|loai bo) (?:toan bo )?(?:am thanh|tieng) goc$/.test(clause)||/^(?:giu|giu nguyen) (?:am thanh|tieng) goc$/.test(clause)){
            if(hasMute)throw new Error('Âm thanh gốc được yêu cầu nhiều lần.');
            muteOriginalAudio=!clause.startsWith('giu');hasMute=true;continue;
        }
        const ratioClause=clause.match(/^(?:(?:ty le|khung hinh) )?(9:16|16:9|1:1|4:3|3:4|goc)$/);
        if(ratioClause){
            if(hasRatio)throw new Error('Tỷ lệ được ghi nhiều lần.');
            ratio=ratioClause[1]==='goc'?'source':ratioClause[1] as FastRatio;hasRatio=true;continue;
        }
        if(clause==='giu ty le goc'||clause==='giu nguyen ty le goc'){
            if(hasRatio)throw new Error('Tỷ lệ được ghi nhiều lần.');ratio='source';hasRatio=true;continue;
        }
        throw new Error('Chưa hỗ trợ phần lệnh: '+clause+'. Không thực hiện một phần lệnh; hãy sửa câu lệnh.');
    }
    if(!hasAssemble)throw new Error('Bắt đầu bằng “Dựng … clip” hoặc “Ghép … clip”.');
    if(hasCount&&count!==availableCount)throw new Error('Lệnh yêu cầu '+count+' clip nhưng đã chọn '+availableCount+'. Hãy chọn đúng số clip; không tự bỏ clip.');
    return {count,order,muteOriginalAudio,ratio};
}
export function filesForAssemblyPlan<T extends Pick<File,'name'|'type'|'size'>>(files:readonly T[],plan:AssemblyCommandPlan):T[]{
    if(files.length!==plan.count)throw new Error('Số clip đã thay đổi. Lập lại kế hoạch.');
    const ordered=orderDirectVideos(files);
    return plan.order==='desc'?ordered.reverse():ordered;
}
