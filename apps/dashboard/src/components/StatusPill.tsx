type Props = { status: string };

export default function StatusPill({ status }: Props) {
  const normalized = status.toLowerCase();
  const tone = normalized === 'processed'
    ? 'success'
    : normalized === 'failed'
      ? 'danger'
      : normalized === 'processing'
        ? 'warning'
        : 'neutral';

  return <span className={`status-pill status-${tone}`}><span />{status}</span>;
}
