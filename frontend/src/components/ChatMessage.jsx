import React, { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import { Bot, User, Copy, Check, ThumbsUp, ThumbsDown } from 'lucide-react';

// Normalize model output so list-like text renders as a real list:
// "- item" / "* item" lines are already real markdown bullets, "• item"
// lines are converted to "- item", and several "• item" points crammed
// on one line ("• A • B • C") are split into one bullet line per point.
function normalizeListText(text) {
  if (!text) return '';
  const out = [];
  for (const rawLine of String(text).split('\n')) {
    const line = rawLine;
    const bulletCount = (line.match(/•/g) || []).length;
    if (bulletCount >= 2) {
      const parts = line.split('•').map((p) => p.trim()).filter(Boolean);
      const startsWithBullet = line.trimStart().startsWith('•');
      parts.forEach((part, i) => {
        if (i === 0 && !startsWithBullet) out.push(part);
        else out.push(`- ${part}`);
      });
      continue;
    }
    if (bulletCount === 1 && line.trimStart().startsWith('•')) {
      const item = line.slice(line.indexOf('•') + 1).trim();
      if (item) out.push(`- ${item}`);
      continue;
    }
    out.push(line);
  }
  return out.join('\n');
}

const markdownComponents = {
  p: ({ children }) => <p className="mb-3 last:mb-0">{children}</p>,
  ul: ({ children }) => <ul className="list-disc pl-5 mb-3 space-y-1.5 last:mb-0">{children}</ul>,
  ol: ({ children }) => <ol className="list-decimal pl-5 mb-3 space-y-1.5 last:mb-0">{children}</ol>,
  li: ({ children }) => <li className="leading-relaxed">{children}</li>,
  strong: ({ children }) => <strong className="font-semibold text-slate-900">{children}</strong>,
  em: ({ children }) => <em className="not-italic">{children}</em>,
  h1: ({ children }) => <h3 className="text-base font-semibold text-slate-900 mb-2 mt-1">{children}</h3>,
  h2: ({ children }) => <h3 className="text-base font-semibold text-slate-900 mb-2 mt-1">{children}</h3>,
  h3: ({ children }) => <h3 className="text-sm font-semibold text-slate-900 mb-2 mt-1">{children}</h3>,
  a: ({ children, href }) => <a href={href} target="_blank" rel="noreferrer" className="text-teal-700 underline underline-offset-2">{children}</a>,
  code: ({ children }) => <code className="bg-slate-100 rounded px-1 py-0.5 text-[13px]">{children}</code>,
  pre: ({ children }) => <pre className="bg-slate-100 rounded-xl p-3 text-[13px] overflow-x-auto mb-3 last:mb-0">{children}</pre>,
  blockquote: ({ children }) => <blockquote className="border-l-2 border-teal-600 pl-3 mb-3 last:mb-0 text-slate-600">{children}</blockquote>,
  hr: () => <hr className="border-slate-200 my-3" />,
};

export default function ChatMessage({ message, onRate }) {
  const isUser = message.role === 'user';
  const [copied, setCopied] = useState(false);

  const copyText = () => {
    navigator.clipboard.writeText(message.content);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className={`flex w-full mb-6 ${isUser ? 'justify-end' : 'justify-start'}`}>
      <div className={`flex max-w-3xl ${isUser ? 'flex-row-reverse' : 'flex-row'} items-start gap-3.5`}>
        {/* Avatar */}
        <div className={`
          w-9 h-9 rounded-xl flex items-center justify-center flex-shrink-0 shadow-xs
          ${isUser
            ? 'bg-teal-700 text-white'
            : 'bg-white border border-slate-200 text-teal-600 shadow-xs'
          }
        `}>
          {isUser ? <User className="w-5 h-5" /> : <Bot className="w-5 h-5" />}
        </div>

        {/* Message Bubble */}
        <div className="flex flex-col group">
          <div className={`
            rounded-2xl px-5 py-4 text-sm leading-relaxed
            ${isUser
              ? 'bg-teal-700 text-white rounded-tr-xs shadow-xs'
              : 'bg-white text-slate-800 border border-slate-200/90 rounded-tl-xs shadow-xs'
            }
          `}>
            {/* Message Text: assistant messages render as clean formatted markdown, user messages as plain text */}
            {isUser ? (
              <div className="whitespace-pre-wrap font-normal break-words">
                {message.content}
              </div>
            ) : (
              <div className="font-normal break-words [&>*:first-child]:mt-0">
                <ReactMarkdown components={markdownComponents}>{normalizeListText(message.content || '')}</ReactMarkdown>
              </div>
            )}

            {/* Action Bar: rating thumbs + copy, assistant messages only */}
            {!isUser && (
              <div className="mt-3 pt-2 border-t border-slate-100 flex items-center justify-end gap-1 text-xs text-slate-400">
                {message.id && onRate && (
                  <>
                    <button
                      onClick={() => onRate(message.rating === 'up' ? null : 'up')}
                      className={`p-1 rounded hover:bg-slate-50 transition-colors ${message.rating === 'up' ? 'text-teal-600 bg-teal-50' : 'hover:text-slate-700'}`}
                      title="Good answer"
                      aria-label="Rate answer up"
                    >
                      <ThumbsUp className={`w-3.5 h-3.5 ${message.rating === 'up' ? 'fill-teal-600' : ''}`} />
                    </button>
                    <button
                      onClick={() => onRate(message.rating === 'down' ? null : 'down')}
                      className={`p-1 rounded hover:bg-slate-50 transition-colors ${message.rating === 'down' ? 'text-teal-600 bg-teal-50' : 'hover:text-slate-700'}`}
                      title="Bad answer"
                      aria-label="Rate answer down"
                    >
                      <ThumbsDown className={`w-3.5 h-3.5 ${message.rating === 'down' ? 'fill-teal-600' : ''}`} />
                    </button>
                  </>
                )}
                <button
                  onClick={copyText}
                  className="flex items-center space-x-1 hover:text-slate-700 transition-colors p-1 rounded hover:bg-slate-50"
                  title="Copy response"
                >
                  {copied ? <Check className="w-3.5 h-3.5 text-emerald-600" /> : <Copy className="w-3.5 h-3.5" />}
                  <span className="text-[11px]">{copied ? 'Copied' : 'Copy'}</span>
                </button>
              </div>
            )}
          </div>

          {/* Timestamp: user messages only */}
          {message.timestamp && isUser && (
            <span className={`text-[10px] text-slate-400 mt-1 px-1 ${isUser ? 'text-right' : 'text-left'}`}>
              {new Date(message.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

