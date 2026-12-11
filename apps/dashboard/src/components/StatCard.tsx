import type { ReactNode } from 'react';

type Props = {
  label: string;
  value: string | number;
  detail: string;
  icon: ReactNode;
  tone?: 'violet' | 'mint' | 'amber' | 'blue';
};

export default function StatCard({ label, value, detail, icon, tone = 'violet' }: Props) {
  return (
    <article className="stat-card">
      <div className="flex items-start justify-between gap-3">
        <div className="stat-label">{label}</div>
        <div className={`stat-icon stat-${tone}`}>{icon}</div>
      </div>
      <div className="stat-value">{value}</div>
      <div className="stat-detail">{detail}</div>
    </article>
  );
}
