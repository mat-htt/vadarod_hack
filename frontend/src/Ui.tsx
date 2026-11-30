import { AlertCircle, BadgeInfo, Check, ChevronDown, Circle, X } from 'lucide-react';
import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from 'react';

type Tone = 'done' | 'error' | 'info' | 'waiting';
const tones = {
  done: [Check, 'Выполнено'],
  error: [AlertCircle, 'Ошибка'],
  info: [BadgeInfo, 'Информация'],
  waiting: [Circle, 'В ожидании'],
} as const;

export function Status({ tone, children }: { tone: Tone; children?: string }) {
  const [Icon, label] = tones[tone];
  return <span className={'status status-' + tone}><Icon size={14} aria-hidden="true" />{children || label}</span>;
}

export function BrandMark() {
  return <span className="brand-mark" aria-hidden="true"><i /><i /><i /></span>;
}

export function Brand({ navigate }: { navigate: () => void }) {
  return <button type="button" className="brand" onClick={navigate} aria-label="Vadarod, к ассистенту">
    <BrandMark /><span>VADAROD<span className="brand-dot">.</span></span>
  </button>;
}

interface Option<Value extends string> {
  value: Value;
  label: string;
  icon?: ReactNode;
}

export function CustomSelect<Value extends string>({ label, value, options, onChange, disabled, className = '' }: {
  label: string; value: Value; options: readonly Option<Value>[]; onChange: (value: Value) => void; disabled?: boolean;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const listId = useId();
  const selected = options.find((option) => option.value === value);
  useEffect(() => {
    if (!open) return;
    const dismiss = (event: PointerEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('pointerdown', dismiss);
    const activeOption = menu.current?.querySelector<HTMLButtonElement>('[aria-selected=true]');
    (activeOption || menu.current?.querySelector<HTMLButtonElement>('button'))?.focus();
    return () => document.removeEventListener('pointerdown', dismiss);
  }, [open]);

  function handleKeys(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === 'Escape' && open) {
      event.preventDefault();
      event.stopPropagation();
      setOpen(false);
      trigger.current?.focus();
      return;
    }
    const keys = ['ArrowDown', 'ArrowUp', 'Home', 'End'];
    if (!keys.includes(event.key)) return;
    event.preventDefault();
    if (!open) {
      if (!disabled) setOpen(true);
      return;
    }
    const elements = Array.from(menu.current?.querySelectorAll<HTMLButtonElement>('button') || []);
    const index = elements.findIndex((element) => element === document.activeElement);
    const next = event.key === 'Home' ? 0 : event.key === 'End' ? elements.length - 1
      : (index + (event.key === 'ArrowDown' ? 1 : -1) + elements.length) % elements.length;
    elements[next]?.focus();
  }

  return <div ref={root} className={'custom-select ' + className} onKeyDown={handleKeys}
    onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false); }}>
    <button ref={trigger} type="button" className="select-trigger" aria-label={label}
      aria-haspopup="listbox" aria-expanded={open} aria-controls={open ? listId : undefined}
      disabled={disabled} onClick={() => setOpen(!open)}>
      {selected?.icon}<span>{selected?.label}</span><ChevronDown size={15} className="select-chevron" />
    </button>
    {open && <div ref={menu} className="select-options" id={listId} role="listbox" aria-label={label}>
      {options.map((option) => <button type="button" role="option" aria-selected={value === option.value}
        key={option.value} onClick={() => {
          setOpen(false);
          trigger.current?.focus();
          if (value !== option.value) onChange(option.value);
        }}>
        {option.icon}<span>{option.label}</span>{value === option.value && <Check size={15} aria-hidden="true" />}
      </button>)}
    </div>}
  </div>;
}

export function Switch({ label, checked, onChange, disabled }: {
  label: string; checked: boolean; onChange: () => void; disabled?: boolean;
}) {
  return <button type="button" className="switch" role="switch" aria-label={label} aria-checked={checked}
    disabled={disabled} onClick={onChange}>
    <span className="switch-track" aria-hidden="true"><span /></span>
    <span>{checked ? 'Включён' : 'Выключен'}</span>
  </button>;
}

export const COMPACT_LAYOUT = '(max-width: 1039px)';

export function useCompactLayout() {
  const [compact, setCompact] = useState(() => matchMedia(COMPACT_LAYOUT).matches);
  useEffect(() => {
    const query = matchMedia(COMPACT_LAYOUT);
    const update = () => setCompact(query.matches);
    query.addEventListener('change', update);
    return () => query.removeEventListener('change', update);
  }, []);
  return compact;
}

export function MobileSheet({ open, label, close, children, edge = 'bottom' }: {
  open: boolean; label: string; close: () => void; children: ReactNode; edge?: 'bottom' | 'left' | 'right';
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const previous = useRef<HTMLElement | null>(null);
  useEffect(() => {
    const element = dialog.current;
    if (open && element && !element.open) {
      previous.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      element.showModal();
    }
    if (!open && element?.open) {
      element.close();
      previous.current?.focus();
    }
    return () => { if (element?.open) element.close(); };
  }, [open]);
  return <dialog ref={dialog} className={'mobile-sheet sheet-' + edge} aria-label={label}
    onClose={() => {
      if (!dialog.current?.open) previous.current?.focus();
    }}
    onCancel={(event) => { event.preventDefault(); close(); }}
    onClick={(event) => { if (event.target === event.currentTarget) close(); }}>
    {open && <div className="sheet-content">
      <header className="sheet-header">
        <h2>{label}</h2>
        <button type="button" className="icon-button" aria-label="Закрыть панель" onClick={close}><X size={20} /></button>
      </header>
      {children}
    </div>}
  </dialog>;
}
