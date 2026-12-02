import { AlertTriangle, CheckCircle2, Info, Loader2, WifiOff, X, XCircle } from 'lucide-react';
import { useEffect, useRef, type ReactNode } from 'react';
import { useApp } from '../state';
import { STATUS_NAMES, statusTone } from '../i18n';

// Оригинальный знак «Бизнес · Демо»: две волны в квадрате. Не логотип реального банка.
export function BrandMark({ size = 28 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true" className="brand-mark">
      <rect width="32" height="32" rx="9" fill="var(--green-action)" />
      <path d="M6 19c4-6 8-6 10-2s6 4 10-2" stroke="var(--green-foam)" strokeWidth="2.6" fill="none" strokeLinecap="round" />
      <path d="M6 24c4-6 8-6 10-2s6 4 10-2" stroke="var(--mint-edge)" strokeWidth="1.6" fill="none" strokeLinecap="round" opacity=".7" />
      <circle cx="23" cy="9.5" r="2.4" fill="var(--light-ink)" />
    </svg>
  );
}

export function DemoBadge() {
  const { t } = useApp();
  return <span className="demo-badge" title={t.demoNote}>{t.demo}</span>;
}

export function StatusChip({ id, label }: { id: number; label?: string }) {
  const { locale } = useApp();
  const tone = statusTone(id);
  const Icon = tone === 'ok' ? CheckCircle2 : tone === 'danger' ? XCircle : tone === 'warn' ? AlertTriangle : Info;
  return <span className={`chip chip-${tone}`}><Icon size={13} aria-hidden="true" />{label || STATUS_NAMES[locale][id] || id}</span>;
}

export function Loading({ text }: { text?: string }) {
  const { t } = useApp();
  return <div className="state-box" role="status"><Loader2 className="spin" size={18} aria-hidden="true" />{text || t.loading}</div>;
}

export function Empty({ text, action }: { text?: string; action?: ReactNode }) {
  const { t } = useApp();
  return <div className="state-box muted">{text || t.empty}{action}</div>;
}

export function ErrorBox({ text, onRetry }: { text: string; onRetry?: () => void }) {
  const { t } = useApp();
  return (
    <div className="state-box error" role="alert">
      <XCircle size={18} aria-hidden="true" /><span>{text}</span>
      {onRetry && <button className="btn btn-ghost sm" onClick={onRetry}>{t.retry}</button>}
    </div>
  );
}

export function OfflineBanner() {
  const { online, serviceOk, t, reconnect } = useApp();
  if (online && serviceOk) return null;
  return (
    <div className="offline" role="status">
      <WifiOff size={16} aria-hidden="true" />
      <span>{online ? t.serviceDown : t.offline}</span>
      <button className="btn btn-ghost sm" onClick={() => void reconnect()}>{t.reconnect}</button>
    </div>
  );
}

// Доступная шторка: фокус внутрь, Esc и аппаратная «Назад» закрывают, фокус возвращается.
export function Sheet({ open, title, onClose, children }: { open: boolean; title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  const prev = useRef<Element | null>(null);
  useEffect(() => {
    if (!open) return;
    prev.current = document.activeElement;
    ref.current?.focus();
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') closeRef.current(); };
    const openedAt = location.href;
    history.pushState({ sheet: true }, '');
    const pop = () => { if (location.href === openedAt) closeRef.current(); };
    addEventListener('keydown', key); addEventListener('popstate', pop);
    return () => {
      removeEventListener('keydown', key); removeEventListener('popstate', pop);
      if (history.state?.sheet && location.href === openedAt) history.back();
      (prev.current as HTMLElement | null)?.focus?.();
    };
  }, [open]);
  if (!open) return null;
  return (
    <div className="sheet-layer" onClick={onClose}>
      <div className="sheet" role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={ref} onClick={e => e.stopPropagation()}>
        <div className="sheet-head">
          <span className="sheet-grip" aria-hidden="true" />
          <h2>{title}</h2>
          <button className="icon-btn" onClick={onClose} aria-label="×"><X size={20} /></button>
        </div>
        <div className="sheet-body">{children}</div>
      </div>
    </div>
  );
}

export function Row({ label, value, mono }: { label: string; value: ReactNode; mono?: boolean }) {
  return <div className="kv"><span>{label}</span><b className={mono ? 'mono' : undefined}>{value}</b></div>;
}

export function Segmented<T extends string>({ value, options, onChange, label }: { value: T; options: { id: T; label: string }[]; onChange: (v: T) => void; label: string }) {
  return (
    <div className="segmented" role="tablist" aria-label={label}>
      {options.map(o => (
        <button key={o.id} role="tab" aria-selected={value === o.id} className={value === o.id ? 'on' : ''} onClick={() => onChange(o.id)}>{o.label}</button>
      ))}
    </div>
  );
}
