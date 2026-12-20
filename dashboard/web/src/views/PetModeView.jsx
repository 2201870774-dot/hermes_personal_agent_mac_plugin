import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  MessageSquare,
  Pin,
  PinOff,
  LayoutDashboard,
  X,
  Send,
  Loader2,
  MousePointerClick,
  Volume2,
  VolumeX,
  Mic,
  MicOff,
} from 'lucide-react';
import { decodeBase64Json, postBridge } from '../bridge';
import { lipSyncPlayer } from '../audio/lipSyncPlayer';
import { scheduleBubbleReveal } from '../utils/typingPacing';
import VrmStageCanvas from '../components/VrmStageCanvas';

function pokeLineForState(zone, metrics) {
  const get = (k, d = 50) => Number((metrics || []).find((m) => m.key === k)?.value ?? d);
  const sleepy = get('sleepy', 15);
  const irked = get('irked', 8);
  const indulgent = get('indulgent', 22);
  if (sleepy >= 55) return '有点犯困了，但你有事叫我我都在。';
  if (irked >= 40) return zone === 'head' ? '别光顾着戳我，手头的事忙完了吗。' : '嗯，我在听呢，说正事吧。';
  if (indulgent >= 55) return '难得偷个懒，要不要歇两分钟聊会儿闲天？';
  return zone === 'head' ? '嗯？我在呢，随时叫我。' : '我在旁边看着呢，需要帮忙直接说。';
}

/**
 * PetModeView (F5-4 — Real-Time Voice Conversation + Dual-Band Lip-Sync + Backchanneling + Push-to-Talk)
 * Backchanneling, segmented TTS playback & dual-band lip-sync inspired by momori777/Artemis (Apache 2.0).
 */
