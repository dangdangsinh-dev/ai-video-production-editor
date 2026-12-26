import React, { useEffect, useRef } from 'react';
import ReferenceVideoStudyPanel from './ReferenceVideoStudyPanel';

type Props = {
    projectName?: string | null;
    direction?: string;
    onApply: (direction: string) => void;
    onClose: () => void;
};

/** A shortcut into the same project-owned study tools, without changing editor navigation. */
export default function ReferenceVideoStudyDialog({ projectName, direction, onApply, onClose }: Props) {
    const dialogRef = useRef<HTMLDialogElement>(null);
    useEffect(() => {
        const dialog = dialogRef.current;
        if (dialog && !dialog.open) dialog.showModal();
    }, []);

    const closeDialog = () => {
        dialogRef.current?.close();
        onClose();
    };

    return (
        <dialog
            ref={dialogRef}
            className="reference-study-dialog"
            aria-labelledby="reference-study-dialog-title"
            onCancel={event => { event.preventDefault(); closeDialog(); }}
        >
            <header className="reference-study-dialog__head">
                <div>
                    <h2 id="reference-study-dialog-title">Học từ video mẫu</h2>
                    <p>Dự án: {projectName || 'Chưa đặt tên'}</p>
                </div>
                <button type="button" className="app-button app-secondary" onClick={closeDialog}>Đóng</button>
            </header>
            <div className="reference-study-dialog__body project-hub">
                <ReferenceVideoStudyPanel direction={direction} onApply={onApply} initiallyOpen />
            </div>
        </dialog>
    );
}
