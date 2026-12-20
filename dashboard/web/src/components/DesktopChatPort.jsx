import React, { useEffect, useRef, useState } from 'react';
import { MessageSquare, ChevronDown, ChevronUp, Send, Loader2, Volume2, Square } from 'lucide-react';
import { Badge } from './ui';

/**
 * DesktopChatPort (F4 Live — Docked permanently under the left navigation rail)
 * Equal-status peer to SnowLuma QQ, Hermes App/CLI, and Feishu.
 * Clones QQ message presentation rules: 03:00 daily session reset, 【换条】 bubbles,
 * diagnostic withholding, and zero-emoji contextual approval rephrasing.
 */
export default function DesktopChatPort({
  collapsed,
  onToggleCollapse,
  scope,
  highlight,
  messages,
  sending,
  typing,
  day,
  onSendChat,
  playingAudio = '',
  onPlayAudio,
}) {
  const [draft, setDraft] = useState('');
  const listRef = useRef(null);
  const inputRef = useRef(null);

  useEffect(() => {
    if (!collapsed && listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [messages, sending, typing, collapsed]);

  useEffect(() => {
    if (highlight && !collapsed) {
      inputRef.current?.focus();
    }
  }, [highlight, collapsed]);

  const submit = (e) => {
    e?.preventDefault();
    const text = draft.trim();
    if (!text || sending) return;
    setDraft('');
    onSendChat(text);
  };

  return (
    <section
      data-port="DesktopChatPort"
      data-dock="sidebar-bottom"
      className={`mt-3 pt-3 border-t border-zinc-200/80 dark:border-zinc-800 flex flex-col transition-all ${
        collapsed ? 'shrink-0' : 'flex-1 min-h-[240px]'
      }`}
    >
      <div
        className={`rounded-2xl border flex flex-col overflow-hidden transition-colors ${
          collapsed ? '' : 'flex-1 min-h-0'
        } ${
          highlight
            ? 'border-emerald-500/80 ring-2 ring-emerald-500/20 bg-emerald-50/40 dark:bg-emerald-950/30'
            : 'border-zinc-200/80 dark:border-zinc-800 bg-zinc-50 dark:bg-zinc-950'
        }`}
      >
        {/* Header */}
        <button
          type="button"
          onClick={onToggleCollapse}
          className="px-3 py-2.5 flex items-center justify-between gap-2 border-b border-zinc-200/60 dark:border-zinc-800/80 bg-white/80 dark:bg-zinc-900/80 cursor-pointer shrink-0"
        >
          <span className="flex items-center gap-1.5 text-xs font-semibold text-zinc-900 dark:text-zinc-100">
            <MessageSquare className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
            桌面聊天窗
          </span>
          <span className="flex items-center gap-1.5">
            <Badge tone="emerald">已接入</Badge>
            {collapsed ? (
              <ChevronUp className="w-3.5 h-3.5 text-zinc-400" />
            ) : (
              <ChevronDown className="w-3.5 h-3.5 text-zinc-400" />
            )}
          </span>
        </button>

        {/* Persistent Body */}
        {!collapsed && (
          <>
            <div
              ref={listRef}
              className="flex-1 min-h-0 overflow-y-auto p-2.5 space-y-2 text-xs leading-relaxed"
            >
              {!messages?.length ? (
                <div className="rounded-xl bg-emerald-50/60 dark:bg-emerald-950/25 border border-emerald-200/60 dark:border-emerald-900/40 p-2.5 text-[11px] text-zinc-600 dark:text-zinc-400 space-y-1">
                  <div className="font-medium text-emerald-700 dark:text-emerald-300">
                    与 QQ / 飞书 / Hermes 平等接入
                  </div>
                  <p>沿用 QQ 分泡、03:00 日切与无 emoji 语境转述规则。</p>
                  <div className="text-[10px] text-zinc-400 pt-0.5">
                    {day || '今日'} · 范围：{scope}
                  </div>
                </div>
              ) : (
                messages.map((m, idx) => (
                  <div
                    key={idx}
                    className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
                  >
                    <div
                      className={`max-w-[88%] px-2.5 py-1.5 rounded-xl whitespace-pre-wrap break-words text-[11.5px] leading-relaxed ${
                        m.role === 'user'
                          ? 'bg-emerald-600 text-white rounded-br-sm'
                          : 'bg-white dark:bg-zinc-900 text-zinc-800 dark:text-zinc-200 border border-zinc-200/70 dark:border-zinc-800 rounded-bl-sm'
                      }`}
                    >
                      {m.text && m.text !== '（语音消息）' && <div>{m.text}</div>}
                      {m.audio_file && (
                        <button
                          type="button"
                          onClick={() => onPlayAudio?.(m.audio_file)}
                          className={`${
                            m.text && m.text !== '（语音消息）' ? 'mt-1.5 ' : ''
                          }inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11px] font-medium transition-colors cursor-pointer ${
                            playingAudio === m.audio_file
                              ? 'bg-emerald-600 text-white'
                              : 'bg-emerald-500/15 hover:bg-emerald-500/25 text-emerald-700 dark:text-emerald-300 border border-emerald-500/25'
                          }`}
                        >
                          {playingAudio === m.audio_file ? (
                            <Square className="w-3 h-3 fill-current animate-pulse" />
                          ) : (
                            <Volume2 className="w-3.5 h-3.5" />
                          )}
                          <span>{playingAudio === m.audio_file ? '正在播放…' : '语音消息'}</span>
                          {m.audio_sec ? <span className="opacity-80">{m.audio_sec}&quot;</span> : null}
                        </button>
                      )}
                    </div>
                  </div>
                ))
              )}
              {(sending || typing) && (
                <div className="flex justify-start">
                  <div className="px-2.5 py-1.5 rounded-xl bg-white dark:bg-zinc-900 border border-zinc-200/70 dark:border-zinc-800 text-[11px] text-zinc-400 inline-flex items-center gap-1.5">
                    <Loader2 className="w-3 h-3 animate-spin text-emerald-500" />
                    {typing ? '正在输入…' : '正在回复…'}
                  </div>
                </div>
              )}
            </div>

            {/* Pinned Input Bar */}
            <form
              onSubmit={submit}
              className="p-2 border-t border-zinc-200/70 dark:border-zinc-800 bg-white/80 dark:bg-zinc-900/80 shrink-0"
            >
              <div className="flex items-center gap-1.5">
                <input
                  ref={inputRef}
                  value={draft}
                  disabled={sending}
                  onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                      submit(e);
                    }
                  }}
                  placeholder={`和 Péliane 聊聊 (${scope})…`}
                  className="flex-1 min-w-0 text-[11.5px] px-2.5 py-1.5 rounded-lg bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-700 text-zinc-900 dark:text-zinc-100 placeholder:text-zinc-400 focus:outline-none focus:ring-2 focus:ring-emerald-500/30 disabled:opacity-50"
                />
                <button
                  type="submit"
                  disabled={sending || !draft.trim()}
                  aria-label="发送"
                  className="p-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
                >
                  <Send className="w-3.5 h-3.5" />
                </button>
              </div>
            </form>
          </>
        )}
      </div>
    </section>
  );
}
