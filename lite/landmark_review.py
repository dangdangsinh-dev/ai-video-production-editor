"""Manual scoring of mouth-motion candidates, never a lip-sync or speech score."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import threading

from landmark_local_check import MAX_REPORT, stable_digest, validate_report
from mouth_landmarks import FPS, MAX_FRAMES, _roi_pixels


def parse_labels(text, frames):
    """One-based transition index i compares zero-based frames i-1 and i."""
    if type(frames) is not int or not 1 <= frames <= MAX_FRAMES:
        raise ValueError("Số khung không hợp lệ.")
    if not isinstance(text, str) or not text.strip() or len(text) > 4000:
        raise ValueError("Nhập các khoảng nhãn: 1-5:move; 6-10:still.")
    labels = {}
    for item in text.split(';'):
        match = re.fullmatch(r'\s*(\d{1,3})(?:\s*-\s*(\d{1,3}))?\s*:\s*(move|still|unknown)\s*', item)
        if not match:
            raise ValueError("Nhãn không hợp lệ; dùng move, still hoặc unknown.")
        start = int(match[1]); end = int(match[2] or match[1])
        if not 1 <= start <= end < frames:
            raise ValueError("Khoảng nhãn ngoài clip; khung 0 không có chuyển tiếp.")
        for i in range(start, end + 1):
            if i in labels:
                raise ValueError("Các khoảng nhãn không được chồng lấn.")
            labels[i] = match[3]
    return labels


def compare_report(report, label_text):
    report = validate_report(report)
    labels = parse_labels(label_text, report['frames'])
    active = {i for start, end in report['motion_windows']
              for i in range(round(start * FPS), round(end * FPS))}
    counts = dict(tp=0, tn=0, fp=0, fn=0, model_unknown=0, manual_unknown=0)
    disagreements = []
    for i, label in sorted(labels.items()):
        if label == 'unknown':
            counts['manual_unknown'] += 1
        elif report['deltas'][i] is None:
            counts['model_unknown'] += 1
            disagreements.append({'frame': i, 'manual': label, 'model': 'unknown'})
        else:
            predicted = 'move' if i in active else 'still'
            key = ('tp' if label == 'move' else 'fp') if predicted == 'move' else ('tn' if label == 'still' else 'fn')
            counts[key] += 1
            if label != predicted:
                disagreements.append({'frame': i, 'manual': label, 'model': predicted})
    tp, tn, fp, fn = (counts[k] for k in ('tp','tn','fp','fn'))
    compared = tp + tn + fp + fn
    def ratio(a, b): return round(a / b, 4) if b else None
    return {**counts, 'labeled': len(labels), 'unlabeled': report['frames'] - 1 - len(labels),
            'compared': compared, 'coverage': ratio(compared, compared + counts['model_unknown']),
            'precision': ratio(tp, tp + fp), 'recall': ratio(tp, tp + fn),
            'agreement': ratio(tp + tn, compared), 'disagreements': disagreements,
            'review_only': True, 'note': 'Geometry motion vs manual visual labels only; not speech, identity or lip-sync accuracy.'}


def review_file(report_path, video_path, label_text, *, cancel=None):
    report_path = Path(report_path)
    with report_path.open('rb') as stream:
        raw = stream.read(MAX_REPORT + 1)
    if len(raw) > MAX_REPORT:
        raise ValueError("Báo cáo quá lớn.")
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result: raise ValueError("Khóa JSON trùng.")
            result[key] = value
        return result
    document = json.loads(raw.decode('utf-8'), object_pairs_hook=unique)
    if (not isinstance(document, dict) or type(document.get('schemaVersion')) is not int
            or document['schemaVersion'] != 1 or document.get('review_only') is not True
            or type(document.get('fps')) is not int or document['fps'] != FPS):
        raise ValueError("Báo cáo không đúng phiên bản kiểm tra landmark.")
    for key in ('video_sha256', 'model_sha256'):
        if not isinstance(document.get(key), str) or not re.fullmatch('[0-9a-f]{64}', document[key]):
            raise ValueError("Thiếu SHA-256 hợp lệ.")
    _roi_pixels(document.get('roi'), 100, 100)
    if stable_digest(video_path, cancel or threading.Event()) != document['video_sha256']:
        raise ValueError("Clip không khớp SHA-256 của báo cáo.")
    result = compare_report(document.get('report'), label_text)
    return {**result, 'video_sha256': document['video_sha256'], 'model_sha256': document['model_sha256'],
            'roi': document['roi'], 'fps': FPS}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report'); parser.add_argument('video'); parser.add_argument('labels')
    args = parser.parse_args()
    try:
        print(json.dumps(review_file(args.report, args.video, args.labels), ensure_ascii=False, indent=2))
    except (ValueError, OSError, RuntimeError) as error:
        parser.exit(2, f'Lỗi: {error}\n')


if __name__ == '__main__': main()
