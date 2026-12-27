"use client";

import React from "react";
import { ArrowUpDown } from "lucide-react";

interface SortableThProps {
  label: string;
  active: boolean;
  onClick: () => void;
  align?: "left" | "right";
  className?: string;
}

/** Shared sortable column header with active sort state indicator. */
export function SortableTh({
  label,
  active,
  onClick,
  align = "right",
  className = "py-2 px-3",
}: SortableThProps) {
  return (
    <th className={`${className} ${align === "right" ? "text-right" : "text-left"}`}>
      <button
        type="button"
        onClick={onClick}
        className={`inline-flex items-center gap-1 transition-colors hover:text-[#0F172A] ${
          active ? "font-semibold text-[#0F172A]" : ""
        }`}
      >
        {label}
        <ArrowUpDown className={`h-3 w-3 ${active ? "text-[#2563EB]" : ""}`} />
      </button>
    </th>
  );
}