export default function PetModeView() {
  const [agentProfile, setAgentProfile] = useState(null);
  const [vrmData, setVrmData] = useState(null);
  const [vrmaData, setVrmaData] = useState(null);
  const [zoomPct, setZoomPct] = useState(100);
  const [messages, setMessages] = useState([]);
  const [whisper, setWhisper] = useState(null);
  const [pokeBubble, setPokeBubble] = useState('');
  const [chatOpen, setChatOpen] = useState(false);
  const [pinned, setPinned] = useState(true);
  const [voiceOn, setVoiceOn] = useState(true);
  const [typing, setTyping] = useState(false);
  const cancelRevealRef = useRef(() => {});
  const textQueueRef = useRef({ items: [], timer: null, firstAt: 0 });
  const [recording, setRecording] = useState(false);
  const [draft, setDraft] = useState('');
  const [sending, setSending] = useState(false);
  const [hovered, setHovered] = useState(false);

  const listRef = useRef(null);
  const voiceOnRef = useRef(voiceOn);
  voiceOnRef.current = voiceOn;

  // Pre-cached backchannel audio (zero-latency playback while Hermes thinks)
  const backchannelClipRef = useRef(null);
  const backchannelTimerRef = useRef(0);
  // Segmented TTS playback queue (supports instant interruption on new turn)
  const ttsQueueRef = useRef([]);
  const ttsPlayingRef = useRef(false);
  const ttsSeqRef = useRef(0);

  const cancelAllAudio = useCallback(() => {
    window.clearTimeout(backchannelTimerRef.current);
    ttsQueueRef.current = [];
    ttsPlayingRef.current = false;
    ttsSeqRef.current += 1;
    lipSyncPlayer.stop();
  }, []);

  const requestNextTts = useCallback(() => {
    if (!voiceOnRef.current || ttsPlayingRef.current || ttsQueueRef.current.length === 0) return;
    const nextItem = ttsQueueRef.current.shift();
    if (!nextItem) return;
    if (typeof nextItem === 'object' && nextItem.audio_b64) {
      const seqSnap = ttsSeqRef.current;
      ttsPlayingRef.current = true;
      lipSyncPlayer.playBase64Wav(nextItem.audio_b64, () => {
        if (ttsSeqRef.current !== seqSnap) return;
        ttsPlayingRef.current = false;
        requestNextTts();
      });
      return;
    }
    const nextText = typeof nextItem === 'string' ? nextItem.trim() : '';
    if (!nextText || nextText === '（语音消息）') {
      requestNextTts();
      return;
    }
    ttsPlayingRef.current = true;
    postBridge({ type: 'tts_speak', seq: String(ttsSeqRef.current), text: nextText });
  }, []);

  const flushTextQueue = useCallback(() => {
    const q = textQueueRef.current;
    if (q.timer) {
      window.clearTimeout(q.timer);
      q.timer = null;
    }
    if (!q.items.length) return;
    const merged = q.items.join('\n');
    q.items = [];
    q.firstAt = 0;
    setSending(true);
    postBridge({ type: 'chat_send', scope: '个人', text: merged });

    // Backchanneling: if voice is enabled and clip is pre-cached, play a <1s natural filler after 450ms
    if (voiceOnRef.current && backchannelClipRef.current?.audio_b64) {
      const clip = backchannelClipRef.current;
      backchannelTimerRef.current = window.setTimeout(() => {
        setPokeBubble(clip.text);
        lipSyncPlayer.playBase64Wav(clip.audio_b64, () => {
          setPokeBubble((cur) => (cur === clip.text ? '' : cur));
        });
      }, 450);
    }
  }, []);

  const submitText = useCallback(
    (rawText, { immediate = false } = {}) => {
      const text = (rawText || '').trim();
      if (!text || sending) return;
      cancelAllAudio();
      setDraft('');
      setMessages((prev) => [...prev, { role: 'user', text, at: Math.floor(Date.now() / 1000) }]);
      const q = textQueueRef.current;
      q.items.push(text);
      const now = Date.now();
      if (!q.firstAt) q.firstAt = now;
      if (q.timer) window.clearTimeout(q.timer);
      if (immediate || text.startsWith('/') || /紧急|救急/.test(text)) {
        flushTextQueue();
        return;
      }
      const remaining = Math.max(0, 5500 - (now - q.firstAt));
      const waitMs = Math.min(1800, remaining);
      if (waitMs <= 0) {
        flushTextQueue();
      } else {
        q.timer = window.setTimeout(flushTextQueue, waitMs);
      }
    },
    [sending, cancelAllAudio, flushTextQueue]
  );

  const submitTextRef = useRef(submitText);
  submitTextRef.current = submitText;

  useEffect(() => {
    document.documentElement.style.background = 'transparent';
    document.body.style.background = 'transparent';
    return () => cancelAllAudio();
  }, [cancelAllAudio]);

  useEffect(() => {
    if (chatOpen && listRef.current) {
      listRef.current.scrollTop = listRef.current.scrollHeight;
    }
  }, [messages, sending, chatOpen]);

  useEffect(() => {
    window.receive = (b64) => {
      try {
        const parsed = decodeBase64Json(b64);
        if (!parsed || parsed.error) {
          setSending(false);
          if (parsed?.type === 'stt_error') {
            setRecording(false);
            setPokeBubble(parsed.error);
            window.setTimeout(() => setPokeBubble(''), 3500);
          }
          return false;
        }
        if (parsed.type === 'stt_partial') {
          setDraft(parsed.text || '');
          return true;
        }
        if (parsed.type === 'stt_final') {
          setRecording(false);
          const spoken = (parsed.text || '').trim();
          if (spoken) {
            submitTextRef.current(spoken, { immediate: true });
          }
          return true;
        }
        if (parsed.type === 'pet_backchannel') {
          if (parsed.audio_b64) {
            backchannelClipRef.current = { text: parsed.text, audio_b64: parsed.audio_b64 };
          }
          return true;
        }
        if (parsed.type === 'chat_audio_data') {
          if (parsed.audio_b64) {
            lipSyncPlayer.playBase64Wav(parsed.audio_b64);
          }
          return true;
        }
        if (parsed.type === 'tts_audio') {
          if (String(parsed.seq) !== String(ttsSeqRef.current)) {
            ttsPlayingRef.current = false;
            return true;
          }
          if (parsed.audio_b64 && voiceOnRef.current) {
            lipSyncPlayer.playBase64Wav(parsed.audio_b64, () => {
              ttsPlayingRef.current = false;
              requestNextTts();
            });
          } else {
            ttsPlayingRef.current = false;
            requestNextTts();
          }
          return true;
        }
        if (parsed.type === 'avatar_data') {
          if (parsed.data_b64) {
            setVrmData({ name: parsed.name, data_b64: parsed.data_b64 });
          }
          // Warm up 1 cached backchannel clip in background after VRM loads
          window.setTimeout(() => {
            postBridge({ type: 'pet_backchannel', text: '嗯嗯', turn_seq: 'init' });
          }, 800);
          return true;
        }
        if (parsed.type === 'vrma_data') {
          if (parsed.data_b64) {
            setVrmaData({ name: parsed.name, data_b64: parsed.data_b64 });
          }
          return true;
        }
        if (parsed.type === 'chat_reply' || parsed.type === 'chat_history') {
          window.clearTimeout(backchannelTimerRef.current);
          setSending(false);
          cancelRevealRef.current?.();
          const mediaAudio = Array.isArray(parsed.media_audio_b64)
            ? parsed.media_audio_b64.filter(Boolean)
            : [];
          const useVoicePacing =
            parsed.type === 'chat_reply' &&
            voiceOnRef.current &&
            ((Array.isArray(parsed.bubbles) && parsed.bubbles.length > 0) || mediaAudio.length > 0);
          if (parsed.type === 'chat_reply' && !useVoicePacing && Array.isArray(parsed.messages)) {
            cancelRevealRef.current = scheduleBubbleReveal({
              messages: parsed.messages,
              bubbles: parsed.bubbles,
              pacingMult: parsed.pacing_mult || 1.0,
              structured: Boolean(parsed.structured),
              onUpdate: setMessages,
              onTypingChange: setTyping,
            });
          } else if (Array.isArray(parsed.messages)) {
            setTyping(false);
            setMessages(parsed.messages);
          }
          if (useVoicePacing) {
            lipSyncPlayer.stop();
            setPokeBubble('');
            const textItems = (parsed.bubbles || []).filter((b) => b && b !== '（语音消息）');
            const audioItems = mediaAudio.map((audio_b64) => ({ audio_b64 }));
            ttsQueueRef.current = [...audioItems, ...textItems];
            ttsPlayingRef.current = false;
            ttsSeqRef.current += 1;
            requestNextTts();
          }
          return true;
        }
        if (parsed.type === 'pet_poll') {
          if (parsed.agent_profile) setAgentProfile(parsed.agent_profile);
          setWhisper(parsed.whisper || null);
          return true;
        }
        if (parsed.type === 'pet_whisper_dismissed') {
          setWhisper(null);
          return true;
        }
        if (parsed.agent_profile) setAgentProfile(parsed.agent_profile);
        if (parsed.desktop_chat?.messages) setMessages(parsed.desktop_chat.messages);
        if (parsed.avatar_assets?.active) {
          window.setTimeout(() => {
            postBridge({ type: 'avatar_load', name: parsed.avatar_assets.active });
          }, 150);
          if (parsed.avatar_assets.animations?.length) {
            window.setTimeout(() => {
              postBridge({ type: 'vrma_load', name: parsed.avatar_assets.animations[0].name });
            }, 1400);
          }
        }
        return true;
      } catch {
        setSending(false);
        return false;
      }
    };
    postBridge({ scope: '个人', action: '', section: 'all_v2' });

    const timer = window.setInterval(() => {
      if (!document.hidden) postBridge({ type: 'pet_poll' });
    }, 60000);
    const firstPoll = window.setTimeout(() => postBridge({ type: 'pet_poll' }), 4500);
    return () => {
      window.clearInterval(timer);
      window.clearTimeout(firstPoll);
    };
  }, [requestNextTts]);

  const toggleChat = useCallback(() => {
    setChatOpen((prev) => {
      const next = !prev;
      postBridge({ type: 'pet_resize', mode: next ? 'chat' : 'compact' });
      return next;
    });
  }, []);

  const togglePin = useCallback(() => {
    setPinned((prev) => {
      const next = !prev;
      postBridge({ type: 'pet_pin', pinned: next ? '1' : '0' });
      return next;
    });
  }, []);

  const toggleVoice = useCallback(() => {
    setVoiceOn((prev) => {
      const next = !prev;
      if (!next) cancelAllAudio();
      return next;
    });
  }, [cancelAllAudio]);

  const toggleMic = useCallback(() => {
    if (sending) return;
    if (recording) {
      setRecording(false);
      postBridge({ type: 'stt_stop' });
    } else {
      cancelAllAudio();
      if (!chatOpen) {
        setChatOpen(true);
        postBridge({ type: 'pet_resize', mode: 'chat' });
      }
      setRecording(true);
      setDraft('');
      postBridge({ type: 'stt_start' });
    }
  }, [recording, sending, chatOpen, cancelAllAudio]);

  const handlePoke = useCallback(
    (zone) => {
      const line = pokeLineForState(zone, agentProfile?.metrics);
      setPokeBubble(line);
      window.clearTimeout(window.__pokeTimer);
      window.__pokeTimer = window.setTimeout(() => setPokeBubble(''), 3500);
    },
    [agentProfile]
  );

  const recentBubbles = messages.slice(-6);

  return (
    <div
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => setHovered(false)}
      className="w-screen h-screen flex flex-col justify-between p-1.5 select-none overflow-hidden"
      style={{ background: 'transparent' }}
    >
      {/* Floating Hover Action Pill */}
      <div
        className={`flex items-center justify-center transition-opacity duration-200 ${
          hovered || chatOpen || recording ? 'opacity-100' : 'opacity-0'
        }`}
      >
        <div className="inline-flex items-center gap-1 px-2 py-1 rounded-full bg-zinc-900/80 text-zinc-100 border border-white/15 backdrop-blur-md shadow-lg text-[11px]">
          <button
            type="button"
            onClick={toggleMic}
            title={recording ? '停止录音并发送' : '点按说话（本地中文语音识别）'}
            className={`p-1 rounded-full cursor-pointer transition-colors ${
              recording ? 'bg-rose-600 text-white animate-pulse' : 'hover:bg-white/15 text-emerald-300'
            }`}
          >
            {recording ? <MicOff className="w-3.5 h-3.5" /> : <Mic className="w-3.5 h-3.5" />}
          </button>
          <button
            type="button"
            onClick={toggleVoice}
            title={voiceOn ? '语音播报已开启（点此静音）' : '语音已静音（点此开启 Perlica 播报）'}
            className={`p-1 rounded-full cursor-pointer transition-colors ${
              voiceOn ? 'text-emerald-400 hover:bg-white/15' : 'text-zinc-500 hover:bg-white/15'
            }`}
          >
            {voiceOn ? <Volume2 className="w-3.5 h-3.5" /> : <VolumeX className="w-3.5 h-3.5" />}
          </button>
          <button
            type="button"
            onClick={toggleChat}
            title="快捷对话"
            className={`p-1 rounded-full cursor-pointer transition-colors ${
              chatOpen ? 'bg-emerald-600 text-white' : 'hover:bg-white/15'
            }`}
          >
            <MessageSquare className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={togglePin}
            title={pinned ? '取消置顶' : '窗口置顶'}
            className={`p-1 rounded-full cursor-pointer transition-colors ${
              pinned ? 'text-emerald-400 hover:bg-white/15' : 'text-zinc-400 hover:bg-white/15'
            }`}
          >
            {pinned ? <Pin className="w-3.5 h-3.5" /> : <PinOff className="w-3.5 h-3.5" />}
          </button>
          <button
            type="button"
            onClick={() => postBridge({ type: 'pet_clickthrough', enabled: '1' })}
            title="开启鼠标点击穿透（菜单 ⌘T 可恢复交互）"
            className="p-1 rounded-full hover:bg-white/15 text-zinc-300 cursor-pointer"
          >
            <MousePointerClick className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setZoomPct(100)}
            title="滚轮缩放 20%–150%，点击复位 100%"
            className={`px-1.5 py-0.5 rounded-full text-[10px] font-mono cursor-pointer transition-colors ${
              zoomPct === 100 ? 'text-zinc-300 hover:bg-white/15' : 'bg-emerald-600/80 text-white'
            }`}
          >
            {zoomPct}%
          </button>
          <button
            type="button"
            onClick={() => postBridge({ type: 'pet_open_main' })}
            title="打开成长手记主窗"
            className="p-1 rounded-full hover:bg-white/15 cursor-pointer"
          >
            <LayoutDashboard className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => {
              cancelAllAudio();
              postBridge({ type: 'pet_toggle' });
            }}
            title="隐藏桌宠"
            className="p-1 rounded-full hover:bg-rose-500/40 cursor-pointer"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      </div>

      {/* Proactive Whisper or Backchannel/Poke Reaction Bubble */}
      {!chatOpen && (pokeBubble || whisper) && (
        <div className="px-1 z-10">
          <div className="rounded-2xl bg-zinc-900/90 text-zinc-100 border border-emerald-500/30 backdrop-blur-md shadow-xl px-3 py-2 text-[11px] leading-relaxed">
            {pokeBubble ? (
              <p>{pokeBubble}</p>
            ) : (
              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2 text-[10px] text-emerald-300">
                  <span>{whisper.kind}</span>
                  <button
                    type="button"
                    onClick={() => postBridge({ type: 'pet_whisper_dismiss', id: whisper.id })}
                    className="text-zinc-400 hover:text-zinc-100 cursor-pointer"
                  >
                    知道了
                  </button>
                </div>
                <p className="text-zinc-200">{whisper.text}</p>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Transparent Full-Body 3D VRM Stage (scroll 20%–150% zoom, click to poke, real lip-sync) */}
      <div className="flex-1 min-h-0 relative flex items-center justify-center">
        {vrmData?.data_b64 ? (
          <VrmStageCanvas
            vrmBase64={vrmData.data_b64}
            vrmaBase64={vrmaData?.data_b64 || ''}
            metrics={agentProfile?.metrics}
            fpsCap={30}
            speaking={sending}
            theme="dark"
            zoomPct={zoomPct}
            onZoomChange={setZoomPct}
            onPoke={handlePoke}
          />
        ) : (
          <div
            onClick={() => handlePoke('head')}
            className="w-24 h-24 rounded-3xl bg-gradient-to-br from-emerald-500/90 to-teal-600/90 text-white flex items-center justify-center text-3xl font-serif font-semibold shadow-2xl border border-white/20 cursor-pointer"
          >
            P
          </div>
        )}
      </div>

      {/* Compact Floating Quick-Chat Bubble with Push-to-Talk Mic */}
      {chatOpen && (
        <div className="rounded-2xl bg-zinc-900/90 text-zinc-100 border border-white/15 backdrop-blur-md shadow-2xl overflow-hidden flex flex-col max-h-[195px]">
          <div ref={listRef} className="flex-1 overflow-y-auto p-2.5 space-y-1.5 text-[11px]">
            {recentBubbles.length === 0 ? (
              <div className="text-zinc-400 text-center py-2">点麦克风说话，或直接打字…</div>
            ) : (
              recentBubbles.map((m, idx) => (
                <div key={idx} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                    <div
                      className={`max-w-[88%] px-2.5 py-1 rounded-xl whitespace-pre-wrap break-words ${
                        m.role === 'user'
                          ? 'bg-emerald-600 text-white'
                          : 'bg-zinc-800/95 text-zinc-100 border border-white/10'
                      }`}
                    >
                      {m.text && m.text !== '（语音消息）' && <div>{m.text}</div>}
                      {m.audio_file && (
                        <button
                          type="button"
                          onClick={() => postBridge({ type: 'chat_audio_load', name: m.audio_file })}
                          className={`${
                            m.text && m.text !== '（语音消息）' ? 'mt-1 ' : ''
                          }inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-300 text-[10px] cursor-pointer`}
                        >
                          <Volume2 className="w-3 h-3" />
                          <span>语音消息{m.audio_sec ? ` ${m.audio_sec}"` : ''}</span>
                        </button>
                      )}
                    </div>
                </div>
              ))
            )}
            {(sending || typing) && (
              <div className="inline-flex items-center gap-1 text-zinc-400 text-[10px]">
                <Loader2 className="w-3 h-3 animate-spin text-emerald-400" />
                {typing ? '正在输入…' : pokeBubble || '正在回复…'}
              </div>
            )}
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              submitText(draft);
            }}
            className="p-1.5 border-t border-white/10 flex items-center gap-1.5"
          >
            <button
              type="button"
              onClick={toggleMic}
              disabled={sending}
              aria-label="语音输入"
              className={`p-1.5 rounded-lg cursor-pointer transition-colors ${
                recording ? 'bg-rose-600 text-white animate-pulse' : 'bg-zinc-800 text-emerald-300 hover:bg-zinc-700'
              }`}
            >
              {recording ? <MicOff className="w-3 h-3" /> : <Mic className="w-3 h-3" />}
            </button>
            <input
              value={draft}
              disabled={sending}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  submitText(draft);
                }
              }}
              placeholder={recording ? '正在聆听… 再点麦克风发送' : '说话或打字…'}
              className="flex-1 min-w-0 px-2.5 py-1 text-[11px] rounded-lg bg-zinc-950/80 border border-white/15 text-zinc-100 placeholder:text-zinc-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={sending || !draft.trim()}
              aria-label="发送"
              className="p-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white disabled:opacity-40 cursor-pointer"
            >
              <Send className="w-3 h-3" />
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
