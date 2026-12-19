import React, { useEffect, useState } from 'react';
import { CheckCircle2, Cpu, FolderGit2, Layers, Rocket, ShieldCheck, Terminal, X } from 'lucide-react';
import { Badge, Button } from './ui';

export default function InstallWizardModal({
  open,
  status,
  installing,
  result,
  onApply,
  onClose,
}) {
  const [mode, setMode] = useState('attach');
  const [targetHome, setTargetHome] = useState('');
  const [selectedBin, setSelectedBin] = useState('');
  const [inheritEnv, setInheritEnv] = useState(true);
  const [initSoul, setInitSoul] = useState(true);
  const [installCalendar, setInstallCalendar] = useState(true);
  const [bgMode, setBgMode] = useState('keep');
  const [bgApiBase, setBgApiBase] = useState('');
  const [bgApiKey, setBgApiKey] = useState('');
  const [bgModel, setBgModel] = useState('');
  const [enableDualBrain, setEnableDualBrain] = useState(false);
  const [frontModel, setFrontModel] = useState('deepseek-flash');
  const [expertProvider, setExpertProvider] = useState('openai-codex');
  const [expertModel, setExpertModel] = useState('gpt-6.3-astra');

  useEffect(() => {
    if (!status) return;
    setMode(status.existing_hermes_found ? 'attach' : 'isolated');
    setTargetHome(
      status.active_home ||
        (status.existing_hermes_found ? status.default_existing_home : status.default_isolated_home) ||
        ''
    );
    setSelectedBin(status.selected_bin || status.runtimes?.[0]?.path || '');
    setEnableDualBrain(Boolean(status.dual_brain_enabled));
    if (status.bg_llm) {
      setBgMode(status.bg_llm.mode === 'local' ? 'local' : status.bg_llm.mode === 'custom' ? 'custom' : 'keep');
      setBgApiBase(status.bg_llm.api_base || '');
      setBgModel(status.bg_llm.model || '');
    }
  }, [status]);

  if (!open) return null;

  const handleModeChange = (nextMode) => {
    setMode(nextMode);
    if (status) {
      setTargetHome(nextMode === 'isolated' ? status.default_isolated_home : status.default_existing_home);
    }
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    onApply({
      mode,
      target_home: targetHome.trim(),
      hermes_bin: selectedBin.trim(),
      inherit_env: inheritEnv,
      init_soul: initSoul,
      install_calendar: installCalendar,
      bg_mode: bgMode,
      bg_api_base: bgApiBase.trim(),
      bg_api_key: bgApiKey.trim(),
      bg_model: bgModel.trim(),
      enable_dual_brain: enableDualBrain,
      front_model: frontModel.trim(),
      expert_provider: expertProvider.trim(),
      expert_model: expertModel.trim(),
    });
  };

  const runtimes = status?.runtimes || [];
  const canDismiss = !status?.needs_install || Boolean(result?.ok);

  return (
    <div className="fixed inset-0 z-50 bg-zinc-950/60 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-2xl bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-800 shadow-2xl">
        <div className="px-6 py-4 border-b border-zinc-200/80 dark:border-zinc-800 flex items-center justify-between sticky top-0 bg-white/95 dark:bg-zinc-900/95 backdrop-blur z-10">
          <div className="flex items-center gap-2.5">
            <Rocket className="w-5 h-5 text-emerald-500" />
            <div>
              <h2 className="text-sm font-semibold text-zinc-900 dark:text-zinc-100">
                {status?.needs_upgrade
                  ? `Péliane 升级向导（v${status.payload_version}）`
                  : 'Péliane 自动化安装与实例配置'}
              </h2>
              <p className="text-[11px] text-zinc-500">
                支持 Hermes 桌面版与 CLI · 全程保护已有数据库与个人记忆
              </p>
            </div>
          </div>
          {canDismiss && (
            <button
              type="button"
              onClick={onClose}
              className="p-1.5 rounded-lg text-zinc-400 hover:bg-zinc-100 dark:hover:bg-zinc-800 cursor-pointer"
            >
              <X className="w-4 h-4" />
            </button>
          )}
        </div>

        <form onSubmit={handleSubmit} className="p-6 space-y-5 text-xs">
          {/* 1. Hermes Runtime Detection */}
          <div className="rounded-xl border border-zinc-200/80 dark:border-zinc-800 p-3.5 bg-zinc-50/70 dark:bg-zinc-950/50 space-y-2">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-1.5 font-medium text-zinc-800 dark:text-zinc-200">
                <Terminal className="w-3.5 h-3.5 text-indigo-500" />
                Hermes 运行环境探测（桌面版 / 命令行）
              </div>
              <Badge tone={runtimes.length > 0 ? 'emerald' : 'amber'}>
                {runtimes.length > 0 ? `已检测到 ${runtimes.length} 个入口` : '未检测到可执行文件'}
              </Badge>
            </div>
            {runtimes.length > 0 ? (
              <select
                value={selectedBin}
                onChange={(e) => setSelectedBin(e.target.value)}
                className="w-full rounded-lg border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-900 px-2.5 py-1.5 text-xs"
              >
                {runtimes.map((rt) => (
                  <option key={rt.path} value={rt.path}>
                    [{rt.kind === 'desktop' ? 'Hermes 桌面版' : rt.kind === 'cli' ? 'Hermes CLI' : '自定义'}] {rt.path}
                  </option>
                ))}
              </select>
            ) : (
              <p className="text-[11px] text-amber-600 dark:text-amber-400 leading-relaxed">
                未在默认位置检测到 Hermes Desktop App 或 CLI（不影响先完成插件与目录初始化，安装 Hermes 后即可自动衔接）。
              </p>
            )}
          </div>

          {/* 2. Instance Mode: Attach Existing vs Create Isolated */}
          <div className="space-y-2.5">
            <div className="flex items-center gap-1.5 font-medium text-zinc-800 dark:text-zinc-200">
              <FolderGit2 className="w-3.5 h-3.5 text-sky-500" />
              1. 选择 Agent 实例接入方式
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <button
                type="button"
                onClick={() => handleModeChange('attach')}
                className={`text-left p-3 rounded-xl border transition cursor-pointer ${
                  mode === 'attach'
                    ? 'border-emerald-500 bg-emerald-50/60 dark:bg-emerald-950/30'
                    : 'border-zinc-200 dark:border-zinc-800 hover:border-zinc-300'
                }`}
              >
                <div className="font-semibold text-zinc-900 dark:text-zinc-100">接入现有 Hermes 实例</div>
                <p className="text-[11px] text-zinc-500 mt-1 leading-relaxed">
                  增量安装到 <code>~/.hermes</code>，保留已有主模型、凭据、对话与 SOUL.md。
                </p>
              </button>
              <button
                type="button"
                onClick={() => handleModeChange('isolated')}
                className={`text-left p-3 rounded-xl border transition cursor-pointer ${
                  mode === 'isolated'
                    ? 'border-emerald-500 bg-emerald-50/60 dark:bg-emerald-950/30'
                    : 'border-zinc-200 dark:border-zinc-800 hover:border-zinc-300'
                }`}
              >
                <div className="font-semibold text-zinc-900 dark:text-zinc-100">自动新建独立 Péliane 实例</div>
                <p className="text-[11px] text-zinc-500 mt-1 leading-relaxed">
                  初始化独立目录 <code>~/.hermes-peliane</code>，记忆库与原环境 100% 隔离。
                </p>
              </button>
            </div>
            <div className="flex items-center gap-2">
              <span className="text-[11px] text-zinc-500 shrink-0">目标实例目录</span>
              <input
                type="text"
                value={targetHome}
                onChange={(e) => setTargetHome(e.target.value)}
                className="flex-1 rounded-lg border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2.5 py-1.5 text-xs font-mono"
              />
            </div>
            {mode === 'isolated' && status?.existing_hermes_found && (
              <label className="flex items-center gap-2 text-[11px] text-zinc-600 dark:text-zinc-400 cursor-pointer">
                <input
                  type="checkbox"
                  checked={inheritEnv}
                  onChange={(e) => setInheritEnv(e.target.checked)}
                />
                单向复制现有 <code>~/.hermes/.env</code> 中的 API 密钥（仅当新实例尚无 .env 时生效）
              </label>
            )}
          </div>

          {/* 3. Model Policy: User decides model */}
          <div className="space-y-2.5">
            <div className="flex items-center gap-1.5 font-medium text-zinc-800 dark:text-zinc-200">
              <Cpu className="w-3.5 h-3.5 text-violet-500" />
              2. 模型策略（由你自由决定，不绑定特定厂商）
            </div>
            <p className="text-[11px] text-zinc-500 leading-relaxed">
              主对话模型始终由你在 Hermes <code>config.yaml</code> 中自行决定（OpenAI / Claude / Gemini / DeepSeek / Ollama 均可）。下方仅设置夜间反思与自主阅读使用的后台轻量模型：
            </p>
            <div className="grid grid-cols-3 gap-2">
              {[
                { id: 'keep', label: '沿用现有配置' },
                { id: 'custom', label: '自定义 OpenAI 兼容模型' },
                { id: 'local', label: '纯本地（零 API）' },
              ].map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setBgMode(opt.id)}
                  className={`py-2 px-2.5 rounded-lg border text-center font-medium cursor-pointer ${
                    bgMode === opt.id
                      ? 'border-violet-500 bg-violet-50/70 dark:bg-violet-950/30 text-violet-700 dark:text-violet-300'
                      : 'border-zinc-200 dark:border-zinc-800 text-zinc-600 dark:text-zinc-400'
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
            {bgMode === 'custom' && (
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1">
                <input
                  type="text"
                  placeholder="API Base（如 https://api.openai.com/v1）"
                  value={bgApiBase}
                  onChange={(e) => setBgApiBase(e.target.value)}
                  className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2.5 py-1.5 text-xs"
                />
                <input
                  type="text"
                  placeholder="模型名（如 gpt-4o-mini / qwen2.5）"
                  value={bgModel}
                  onChange={(e) => setBgModel(e.target.value)}
                  className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2.5 py-1.5 text-xs"
                />
                <input
                  type="password"
                  placeholder="API Key（本机 Ollama 可留空）"
                  value={bgApiKey}
                  onChange={(e) => setBgApiKey(e.target.value)}
                  className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2.5 py-1.5 text-xs"
                />
              </div>
            )}

            {/* Optional Dual-Brain Router */}
            <div className="rounded-xl border border-zinc-200/80 dark:border-zinc-800 p-3 space-y-2">
              <label className="flex items-center gap-2 font-medium text-zinc-700 dark:text-zinc-300 cursor-pointer">
                <input
                  type="checkbox"
                  checked={enableDualBrain}
                  onChange={(e) => setEnableDualBrain(e.target.checked)}
                />
                <Layers className="w-3.5 h-3.5 text-amber-500" />
                启用可选「双脑专家路由」插件（默认关闭，普通用户推荐单模型）
              </label>
              {enableDualBrain && (
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1">
                  <input
                    type="text"
                    placeholder="前台模型（如 deepseek-flash）"
                    value={frontModel}
                    onChange={(e) => setFrontModel(e.target.value)}
                    className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2.5 py-1.5 text-xs"
                  />
                  <input
                    type="text"
                    placeholder="专家 Provider（如 openai-codex）"
                    value={expertProvider}
                    onChange={(e) => setExpertProvider(e.target.value)}
                    className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2.5 py-1.5 text-xs"
                  />
                  <input
                    type="text"
                    placeholder="专家模型（如 gpt-6.3-astra）"
                    value={expertModel}
                    onChange={(e) => setExpertModel(e.target.value)}
                    className="rounded-lg border border-zinc-200 dark:border-zinc-700 bg-white dark:bg-zinc-950 px-2.5 py-1.5 text-xs"
                  />
                </div>
              )}
            </div>
          </div>

          {/* 4. Safe Defaults */}
          <div className="flex flex-wrap gap-4 text-[11px] text-zinc-600 dark:text-zinc-400">
            <label className="flex items-center gap-1.5 cursor-pointer">
              <input type="checkbox" checked={initSoul} onChange={(e) => setInitSoul(e.target.checked)} />
              无 SOUL.md 时初始化默认人格模板（已有则绝不覆盖）
            </label>
            <label className="flex items-center gap-1.5 cursor-pointer">
              <input
                type="checkbox"
                checked={installCalendar}
                onChange={(e) => setInstallCalendar(e.target.checked)}
              />
              同步 Apple 日历只读助手
            </label>
          </div>

          {/* Result summary */}
          {result && (
            <div
              className={`rounded-xl p-3 text-xs space-y-1 ${
                result.ok
                  ? 'bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-900 text-emerald-800 dark:text-emerald-200'
                  : 'bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-900 text-rose-800 dark:text-rose-200'
              }`}
            >
              <div className="font-semibold flex items-center gap-1.5">
                <CheckCircle2 className="w-4 h-4" />
                {result.ok ? `安装完成（v${result.version} → ${result.home}）` : `安装未完成：${result.error || '未知错误'}`}
              </div>
              {Array.isArray(result.steps) &&
                result.steps.map((s, i) => (
                  <div key={i} className="text-[11px] opacity-90 pl-5">
                    • {s}
                  </div>
                ))}
            </div>
          )}

          <div className="pt-2 border-t border-zinc-200/80 dark:border-zinc-800 flex items-center justify-between">
            <div className="flex items-center gap-1.5 text-[11px] text-zinc-500">
              <ShieldCheck className="w-3.5 h-3.5 text-emerald-500" />
              仅更新插件代码与配置，绝不删除任何本地数据库
            </div>
            <div className="flex items-center gap-2">
              {canDismiss && (
                <Button type="button" variant="ghost" onClick={onClose}>
                  {result?.ok ? '进入工作台' : '稍后再说'}
                </Button>
              )}
              <Button type="submit" disabled={installing}>
                {installing ? '正在自动安装…' : status?.needs_upgrade ? '一键无损升级' : '开始自动安装'}
              </Button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
