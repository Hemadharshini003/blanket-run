// Shared design-system UI primitives (lightweight, accessible, zero dependencies)

export function Card({ title, subtitle, pill, hero = false, children }) {
  return (
    <div className={hero ? "card card-hero" : "card"}>
      {(title || pill) && (
        <div className="card-header">
          <div>
            {title && <h3 className="card-title">{title}</h3>}
            {subtitle && <p className="meta">{subtitle}</p>}
          </div>
          {pill}
        </div>
      )}
      {children}
    </div>
  );
}

export function Button({ variant = "primary", className = "", type = "button", children, ...props }) {
  const variantClass =
    variant === "secondary"
      ? "btn-secondary"
      : variant === "danger"
      ? "btn-danger"
      : variant === "topbar"
      ? "btn-topbar"
      : "btn-primary";

  return (
    <button type={type} className={`btn ${variantClass} ${className}`.trim()} {...props}>
      {children}
    </button>
  );
}

export function StatusPill({ status, children }) {
  const key = String(status || "open").toLowerCase().replace(/\s+/g, "_");
  const label = children || String(status || "").replace(/_/g, " ");
  return <span className={`pill pill-${key}`}>{label}</span>;
}

export function ProgressBar({ value, max, label, variant = "blue" }) {
  const safeMax = Number(max) > 0 ? Number(max) : 1;
  const pct = Math.max(0, Math.min(100, Math.round((Number(value || 0) / safeMax) * 100)));

  return (
    <div className="progress-wrap">
      <div className="progress-meta">
        <span>{label}</span>
        <span>
          <strong className="key-num">{value}</strong> / {max} ({pct}%)
        </span>
      </div>
      <div className="progress-track" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <div className={`progress-fill ${variant === "blue" ? "" : variant}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export function Toast({ toast, onDismiss }) {
  if (!toast) return null;
  return (
    <div className={`toast ${toast.type}`} role="alert" aria-live="polite">
      <span>{toast.message}</span>
      <Button
        variant="secondary"
        style={{ minHeight: "34px", padding: "4px 10px" }}
        onClick={onDismiss}
      >
        Dismiss
      </Button>
    </div>
  );
}

export function EmptyState({ icon = "❄️", title, description }) {
  return (
    <div className="state-box empty-state">
      <div className="empty-icon" aria-hidden="true">
        {icon}
      </div>
      {title && <div className="empty-title">{title}</div>}
      {description && <div className="meta">{description}</div>}
    </div>
  );
}

export function SkeletonList({ count = 2 }) {
  return (
    <div aria-busy="true" aria-label="Loading">
      {Array.from({ length: count }).map((_, idx) => (
        <div className="skeleton-card" key={idx}>
          <div className="skeleton-line" />
          <div className="skeleton-line short" />
        </div>
      ))}
    </div>
  );
}
