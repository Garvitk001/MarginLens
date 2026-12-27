"use client";

import React from "react";
import { AlertTriangle } from "lucide-react";

interface NoticeBannerProps {
  tone?: "warning" | "error";
  children: React.ReactNode;
}

/** Shared inline alert strip for guarded states and validation feedback. */
export function NoticeBanner({ tone = "warning", children }: NoticeBannerProps) {
  const style =
    tone === "error"
      ? "border-red-600 bg-red-50/80 text-red-700"
      : "border-amber-500 bg-amber-50/70 text-amber-900";

  return (
    <div className={`flex items-center gap-2 border-l-2 px-3 py-2 text-xs ${style}`}>
      <AlertTriangle className="h-3.5 w-3.5 shrink-0" />
      <span>{children}</span>
    </div>
  );
}
