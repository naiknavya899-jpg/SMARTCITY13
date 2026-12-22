export function PageHeader({ title, description, eyebrow, actions, className = '' }) {
  return <header className={`page-header ds-page-header ${className}`.trim()}>
    {eyebrow && <span className="ds-page-eyebrow">{eyebrow}</span>}
    <div className="ds-page-heading-row"><div><h1>{title}</h1>{description && <p>{description}</p>}</div>{actions && <div className="ds-page-actions">{actions}</div>}</div>
  </header>
}

export function Panel({ as: Element = 'section', className = '', children, ...props }) {
  return <Element className={`card ds-card ${className}`.trim()} {...props}>{children}</Element>
}

export function ActionButton({ variant = 'primary', className = '', children, ...props }) {
  return <button className={`btn btn-${variant} ds-button ${className}`.trim()} {...props}>{children}</button>
}
