import type { ReactNode } from "react";

type BusinessPageHeaderProps = {
  eyebrow: string;
  title: string;
  description: string;
  actions?: ReactNode;
};

export function BusinessPageHeader({
  eyebrow,
  title,
  description,
  actions,
}: BusinessPageHeaderProps) {
  return (
    <header className="page-heading business-page-header" aria-label={title}>
      <div>
        <small>{eyebrow}</small>
        <h1>{title}</h1>
        <p>{description}</p>
      </div>
      {actions ? <div className="business-page-actions">{actions}</div> : null}
    </header>
  );
}

type BusinessPageToolbarProps = {
  label: string;
  children: ReactNode;
  className?: string;
};

export function BusinessPageToolbar({
  label,
  children,
  className = "",
}: BusinessPageToolbarProps) {
  return (
    <div
      className={`business-page-toolbar ${className}`.trim()}
      role="group"
      aria-label={label}
    >
      {children}
    </div>
  );
}


type BusinessSplitLayoutProps = {
  label: string;
  className: string;
  children: ReactNode;
};

/**
 * Shared, presentation-only container for list/detail workspaces.
 * Selection, data loading, navigation and business actions remain page-owned.
 */
export function BusinessSplitLayout({
  label,
  className,
  children,
}: BusinessSplitLayoutProps) {
  return (
    <div
      className={`business-split-layout ${className}`.trim()}
      role="group"
      aria-label={label}
    >
      {children}
    </div>
  );
}
