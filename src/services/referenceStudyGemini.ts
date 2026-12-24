import { GoogleGenAI } from '@google/genai';
import { runSelectedMedia } from './productionGateway';
import { parseStudyAiReport, studyAiInstruction, validateStudyAiRequest, type StudyAiFrame, type StudyAiReport } from './referenceStudyAi';
import { recordUsage } from '../utils/usageTracker';

/** Direct Gemini only; no local-model routing, implicit fallback, or application retry. */
export async function analyzeStudyFramesWithGemini(modelInput: string, frames: StudyAiFrame[], confirmed: boolean, signal: AbortSignal): Promise<StudyAiReport> {
    const model = validateStudyAiRequest(modelInput, frames, confirmed);
    const apiKey = process.env.API_KEY || localStorage.getItem('gemini_api_key');
    if (!apiKey) throw new Error('Chưa có khóa Gemini API trong Cài đặt.');
    if (signal.aborted) throw new Error('Đã hủy phân tích.');
    const ai = new GoogleGenAI({ apiKey });
    const parts = [{ text: studyAiInstruction() }, ...frames.flatMap(frame => [
        { text: `Ảnh tĩnh tại khoảng ${frame.time.toFixed(2)} giây.` },
        { inlineData: { mimeType: 'image/jpeg', data: frame.base64 } }
    ])];
    const response = await runSelectedMedia(() => ai.models.list({ config: { pageSize: 200 } }), model, 'generateContent', () => {
        if (signal.aborted) throw new Error('Đã hủy trước khi gửi ảnh.');
        return ai.models.generateContent({ model, contents: { parts }, config: { responseMimeType: 'application/json', maxOutputTokens: 4096 } });
    });
    recordUsage({ provider: 'gemini', model, kind: 'analysis', units: 1, unitLabel: 'request', note: 'Reference study (selected stills)' });
    if (signal.aborted) throw new Error('Đã dừng nhận kết quả.');
    return parseStudyAiReport(response.text || '');
}
