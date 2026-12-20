import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  Sparkles,
  Brain,
  CalendarDays,
  Radio,
  Activity,
  Compass,
  SlidersHorizontal,
  RefreshCw,
  Sun,
  Moon,
  MessageSquare,
  Download,
} from 'lucide-react';
import { decodeBase64Json, postBridge } from './bridge';
import { lipSyncPlayer } from './audio/lipSyncPlayer';
import { scheduleBubbleReveal } from './utils/typingPacing';
import { Badge, Button, ConfirmModal, DossierModal } from './components/ui';
import DesktopChatPort from './components/DesktopChatPort';
import InstallWizardModal from './components/InstallWizardModal';
import HomeView from './views/HomeView';
import MemoryView from './views/MemoryView';
import CalendarView from './views/CalendarView';
import ChannelsView from './views/ChannelsView';
import InteractionsView from './views/InteractionsView';
import ExploreView from './views/ExploreView';
import SystemView from './views/SystemView';

const WORKSPACES = [
  { id: 'home', label: '近况工作台', icon: Sparkles },
  { id: 'memory', label: '记忆与图谱', icon: Brain },
  { id: 'calendar', label: '日历与日程', icon: CalendarDays },
  { id: 'channels', label: '消息与通道', icon: Radio },
  { id: 'interactions', label: '互动与画像', icon: Activity },
  { id: 'explore', label: '探索与成长', icon: Compass },
  { id: 'system', label: '系统与存储', icon: SlidersHorizontal },
];

