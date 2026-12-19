import React from 'react';
import { X } from 'lucide-react';

export function Card({ title, subtitle, badge, action, className = '', children, id }) {
  return (
    <section
      id={id}
      className={`rounded-2xl border border-zinc-200/80 dark:border-zinc-800/90 bg-white/95 dark:bg-zinc-900/90 shadow-[0_1px_2px_rgba(0,0,0,0.03)] p-5 transition-colors ${className}`}
    >
      {(title || badge || action) && (
        <div className="flex items-start justify-between gap-3 mb-3.5">
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              {title && (
                <h2 className="text-[15px] font-semibold text-zinc-900 dark:text-zinc-100 tracking-tight">
                  {title}
                </h2>
              )}
              {badge}
            </div>
            {subtitle && (
              <p className="text-xs text-zinc-500 dark:text-zinc-400 mt-1 leading-relaxed">{subtitle}</p>
            )}
          </div>
          {action && <div className="shrink-0 flex items-center gap-2">{action}</div>}
        </div>
      )}
      {children}
    </section>
  );
}

export function Badge({ children, tone = 'neutral', className = '' }) {
  const tones = {
    neutral: 'bg-zinc-100 text-zinc-700 dark:bg-zinc-800 dark:text-zinc-300 border-zinc-200/70 dark:border-zinc-700/70',
    emerald: 'bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300 border-emerald-200/70 dark:border-emerald-800/60',
    amber: 'bg-amber-50 text-amber-700 dark:bg-amber-950/60 dark:text-amber-300 border-amber-200/70 dark:border-amber-800/60',
    rose: 'bg-rose-50 text-rose-700 dark:bg-rose-950/60 dark:text-rose-300 border-rose-200/70 dark:border-rose-800/60',
    sky: 'bg-sky-50 text-sky-700 dark:bg-sky-950/60 dark:text-sky-300 border-sky-200/70 dark:border-sky-800/60',
    violet: 'bg-violet-50 text-violet-700 dark:bg-violet-950/60 dark:text-violet-300 border-violet-200/70 dark:border-violet-800/60',
  };
  return (
    <span
      className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium border ${tones[tone] || tones.neutral} ${className}`}
    >
      {children}
    </span>
  );
}

export function Button({
  children,
  onClick,
  variant = 'outline',
  size = 'sm',
  disabled = false,
  className = '',
  type = 'button',
  ...rest
}) {
  const variants = {
    primary: 'bg-emerald-600 hover:bg-emerald-700 text-white border-transparent shadow-xs',
    outline: 'bg-white dark:bg-zinc-900 hover:bg-zinc-50 dark:hover:bg-zinc-800 text-zinc-700 dark:text-zinc-200 border-zinc-200 dark:border-zinc-700',
    ghost: 'bg-transparent hover:bg-zinc-100 dark:hover:bg-zinc-800 text-zinc-600 dark:text-zinc-300 border-transparent',
    danger: 'bg-rose-50 dark:bg-rose-950/40 hover:bg-rose-100 dark:hover:bg-rose-950/70 text-rose-700 dark:text-rose-300 border-rose-200 dark:border-rose-800/70',
  };
  const sizes = {
    xs: 'px-2.5 py-1 text-xs rounded-lg',
    sm: 'px-3 py-1.5 text-xs rounded-lg',
    md: 'px-4 py-2 text-sm rounded-xl',
  };
  return (
    <button
      type={type}
      disabled={disabled}
      onClick={onClick}
      className={`inline-flex items-center justify-center gap-1.5 font-medium border transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${variants[variant]} ${sizes[size]} ${className}`}
      {...rest}
    >
      {children}
    </button>
  );
}

export function SubTabs({ tabs, active, onChange }) {
  return (
    <div className="inline-flex items-center p-1 rounded-xl bg-zinc-100/90 dark:bg-zinc-800/80 border border-zinc-200/70 dark:border-zinc-700/60">
      {tabs.map((t) => (
        <button
          key={t.id}
          type="button"
          onClick={() => onChange(t.id)}
          className={`px-3 py-1.5 rounded-lg text-xs font-medium transition-all cursor-pointer flex items-center gap-1.5 ${
            active === t.id
              ? 'bg-white dark:bg-zinc-900 text-zinc-900 dark:text-zinc-100 shadow-xs'
              : 'text-zinc-500 dark:text-zinc-400 hover:text-zinc-800 dark:hover:text-zinc-200'
          }`}
        >
          {t.icon}
          <span>{t.label}</span>
          {t.count !== undefined && (
            <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-zinc-100 dark:bg-zinc-800 text-zinc-500">
              {t.count}
            </span>
          )}
        </button>
      ))}
    </div>
  );
}

export function EmptyState({ text }) {
  return (
    <div className="py-6 px-4 text-center text-xs text-zinc-500 dark:text-zinc-400 bg-zinc-50/70 dark:bg-zinc-950/40 rounded-xl border border-dashed border-zinc-200 dark:border-zinc-800">
      {text}
    </div>
  );
}

export function ConfirmModal({ state, onCancel, onConfirm }) {
  if (!state) return null;
  return (
    <div
      role="dialog"
      aria-modal="true"
      data-testid="confirm-modal"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-[2px] p-4"
    >
      <div className="w-full max-w-md rounded-2xl bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-800 shadow-2xl p-5">
        <div className="flex items-start justify-between gap-2">
          <h3 className="text-base font-semibold text-zinc-900 dark:text-zinc-100">{state.title}</h3>
          <button
            type="button"
            onClick={onCancel}
            className="p-1 rounded-lg text-zinc-400 hover:text-zinc-600 dark:hover:text-zinc-200 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <p className="mt-2 text-xs leading-relaxed text-zinc-600 dark:text-zinc-300">{state.impact}</p>
        <div className="mt-5 flex justify-end gap-2">
          <Button id="cancel" variant="outline" onClick={onCancel}>
            取消
          </Button>
          <Button id="confirm" variant={state.danger ? 'danger' : 'primary'} onClick={onConfirm}>
            确认执行
          </Button>
        </div>
      </div>
    </div>
  );
}

export function DossierModal({ open, agentProfile, onSave, onAckSoul, onClose }) {
  const [editing, setEditing] = React.useState(false);
  const [draft, setDraft] = React.useState(null);

  React.useEffect(() => {
    if (open && agentProfile) {
      setEditing(false);
      setDraft({
        ...agentProfile,
        focusText: (agentProfile.recent_focus || []).join('、'),
      });
    }
  }, [open, agentProfile]);

  if (!open || !agentProfile) return null;

  const commit = () => {
    if (!draft || !onSave) return;
    onSave({
      display_name: draft.display_name,
      role_title: draft.role_title,
      summary: draft.summary,
      current_thought: draft.current_thought,
      recent_focus: draft.focusText,
      self_note: draft.self_note,
    });
    setEditing(false);
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 backdrop-blur-[2px] p-4"
    >
      <div className="w-full max-w-xl max-h-[84vh] overflow-y-auto rounded-2xl bg-white dark:bg-zinc-900 border border-zinc-200 dark:border-zinc-800 shadow-2xl p-6 space-y-4">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 flex-wrap">
            <h3 className="text-base font-semibold text-zinc-900 dark:text-zinc-100">
              {agentProfile.display_name || 'Péliane'} · 角色资料卡
            </h3>
            <Badge tone={agentProfile.soul_status === 'verified' ? 'emerald' : 'amber'}>
              {agentProfile.soul_status === 'verified' ? 'SOUL.md 已核对' : 'SOUL.md 有更新'}
            </Badge>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-lg text-zinc-400 hover:text-zinc-600 dark:hover:text-zinc-200 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {agentProfile.soul_status === 'changed' && (
          <div className="p-3 rounded-xl bg-amber-50/80 dark:bg-amber-950/30 border border-amber-200/70 dark:border-amber-800/60 flex items-center justify-between gap-3 text-xs">
            <span className="text-amber-800 dark:text-amber-200">检测到本机 SOUL.md 已变更，核对后可一键同步指纹。</span>
            <Button size="xs" variant="primary" onClick={onAckSoul}>
              同步内核指纹
            </Button>
          </div>
        )}

        {editing && draft ? (
          <div className="space-y-3 text-xs">
            <div className="grid grid-cols-2 gap-3">
              <label className="space-y-1">
                <span className="text-zinc-500">角色名称</span>
                <input
                  value={draft.display_name || ''}
                  onChange={(e) => setDraft({ ...draft, display_name: e.target.value })}
                  className="w-full px-3 py-1.5 rounded-lg bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-700"
                />
              </label>
              <label className="space-y-1">
                <span className="text-zinc-500">定位称谓</span>
                <input
                  value={draft.role_title || ''}
                  onChange={(e) => setDraft({ ...draft, role_title: e.target.value })}
                  className="w-full px-3 py-1.5 rounded-lg bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-700"
                />
              </label>
            </div>
            <label className="space-y-1 block">
              <span className="text-zinc-500">自我介绍摘要</span>
              <textarea
                rows={2}
                value={draft.summary || ''}
                onChange={(e) => setDraft({ ...draft, summary: e.target.value })}
                className="w-full px-3 py-1.5 rounded-lg bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-700"
              />
            </label>
            <label className="space-y-1 block">
              <span className="text-zinc-500">今日小记（Agent 也可自主更新）</span>
              <input
                value={draft.current_thought || ''}
                onChange={(e) => setDraft({ ...draft, current_thought: e.target.value })}
                className="w-full px-3 py-1.5 rounded-lg bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-700"
              />
            </label>
            <label className="space-y-1 block">
              <span className="text-zinc-500">近期关注标签（顿号或逗号分隔）</span>
              <input
                value={draft.focusText || ''}
                onChange={(e) => setDraft({ ...draft, focusText: e.target.value })}
                className="w-full px-3 py-1.5 rounded-lg bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-700"
              />
            </label>
            <label className="space-y-1 block">
              <span className="text-zinc-500">相处备忘（写给自己的风格提醒）</span>
              <textarea
                rows={2}
                value={draft.self_note || ''}
                onChange={(e) => setDraft({ ...draft, self_note: e.target.value })}
                className="w-full px-3 py-1.5 rounded-lg bg-zinc-50 dark:bg-zinc-950 border border-zinc-200 dark:border-zinc-700"
              />
            </label>
          </div>
        ) : (
          <div className="space-y-3 text-xs">
            <div className="p-3.5 rounded-xl bg-emerald-50/50 dark:bg-emerald-950/25 border border-emerald-200/60 dark:border-emerald-900/40 space-y-1">
              <div className="font-semibold text-emerald-800 dark:text-emerald-300">
                {agentProfile.role_title || '私人助手与长期思考搭档'}
              </div>
              <p className="text-zinc-700 dark:text-zinc-300 leading-relaxed">{agentProfile.summary}</p>
            </div>

            {agentProfile.current_thought && (
              <div className="p-3 rounded-xl bg-zinc-50 dark:bg-zinc-800/60 border border-zinc-200/60 dark:border-zinc-700/50">
                <div className="text-[11px] font-semibold text-zinc-500 mb-1">今日小记</div>
                <p className="text-zinc-700 dark:text-zinc-300">{agentProfile.current_thought}</p>
              </div>
            )}

            {agentProfile.self_note && (
              <div className="p-3 rounded-xl bg-zinc-50 dark:bg-zinc-800/60 border border-zinc-200/60 dark:border-zinc-700/50">
                <div className="text-[11px] font-semibold text-zinc-500 mb-1">相处备忘</div>
                <p className="text-zinc-700 dark:text-zinc-300">{agentProfile.self_note}</p>
              </div>
            )}

            {Object.entries(agentProfile.traits || {}).map(([k, v]) => (
              <div key={k} className="p-3 rounded-xl bg-zinc-50 dark:bg-zinc-800/60 border border-zinc-200/60 dark:border-zinc-700/50">
                <div className="font-semibold text-emerald-700 dark:text-emerald-400 mb-1">{k}</div>
                <p className="text-zinc-700 dark:text-zinc-300 leading-relaxed">{v}</p>
              </div>
            ))}

            <p className="text-[11px] text-zinc-400">
              动态档案由 {agentProfile.updated_by === 'agent' ? 'Péliane 自主更新' : agentProfile.updated_by === 'user' ? '本人编辑' : '默认初始化'} · {agentProfile.updated_at || '—'}（支持 Agent 自主更新，无需审批）
            </p>
          </div>
        )}

        <div className="pt-2 flex justify-between items-center gap-2">
          <div>
            {!editing && (
              <Button variant="outline" size="sm" onClick={() => setEditing(true)}>
                编辑角色资料卡
              </Button>
            )}
          </div>
          <div className="flex gap-2">
            {editing ? (
              <>
                <Button variant="outline" size="sm" onClick={() => setEditing(false)}>
                  取消
                </Button>
                <Button variant="primary" size="sm" onClick={commit}>
                  保存资料卡
                </Button>
              </>
            ) : (
              <Button variant="primary" size="sm" onClick={onClose}>
                关闭
              </Button>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
