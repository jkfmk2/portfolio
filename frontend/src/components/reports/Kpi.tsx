import type { ReactNode } from "react";
import { Card, cn } from "../ui";

export function Kpi({
  label,
  value,
  sub,
  accent,
  icon,
}: {
  label: string;
  value: string;
  sub?: ReactNode;
  accent?: boolean;
  icon?: ReactNode;
}) {
  return (
    <Card tone={accent ? "accent" : undefined} className="p-5">
      <div className="flex items-start justify-between gap-3">
        <p className={cn("text-xs font-medium", accent ? "text-indigo-600" : "text-slate-500")}>
          {label}
        </p>
        {icon ? (
          <span
            className={cn(
              "flex h-8 w-8 items-center justify-center rounded-lg",
              accent ? "bg-indigo-100 text-indigo-600" : "bg-slate-100 text-slate-500",
            )}
          >
            {icon}
          </span>
        ) : null}
      </div>
      <p
        className={cn(
          "tabular mt-3 text-2xl font-bold tracking-tight",
          accent ? "text-indigo-900" : "text-slate-900",
        )}
      >
        {value}
      </p>
      {sub ? (
        <div className={cn("mt-1.5 text-xs", accent ? "text-indigo-600" : "text-slate-500")}>
          {sub}
        </div>
      ) : null}
    </Card>
  );
}
