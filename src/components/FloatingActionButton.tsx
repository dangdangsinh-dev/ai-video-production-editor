import React, { useEffect, useRef, useState } from 'react';
import { AudioIcon, MagicWandIcon, MessageIcon, XIcon } from './icons';

interface FloatingActionButtonProps {
  onAssistantClick: () => void;
  onLiveClick: () => void;
  showLiveAction?: boolean;
  placement?: 'floating' | 'toolbar';
}

const FloatingActionButton: React.FC<FloatingActionButtonProps> = ({
  onAssistantClick,
  onLiveClick,
  showLiveAction = true,
  placement = 'floating',
}) => {
  const [isOpen, setIsOpen] = useState(false);
  const dockRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!isOpen) return;
    const onPointer = (event: MouseEvent) => {
      if (!dockRef.current?.contains(event.target as Node)) setIsOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setIsOpen(false);
    };
    document.addEventListener('mousedown', onPointer);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onPointer);
      document.removeEventListener('keydown', onKey);
    };
  }, [isOpen]);

  return (
    <div ref={dockRef} className={`ai-tool-dock ${placement === 'toolbar' ? 'ai-tool-dock--toolbar' : ''} ${isOpen ? 'ai-tool-dock--open' : ''}`}>
      <div className="ai-tool-dock__panel">
        {isOpen && (
          <div className="ai-tool-dock__menu" role="menu" aria-label="AI tools">
            <button
              type="button"
              onClick={() => { onAssistantClick(); setIsOpen(false); }}
              className="ai-tool-dock__item"
              title="AI Assistant"
            >
              <MessageIcon className="ai-tool-dock__item-icon" />
              <span>
                <strong>Ask AI</strong>
                <small>Text assistant</small>
              </span>
            </button>
            {showLiveAction && (
              <button
                type="button"
                onClick={() => { onLiveClick(); setIsOpen(false); }}
                className="ai-tool-dock__item"
                title="Live Conversation"
              >
                <AudioIcon className="ai-tool-dock__item-icon" />
                <span>
                  <strong>Live</strong>
                  <small>Voice session</small>
                </span>
              </button>
            )}
          </div>
        )}
        <button
          type="button"
          onClick={() => setIsOpen(!isOpen)}
          className="ai-tool-dock__trigger"
          aria-label={isOpen ? 'Close AI tools' : 'Open AI tools'}
          aria-expanded={isOpen}
          title="AI Tools – Trợ lý và trò chuyện trực tiếp"
        >
          {isOpen ? <XIcon className="ai-tool-dock__trigger-icon" /> : <MagicWandIcon className="ai-tool-dock__trigger-icon" />}
          <span>
            <strong>{placement === 'toolbar' ? 'AI' : 'AI Tools'}</strong>
            {placement !== 'toolbar' && <small>{isOpen ? 'Close menu' : 'Assistant and live'}</small>}
          </span>
        </button>
      </div>
    </div>
  );
};

export default FloatingActionButton;
