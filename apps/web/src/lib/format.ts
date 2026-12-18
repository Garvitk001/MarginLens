export function fmtUsd(val: number, decimals = 2): string {
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : "";
  return `${sign}$${abs.toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })}`;
}

export function fmtCompactUsd(val: number): string {
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : "";
  if (abs >= 1_000_000) return `${sign}$${(abs / 1_000_000).toFixed(2)}M`;
  if (abs >= 1_000) return `${sign}$${(abs / 1_000).toFixed(1)}K`;
  return `${sign}$${abs.toFixed(0)}`;
}

export function fmtBrl(val: number, decimals = 2): string {
  const abs = Math.abs(val);
  const sign = val < 0 ? "-" : "";
  return `${sign}BRL ${abs.toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })}`;
}

export function fmtPct(val: number, decimals = 2): string {
  return `${val.toFixed(decimals)}%`;
}

export function fmtBps(val: number): string {
  const sign = val > 0 ? "+" : "";
  return `${sign}${val.toFixed(1)} bps`;
}

export function fmtPp(bps: number, decimals = 2): string {
  const pp = bps / 100.0;
  const sign = pp > 0 ? "+" : "";
  return `${sign}${pp.toFixed(decimals)} pp`;
}

export function fmtConfidenceFromPval(p: number): string {
  if (p < 0.001) return "99.9%+ confidence";
  if (p < 0.01) return "99%+ confidence";
  if (p < 0.05) return "95%+ confidence";
  if (p < 0.10) return "Borderline (90%)";
  return "Not conclusive";
}

export function fmtInt(val: number): string {
  return Math.round(val).toLocaleString("en-US");
}

export function fmtPval(p: number): string {
  if (p === 0) return "< 1e-12";
  if (p < 0.0001) return p.toExponential(2);
  return p.toFixed(4);
}

export function downloadCsv(
  filename: string,
  headers: string[],
  rows: Array<Array<string | number>>
): void {
  const esc = (v: string | number) => {
    const s = String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const body = [headers.map(esc).join(","), ...rows.map((r) => r.map(esc).join(","))].join("\n");
  const blob = new Blob([body], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}
