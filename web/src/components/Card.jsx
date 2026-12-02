// The frame every display shares: an icon badge, a title, an optional subtitle, and the
// content. The whole card is the handle for moving it on the desktop and the tablet.
export function Card({ icon: Icon, title, subtitle, children }) {
  return (
    <section className="card">
      <header className="card-head">
        <div className="card-title">
          {Icon ? (
            <span className="card-badge" aria-hidden="true">
              <Icon size={15} strokeWidth={2.2} />
            </span>
          ) : null}
          <h2>{title}</h2>
        </div>
        {subtitle ? <span className="card-sub">{subtitle}</span> : null}
      </header>
      <div className="card-body">{children}</div>
    </section>
  );
}

// A short message inside a card (no data yet, a failure, a pairing needed...). An icon
// can say at a glance whether it is a wait, a problem or an empty list.
export function Notice({ icon: Icon, children }) {
  return (
    <p className="notice">
      {Icon ? <Icon size={16} strokeWidth={2} aria-hidden="true" /> : null}
      <span>{children}</span>
    </p>
  );
}

// An empty state: a large icon, a title and what to do next.
export function EmptyState({ icon: Icon, title, children }) {
  return (
    <div className="empty">
      <span className="empty-icon" aria-hidden="true">
        <Icon size={28} strokeWidth={1.8} />
      </span>
      <h3>{title}</h3>
      {children ? <p>{children}</p> : null}
    </div>
  );
}
