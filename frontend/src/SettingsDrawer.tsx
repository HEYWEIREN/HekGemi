import { useEffect, useState } from "react";

import { api } from "./api";
import { Select } from "./ui";

export function SettingsDrawer({
  open,
  onClose,
  defaults,
  setDefaults,
}: {
  open: boolean;
  onClose: () => void;
  defaults: { cwd: string; model: string; mode: "confirm" | "yolo" };
  setDefaults: (next: { cwd: string; model: string; mode: "confirm" | "yolo" }) => void;
}) {
  const [doctor, setDoctor] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [picking, setPicking] = useState(false);

  useEffect(() => {
    if (!open) return;
    api
      .doctor(defaults.cwd)
      .then((result) => setDoctor(JSON.stringify(result, null, 2)))
      .catch((error: Error) => setDoctor(error.message));
  }, [open, defaults.cwd]);

  if (!open) return null;

  const save = async () => {
    setSaving(true);
    setMessage("");
    try {
      if (defaults.model.trim()) {
        await api.configWrite("model.model_name", defaults.model.trim(), defaults.cwd);
      }
      setMessage("已保存到用户配置");
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "保存失败");
    } finally {
      setSaving(false);
    }
  };

  const browseCwd = async () => {
    setPicking(true);
    setMessage("");
    try {
      const result = await api.pickDirectory(defaults.cwd);
      if (result.path) setDefaults({ ...defaults, cwd: result.path });
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "无法打开目录选择器");
    } finally {
      setPicking(false);
    }
  };

  return (
    <div className="settings-overlay" role="dialog" aria-label="Settings">
      <div className="settings-card">
        <div className="status-card-head">
          <strong>设置</strong>
          <button type="button" onClick={onClose} aria-label="Close">×</button>
        </div>
        <label className="settings-field">
          <span>默认 CWD</span>
          <div className="settings-cwd-row">
            <input className="control" value={defaults.cwd} onChange={(event) => setDefaults({ ...defaults, cwd: event.target.value })} />
            <button type="button" className="control-btn" disabled={picking} onClick={() => void browseCwd()}>
              {picking ? "…" : "浏览…"}
            </button>
          </div>
        </label>
        <label className="settings-field">
          <span>默认模型</span>
          <input className="control" value={defaults.model} onChange={(event) => setDefaults({ ...defaults, model: event.target.value })} />
        </label>
        <label className="settings-field">
          <span>默认权限模式</span>
          <Select
            value={defaults.mode}
            ariaLabel="Mode"
            options={[
              { value: "confirm", label: "确认 · workspace-write" },
              { value: "yolo", label: "Yolo · danger-full-access" },
            ]}
            onChange={(value) => setDefaults({ ...defaults, mode: value as "confirm" | "yolo" })}
          />
        </label>
        <div className="settings-actions">
          <button type="button" className="control-btn primary" disabled={saving} onClick={() => void save()}>
            {saving ? "…" : "保存"}
          </button>
          {message && <span className="settings-msg">{message}</span>}
        </div>
        <div className="settings-doctor">
          <div className="eyebrow">DOCTOR</div>
          <pre>{doctor || "…"}</pre>
        </div>
      </div>
    </div>
  );
}