export default function App() {
  const [tab, setTab] = useState('home');
  const [scope, setScope] = useState('个人');
  const [scopeInput, setScopeInput] = useState('个人');
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [toast, setToast] = useState('');
  const [confirmState, setConfirmState] = useState(null);
  const [showDossier, setShowDossier] = useState(false);
  const [installStatus, setInstallStatus] = useState(null);
  const [showInstaller, setShowInstaller] = useState(false);
  const [installing, setInstalling] = useState(false);
  const [installResult, setInstallResult] = useState(null);
  const [chatCollapsed, setChatCollapsed] = useState(false);
  const [chatHighlight, setChatHighlight] = useState(false);
  const [chatMessages, setChatMessages] = useState([]);
  const [chatDay, setChatDay] = useState('');
  const [chatSending, setChatSending] = useState(false);
  const [chatTyping, setChatTyping] = useState(false);
  const cancelRevealRef = useRef(() => {});
  const chatQueueRef = useRef({ items: [], timer: null, firstAt: 0, scope: '个人' });
  const [stageMode, setStageMode] = useState(() => {
    try {
      return window.localStorage?.getItem('peliane_stage_mode') || '30';
    } catch {
      return '30';
    }
  });
  const [vrmData, setVrmData] = useState(null);
  const [vrmaData, setVrmaData] = useState(null);
  const [vrmLoading, setVrmLoading] = useState(false);
  const [playingAudio, setPlayingAudio] = useState('');
  const audioCacheRef = useRef(new Map());
  const playingAudioRef = useRef('');
  playingAudioRef.current = playingAudio;
  const [theme, setTheme] = useState(() =>
    window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
  );

  const focusDockedChat = useCallback(() => {
    setChatCollapsed(false);
    setChatHighlight(true);
    window.clearTimeout(window.__chatHiTimer);
    window.__chatHiTimer = window.setTimeout(() => setChatHighlight(false), 1800);
  }, []);

  const tabRef = useRef(tab);
  tabRef.current = tab;
  const requestedScopeRef = useRef(scope);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark');
  }, [theme]);

  const playChatAudio = useCallback((fileName) => {
    if (!fileName) return;
    if (playingAudioRef.current === fileName) {
      lipSyncPlayer.stop();
      setPlayingAudio('');
      return;
    }
    const cached = audioCacheRef.current.get(fileName);
    if (cached) {
      setPlayingAudio(fileName);
      lipSyncPlayer.playBase64Wav(cached, () => {
        setPlayingAudio((cur) => (cur === fileName ? '' : cur));
      });
      return;
    }
    setPlayingAudio(fileName);
    postBridge({ type: 'chat_audio_load', name: fileName });
  }, []);

  const showToast = useCallback((msg) => {
    if (!msg) return;
    setToast(msg);
    window.clearTimeout(window.__toastTimer);
    window.__toastTimer = window.setTimeout(() => setToast(''), 4200);
  }, []);

  const send = useCallback((action = '', nextScope = scope) => {
    requestedScopeRef.current = nextScope;
    setLoading(true);
    postBridge({ scope: nextScope, action, section: 'all_v2' });
  }, [scope]);

  const flushChatQueue = useCallback(() => {
    const q = chatQueueRef.current;
    if (q.timer) {
      window.clearTimeout(q.timer);
      q.timer = null;
    }
    if (!q.items.length) return;
    const merged = q.items.join('\n');
    const targetScope = q.scope || scope;
    q.items = [];
    q.firstAt = 0;
    setChatSending(true);
    postBridge({ type: 'chat_send', scope: targetScope, text: merged });
  }, [scope]);

  const sendChat = useCallback((text) => {
    const clean = (text || '').trim();
    if (!clean || chatSending) return;
    setChatMessages((prev) => [...prev, { role: 'user', text: clean, at: Math.floor(Date.now() / 1000) }]);
    const q = chatQueueRef.current;
    q.items.push(clean);
    q.scope = scope;
    const now = Date.now();
    if (!q.firstAt) q.firstAt = now;
    if (q.timer) window.clearTimeout(q.timer);
    if (clean.startsWith('/') || /紧急|救急/.test(clean)) {
      flushChatQueue();
      return;
    }
    const remaining = Math.max(0, 5500 - (now - q.firstAt));
    const waitMs = Math.min(1800, remaining);
    if (waitMs <= 0) {
      flushChatQueue();
    } else {
      q.timer = window.setTimeout(flushChatQueue, waitMs);
    }
  }, [scope, chatSending, flushChatQueue]);

  const saveUserProfile = useCallback((profileObj) => {
    setLoading(true);
    postBridge({ type: 'user_profile_save', profile_json: JSON.stringify(profileObj) });
  }, []);

  const saveAgentProfile = useCallback((profileObj) => {
    setLoading(true);
    postBridge({ type: 'agent_profile_save', profile_json: JSON.stringify(profileObj) });
  }, []);

  const resetAgentMetrics = useCallback(() => {
    setLoading(true);
    postBridge({ type: 'agent_profile_reset' });
  }, []);

  const ackAgentSoul = useCallback(() => {
    setLoading(true);
    postBridge({ type: 'agent_soul_ack' });
  }, []);

  const loadAvatar = useCallback((modelName = '') => {
    setVrmLoading(true);
    postBridge({ type: 'avatar_load', name: modelName });
  }, []);

  const selectVrma = useCallback((animName = '') => {
    if (!animName) {
      setVrmaData(null);
      return;
    }
    postBridge({ type: 'vrma_load', name: animName });
  }, []);

  const revealAvatarDir = useCallback(() => {
    postBridge({ type: 'avatar_reveal_dir' });
  }, []);

  const changeStageMode = useCallback((mode) => {
    setStageMode(mode);
    try {
      window.localStorage?.setItem('peliane_stage_mode', mode);
    } catch {}
    if (mode !== 'off' && !vrmData?.data_b64 && data?.avatar_assets?.active) {
      loadAvatar(data.avatar_assets.active);
    }
  }, [vrmData, data, loadAvatar]);

  useEffect(() => {
    window.receive = (b64) => {
      try {
        const parsed = decodeBase64Json(b64);
        if (!parsed || parsed.error) {
          setLoading(false);
          setChatSending(false);
          showToast('请求未完成，请稍后重试。');
          return false;
        }
        if (parsed.type === 'install_status') {
          setInstallStatus(parsed);
          if (parsed.needs_install || parsed.needs_upgrade) {
            setShowInstaller(true);
          }
          return true;
        }
        if (parsed.type === 'needs_setup') {
          setLoading(false);
          if (parsed.install) setInstallStatus(parsed.install);
          setShowInstaller(true);
          return true;
        }
        if (parsed.type === 'install_applied') {
          setInstalling(false);
          setInstallResult(parsed);
          if (parsed.ok) {
            showToast(`Péliane v${parsed.version} 已安装至 ${parsed.home}`);
            postBridge({ type: 'install_status' });
            send('', '个人');
          } else {
            showToast(`安装失败：${parsed.error || '未知错误'}`);
          }
          return true;
        }
        if (parsed.type === 'chat_audio_data') {
          if (parsed.name && parsed.audio_b64) {
            audioCacheRef.current.set(parsed.name, parsed.audio_b64);
            setPlayingAudio(parsed.name);
            lipSyncPlayer.playBase64Wav(parsed.audio_b64, () => {
              setPlayingAudio((cur) => (cur === parsed.name ? '' : cur));
            });
          } else {
            setPlayingAudio('');
            showToast('未能加载该条语音缓存。');
          }
          return true;
        }
        if (parsed.type === 'chat_reply' || parsed.type === 'chat_history') {
          setChatSending(false);
          cancelRevealRef.current?.();
          if (parsed.day) setChatDay(parsed.day);
          if (parsed.type === 'chat_reply' && Array.isArray(parsed.messages)) {
            cancelRevealRef.current = scheduleBubbleReveal({
              messages: parsed.messages,
              bubbles: parsed.bubbles,
              pacingMult: parsed.pacing_mult || 1.0,
              structured: Boolean(parsed.structured),
              onUpdate: setChatMessages,
              onTypingChange: setChatTyping,
            });
            const mediaAudios = Array.isArray(parsed.media_audio_b64) ? parsed.media_audio_b64 : [];
            const mediaFiles = Array.isArray(parsed.media_audio_files) ? parsed.media_audio_files : [];
            mediaAudios.forEach((b64Clip, i) => {
              const fname = mediaFiles[i]?.name;
              if (fname && b64Clip) audioCacheRef.current.set(fname, b64Clip);
            });
            if (mediaAudios[0]) {
              const firstName = mediaFiles[0]?.name || '__live__';
              setPlayingAudio(firstName);
              lipSyncPlayer.playBase64Wav(mediaAudios[0], () => {
                setPlayingAudio((cur) => (cur === firstName ? '' : cur));
              });
            }
          } else if (Array.isArray(parsed.messages)) {
            setChatTyping(false);
            setChatMessages(parsed.messages);
          }
          return true;
        }
        if (parsed.type === 'user_profile_saved') {
          setLoading(false);
          setData((prev) => (prev ? { ...prev, user_profile: parsed.user_profile } : prev));
          if (parsed.notice) showToast(parsed.notice);
          return true;
        }
        if (parsed.type === 'agent_profile_saved') {
          setLoading(false);
          setData((prev) => (prev ? { ...prev, agent_profile: parsed.agent_profile } : prev));
          if (parsed.notice) showToast(parsed.notice);
          return true;
        }
        if (parsed.type === 'avatar_data') {
          setVrmLoading(false);
          if (parsed.data_b64) {
            setVrmData({ name: parsed.name, data_b64: parsed.data_b64 });
          } else {
            showToast('未能加载 VRM 模型文件。');
          }
          return true;
        }
        if (parsed.type === 'vrma_data') {
          if (parsed.data_b64) {
            setVrmaData({ name: parsed.name, data_b64: parsed.data_b64 });
          }
          return true;
        }
        if (parsed.type === 'avatar_dir_opened') {
          setData((prev) => (prev ? { ...prev, avatar_assets: parsed.avatar_assets } : prev));
          if (parsed.notice) showToast(parsed.notice);
          return true;
        }
        setScope(requestedScopeRef.current);
        setScopeInput(requestedScopeRef.current);
        setData(parsed);
        if (parsed.desktop_chat) {
          setChatDay(parsed.desktop_chat.day || '');
          setChatMessages(parsed.desktop_chat.messages || []);
        }
        setLoading(false);
        if (parsed.notice) showToast(parsed.notice);
        return true;
      } catch {
        setLoading(false);
        setChatSending(false);
        return false;
      }
    };

    window.smokeTest = () => {
      for (const ws of [...WORKSPACES.filter((w) => w.id !== 'home'), WORKSPACES[0]]) {
        const btn = document.querySelector(`nav button[data-route="${ws.id}"]`);
        if (!btn) return false;
        btn.click();
        if (document.body.scrollWidth > window.innerWidth + 2) return false;
      }
      return true;
    };

    postBridge({ type: 'install_status' });
    send('', '个人');
  }, [send, showToast]);

  // Auto-load default VRM once snapshot arrives and 3D mode is enabled
  useEffect(() => {
    if (stageMode !== 'off' && !vrmData && !vrmLoading && data?.avatar_assets?.active) {
      const t = window.setTimeout(() => loadAvatar(data.avatar_assets.active), 250);
      return () => window.clearTimeout(t);
    }
  }, [stageMode, vrmData, vrmLoading, data?.avatar_assets?.active, loadAvatar]);

  const activeWs = WORKSPACES.find((w) => w.id === tab) || WORKSPACES[0];
  const candCount = data?.memory?.candidates?.length || 0;

  return (
    <div className="min-h-screen flex bg-zinc-50 dark:bg-zinc-950 text-zinc-900 dark:text-zinc-100">
      {/* Compact Cherry-Studio-style Left Rail + Docked Persistent Chat */}
      <aside className="w-72 shrink-0 h-screen sticky top-0 border-r border-zinc-200/80 dark:border-zinc-800/90 bg-white/90 dark:bg-zinc-900/90 flex flex-col p-3.5 select-none">
        <div className="space-y-3 shrink-0">
          <div className="px-2 pt-1 flex items-center justify-between">
            <div>
              <div className="text-sm font-semibold tracking-tight text-zinc-900 dark:text-zinc-100">
                Péliane
              </div>
              <div className="text-[11px] text-zinc-400">成长手记 2.0</div>
            </div>
            <div className="flex items-center gap-1">
              <button
                type="button"
                onClick={() => {
                  setInstallResult(null);
                  postBridge({ type: 'install_status' });
                  setShowInstaller(true);
                }}
                title="安装向导与实例/模型配置"
                className="p-1.5 rounded-lg text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800 cursor-pointer relative"
              >
                <Download className="w-4 h-4" />
                {(installStatus?.needs_install || installStatus?.needs_upgrade) && (
                  <span className="absolute top-1 right-1 w-1.5 h-1.5 rounded-full bg-emerald-500" />
                )}
              </button>
              <button
                type="button"
                onClick={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
                title="切换明暗主题"
                className="p-1.5 rounded-lg text-zinc-500 hover:bg-zinc-100 dark:hover:bg-zinc-800 cursor-pointer"
              >
                {theme === 'dark' ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
              </button>
            </div>
          </div>

          <nav className="space-y-0.5">
            {WORKSPACES.map((ws) => {
              const Icon = ws.icon;
              const active = tab === ws.id;
              return (
                <button
                  key={ws.id}
                  type="button"
                  data-route={ws.id}
                  aria-current={active ? 'page' : undefined}
                  onClick={() => setTab(ws.id)}
                  className={`w-full px-3 py-1.5 rounded-xl text-xs font-medium flex items-center justify-between gap-2 transition-all cursor-pointer ${
                    active
                      ? 'bg-emerald-50 dark:bg-emerald-950/50 text-emerald-800 dark:text-emerald-300 shadow-2xs'
                      : 'text-zinc-600 dark:text-zinc-400 hover:bg-zinc-100/80 dark:hover:bg-zinc-800/70'
                  }`}
                >
                  <span className="flex items-center gap-2.5">
                    <Icon className="w-4 h-4" />
                    <span>{ws.label}</span>
                  </span>
                  {ws.id === 'memory' && candCount > 0 && (
                    <span className="px-1.5 py-0.2 rounded-full text-[10px] bg-amber-500 text-white font-semibold">
                      {candCount}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>
        </div>

        <DesktopChatPort
          collapsed={chatCollapsed}
          onToggleCollapse={() => setChatCollapsed((c) => !c)}
          scope={scope}
          highlight={chatHighlight}
          messages={chatMessages}
          sending={chatSending}
          typing={chatTyping}
          day={chatDay}
          onSendChat={sendChat}
          playingAudio={playingAudio}
          onPlayAudio={playChatAudio}
        />
      </aside>

      {/* Main Content Area */}
      <main className="flex-1 min-w-0 flex flex-col">
        <header className="sticky top-0 z-20 px-6 py-3 bg-zinc-50/90 dark:bg-zinc-950/90 backdrop-blur-md border-b border-zinc-200/70 dark:border-zinc-800/80 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3 min-w-0">
            <h1 className="text-base font-semibold tracking-tight text-zinc-900 dark:text-zinc-100 truncate">
              {activeWs.label}
            </h1>
            {data && (
              <Badge tone={data.paused ? 'amber' : 'emerald'}>
                {data.paused ? '成长已暂停' : data.readLocal && data.reflectLocal ? '本地成长' : '运行中'}
              </Badge>
            )}
            <span className="text-[11px] text-zinc-400 hidden md:inline">
              {data?.time || '加载中…'}
            </span>
          </div>
          <div className="flex items-center gap-2">
            <form
              onSubmit={(e) => {
                e.preventDefault();
                send('', scopeInput.trim() || '个人');
              }}
              className="flex items-center gap-1"
            >
              <input
                aria-label="当前范围"
                value={scopeInput}
                onChange={(e) => setScopeInput(e.target.value)}
                placeholder="个人 / 项目名"
                className="w-28 px-2.5 py-1 text-xs rounded-lg bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-700 text-zinc-800 dark:text-zinc-100"
              />
              <Button type="submit" size="xs">切换</Button>
            </form>
            {scope !== '个人' && (
              <Button size="xs" variant="ghost" onClick={() => send('', '个人')}>
                个人
              </Button>
            )}
            <Button size="xs" variant="outline" onClick={() => send('', scope)} disabled={loading}>
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
              刷新
            </Button>
          </div>
        </header>

        <div className="flex-1 p-6 max-w-5xl w-full mx-auto">
          {!data ? (
            <div className="py-20 text-center text-xs text-zinc-400">正在通过本地 stdio 通道读取状态…</div>
          ) : tab === 'home' ? (
            <HomeView
              data={data}
              scope={scope}
              theme={theme}
              vrmData={vrmData}
              vrmaData={vrmaData}
              vrmLoading={vrmLoading}
              stageMode={stageMode}
              speaking={chatSending}
              onChangeStageMode={changeStageMode}
              onSelectModel={(name) => loadAvatar(name)}
              onSelectVrma={selectVrma}
              onRevealAvatarDir={revealAvatarDir}
              onReloadAvatar={(name) => loadAvatar(name)}
              onNavigate={setTab}
              onOpenDossier={() => setShowDossier(true)}
              onOpenChatDrawer={focusDockedChat}
              onTogglePet={() => postBridge({ type: 'pet_toggle' })}
              onSaveAgentProfile={saveAgentProfile}
              onResetAgentMetrics={resetAgentMetrics}
              onAckSoul={ackAgentSoul}
            />
          ) : tab === 'memory' ? (
            <MemoryView data={data} scope={scope} onAskConfirm={setConfirmState} />
          ) : tab === 'calendar' ? (
            <CalendarView data={data} />
          ) : tab === 'channels' ? (
            <ChannelsView
              data={data}
              onAskConfirm={setConfirmState}
              onOpenChatDrawer={focusDockedChat}
            />
          ) : tab === 'interactions' ? (
            <InteractionsView
              data={data}
              scope={scope}
              onAskConfirm={setConfirmState}
              onSaveUserProfile={saveUserProfile}
            />
          ) : tab === 'explore' ? (
            <ExploreView data={data} onAskConfirm={setConfirmState} />
          ) : (
            <SystemView data={data} onAskConfirm={setConfirmState} />
          )}
        </div>
      </main>

      {toast && (
        <div className="fixed bottom-5 right-5 z-50 px-4 py-2.5 rounded-xl bg-zinc-900 dark:bg-zinc-100 text-white dark:text-zinc-900 text-xs font-medium shadow-xl">
          {toast}
        </div>
      )}

      <ConfirmModal
        state={confirmState}
        onCancel={() => setConfirmState(null)}
        onConfirm={() => {
          const act = confirmState?.action || '';
          setConfirmState(null);
          if (act) send(act, scope);
        }}
      />

      <DossierModal
        open={showDossier}
        agentProfile={data?.agent_profile}
        onSave={saveAgentProfile}
        onAckSoul={ackAgentSoul}
        onClose={() => setShowDossier(false)}
      />

      <InstallWizardModal
        open={showInstaller}
        status={installStatus}
        installing={installing}
        result={installResult}
        onApply={(payload) => {
          setInstalling(true);
          setInstallResult(null);
          postBridge({ type: 'install_apply', ...payload });
        }}
        onClose={() => setShowInstaller(false)}
      />
    </div>
  );
}
