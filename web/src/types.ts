export interface UserInfo {
  id: number;
  username: string;
  display_name: string;
  role: string;
  permissions: string[];
  totp_enabled: boolean;
}

export function hasPerm(user: UserInfo | null, perm: string): boolean {
  if (!user) return false;
  return user.permissions.includes("*") || user.permissions.includes(perm);
}

export interface Stats {
  cpu_percent: number;
  cpu_per_core: number[];
  cpu_freq_mhz: number | null;
  load_avg: number[];
  temperature_c: number | null;
  memory: { total: number; used: number; percent: number };
  swap: { total: number; used: number; percent: number };
  disk: { total: number; used: number; percent: number };
  net: { bytes_recv: number; bytes_sent: number; rx_rate: number; tx_rate: number };
  uptime_seconds: number;
  timestamp: number;
}

export interface FileEntry {
  name: string;
  is_dir: boolean;
  size: number;
  mtime: number;
}

export function fmtBytes(n: number): string {
  if (!isFinite(n) || n < 0) return "–";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  while (n >= 1024 && i < units.length - 1) {
    n /= 1024;
    i++;
  }
  return `${n >= 100 || i === 0 ? Math.round(n) : n.toFixed(1)} ${units[i]}`;
}

export function fmtUptime(sec: number): string {
  const d = Math.floor(sec / 86400);
  const h = Math.floor((sec % 86400) / 3600);
  const m = Math.floor((sec % 3600) / 60);
  if (d > 0) return `${d}d ${h}h`;
  if (h > 0) return `${h}h ${m}m`;
  return `${m}m`;
}
