import type { ReactNode } from 'react';
import { BrandMark } from './Ui';

export function DesktopIntro() {
  return <div className="desktop-intro">
    <div className="intro-brand"><BrandMark /><span>VADAROD<span className="brand-dot">.</span></span></div>
    <p className="intro-title">Бизнес-банк<br />в одном чате</p>
    <p className="intro-copy">Запрашивайте выписку, проверяйте баланс и готовьте платежи через ассистента.</p>
  </div>;
}

export function DeviceFrame({ children }: { children: ReactNode }) {
  return <div className="device-frame">
    <div className="device-hardware" aria-hidden="true">
      <i className="device-camera" />
      <i className="device-home" />
    </div>
    <div className="device-screen">{children}</div>
  </div>;
}
