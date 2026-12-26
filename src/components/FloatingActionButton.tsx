import React, { useState } from 'react';
import { AudioIcon, MagicWandIcon, MessageIcon, XIcon } from './icons';

interface FloatingActionButtonProps {
  onAssistantClick: () => void;
  onLiveClick: () => void;
  showLiveAction?: boolean;
}

const FloatingActionButton: React.FC<FloatingActionButtonProps> = ({
  onAssistantClick,
  onLiveClick,
  showLiveAction = true,
}) => {
  const [isOpen, setIsOpen] = useState(false);

  return (
    <div className={`ai-tool-dock ${isOpen ? 'ai-tool-dock--open' : ''}`}>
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
          title={isOpen ? 'Close AI tools' : 'Open AI tools'}
          style={{ width: 40, height: 40, minWidth: 40, minHeight: 40, padding: 8, justifyContent: 'center' }}
        >
          {isOpen ? <XIcon className="ai-tool-dock__trigger-icon" /> : <MagicWandIcon className="ai-tool-dock__trigger-icon" />}

        </button>
      </div>
    </div>
  );
};

export default FloatingActionButton;
