import type { ReactNode } from 'react';
import { AlertCircle, RefreshCw } from 'lucide-react';

export function LoadingState({ message }: { message: string }) {
  return <div className="loading-card" role="status" aria-live="polite"><span className="loading-indicator" aria-hidden="true" />{message}</div>;
}

export function ErrorState({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <div className="alert alert-error query-error" role="alert">
      <div className="query-error-copy"><AlertCircle size={17} aria-hidden="true" /><span>{message}</span></div>
      <button className="button-secondary" type="button" onClick={onRetry}><RefreshCw size={14} /> Retry</button>
    </div>
  );
}

export function EmptyState({ icon, title, description }: { icon: ReactNode; title: string; description: string }) {
  return <div className="panel empty-state">{icon}<strong>{title}</strong><span>{description}</span></div>;
}
