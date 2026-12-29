import React from "react";

interface PageHeaderProps {
  title: string;
  description?: string;
  action?: React.ReactNode;
}

export function PageHeader({ title, description, action }: PageHeaderProps) {
  return (
    <header className="flex flex-col gap-3 border-b border-border pb-6 md:flex-row md:items-end md:justify-between">
      <div className="min-w-0 space-y-1.5">
        <h1 className="font-serif text-3xl font-medium tracking-tight text-text leading-tight">
          {title}
        </h1>
        {description && (
          <p className="text-sm text-text-muted max-w-[65ch]">{description}</p>
        )}
      </div>
      {action && <div className="flex items-center shrink-0">{action}</div>}
    </header>
  );
}
