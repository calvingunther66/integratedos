import { useState } from "react";
import { apiPost } from "../api";
import { useAuth } from "../auth";

export default function Settings() {
  const { user, refresh, logout } = useAuth();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [pwMsg, setPwMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const [totpSetup, setTotpSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [totpCode, setTotpCode] = useState("");
  const [totpPassword, setTotpPassword] = useState("");
  const [totpMsg, setTotpMsg] = useState<{ ok: boolean; text: string } | null>(null);

  async function changePassword(e: React.FormEvent) {
    e.preventDefault();
    setPwMsg(null);
    try {
      await apiPost("/api/auth/change-password", { current_password: current, new_password: next });
      setPwMsg({ ok: true, text: "Password changed. Sign in again with the new password." });
      setTimeout(() => logout(), 1500);
    } catch (err: any) {
      setPwMsg({ ok: false, text: err.message });
    }
  }

  async function startTotp() {
    setTotpMsg(null);
    try {
      const data = await apiPost("/api/auth/totp/setup");
      setTotpSetup(data);
    } catch (err: any) {
      setTotpMsg({ ok: false, text: err.message });
    }
  }

  async function enableTotp(e: React.FormEvent) {
    e.preventDefault();
    setTotpMsg(null);
    try {
      await apiPost("/api/auth/totp/enable", { code: totpCode });
      setTotpSetup(null);
      setTotpCode("");
      setTotpMsg({ ok: true, text: "Two-factor authentication enabled." });
      await refresh();
    } catch (err: any) {
      setTotpMsg({ ok: false, text: err.message });
    }
  }

  async function disableTotp(e: React.FormEvent) {
    e.preventDefault();
    setTotpMsg(null);
    try {
      await apiPost("/api/auth/totp/disable", { password: totpPassword });
      setTotpPassword("");
      setTotpMsg({ ok: true, text: "Two-factor authentication disabled." });
      await refresh();
    } catch (err: any) {
      setTotpMsg({ ok: false, text: err.message });
    }
  }

  return (
    <div>
      <h1 className="page-title">Settings</h1>
      <p className="page-sub">
        Signed in as <b>{user?.username}</b> · role {user?.role}
      </p>

      <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(320px, 420px))" }}>
        <form className="card" onSubmit={changePassword}>
          <h3 style={{ marginTop: 0 }}>Change password</h3>
          <div style={{ display: "flex", flexDirection: "column", gap: 10 }}>
            <label className="field">
              Current password
              <input type="password" value={current} onChange={(e) => setCurrent(e.target.value)} autoComplete="current-password" />
            </label>
            <label className="field">
              New password (min 8 chars)
              <input type="password" value={next} onChange={(e) => setNext(e.target.value)} autoComplete="new-password" />
            </label>
            {pwMsg && <div className={pwMsg.ok ? "success" : "error"}>{pwMsg.text}</div>}
            <button className="primary" disabled={!current || next.length < 8}>
              Change password
            </button>
          </div>
        </form>

        <div className="card">
          <h3 style={{ marginTop: 0 }}>Two-factor authentication</h3>
          {totpMsg && <div className={totpMsg.ok ? "success" : "error"} style={{ marginBottom: 8 }}>{totpMsg.text}</div>}
          {!user?.totp_enabled && !totpSetup && (
            <>
              <p className="muted" style={{ marginTop: 0 }}>
                Add a TOTP authenticator app (e.g. Google Authenticator, Aegis) as a second factor.
              </p>
              <button className="primary" onClick={startTotp}>
                Set up 2FA
              </button>
            </>
          )}
          {totpSetup && (
            <form onSubmit={enableTotp} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <p className="muted" style={{ margin: 0 }}>
                Add this secret to your authenticator app, then enter the 6-digit code to confirm.
              </p>
              <div className="mono" style={{ wordBreak: "break-all", background: "var(--page)", padding: 10, borderRadius: 8 }}>
                {totpSetup.secret}
              </div>
              <a className="mono" style={{ fontSize: 11.5, wordBreak: "break-all" }} href={totpSetup.otpauth_uri}>
                {totpSetup.otpauth_uri}
              </a>
              <label className="field">
                Code
                <input value={totpCode} onChange={(e) => setTotpCode(e.target.value)} inputMode="numeric" placeholder="123456" />
              </label>
              <div className="row">
                <button type="button" className="ghost" onClick={() => setTotpSetup(null)}>
                  Cancel
                </button>
                <button className="primary" disabled={totpCode.length < 6}>
                  Confirm & enable
                </button>
              </div>
            </form>
          )}
          {user?.totp_enabled && (
            <form onSubmit={disableTotp} style={{ display: "flex", flexDirection: "column", gap: 10 }}>
              <span className="badge">
                <span className="s-dot s-good" />
                2FA is enabled
              </span>
              <label className="field">
                Confirm password to disable
                <input type="password" value={totpPassword} onChange={(e) => setTotpPassword(e.target.value)} />
              </label>
              <button className="danger" disabled={!totpPassword}>
                Disable 2FA
              </button>
            </form>
          )}
        </div>
      </div>
    </div>
  );
}
