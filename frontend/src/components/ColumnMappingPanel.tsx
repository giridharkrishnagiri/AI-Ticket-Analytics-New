import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  getSavedMapping,
  getSuggestedMapping,
  saveMapping,
  type MappingRow,
} from "../api/mappings";

type Props = {
  ticketType: string;
  batchId: string;
  onSaved?: () => void;
};

type EditableRow = MappingRow & { dirty: boolean };

export function ColumnMappingPanel({ ticketType, batchId, onSaved }: Props) {
  const [rows, setRows] = useState<EditableRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const initialLoad = useRef(false);

  const loadSaved = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await getSavedMapping(ticketType);
      setRows(data.map((r) => ({ ...r, dirty: false })));
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load mapping");
    } finally {
      setLoading(false);
    }
  }, [ticketType]);

  useEffect(() => {
    if (!initialLoad.current) {
      initialLoad.current = true;
      void loadSaved();
    }
  }, [loadSaved]);

  async function handleAutoSuggest() {
    setLoading(true);
    setError(null);
    try {
      const suggested = await getSuggestedMapping(ticketType, batchId);
      setRows(
        suggested.map((r) => ({
          ...r,
          dirty: false,
        }))
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : "Auto-suggest failed");
    } finally {
      setLoading(false);
    }
  }

  function handleChange(targetCol: string, value: string) {
    setRows((prev) =>
      prev.map((r) =>
        r.target_col === targetCol
          ? { ...r, source_col: value === "" ? null : value, dirty: true }
          : r
      )
    );
  }

  function handleClearAll() {
    setRows((prev) => prev.map((r) => ({ ...r, source_col: null, dirty: true })));
  }

  async function handleSave() {
    setSaving(true);
    setError(null);
    setSavedMsg(null);
    try {
      const payload = rows.map((r) => ({
        target_col: r.target_col,
        source_col: r.source_col ?? null,
      }));
      const result = await saveMapping(ticketType, payload);
      setSavedMsg(`Saved ${result.rows_saved} mapping rows.`);
      setRows((prev) => prev.map((r) => ({ ...r, dirty: false })));
      onSaved?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Save failed");
    } finally {
      setSaving(false);
    }
  }

  // Collect all known source columns from current mapping (for dropdown)
  const knownSourceCols = Array.from(
    new Set(rows.map((r) => r.source_col).filter(Boolean) as string[])
  ).sort();

  // Group rows by section
  const sections = Array.from(new Set(rows.map((r) => r.section)));

  return (
    <div className="col-mapping-panel">
      <div className="col-mapping-panel__toolbar">
        <button
          type="button"
          className="btn btn--secondary"
          onClick={() => void handleAutoSuggest()}
          disabled={loading || saving}
        >
          Auto-suggest from source file
        </button>
        <button
          type="button"
          className="btn btn--secondary"
          onClick={handleClearAll}
          disabled={loading || saving}
        >
          Clear all
        </button>
        <button
          type="button"
          className="btn btn--primary"
          onClick={() => void handleSave()}
          disabled={loading || saving}
        >
          {saving ? "Saving…" : "Save mapping"}
        </button>
        {savedMsg && <span className="col-mapping-panel__saved">{savedMsg}</span>}
      </div>

      {error && <div className="alert alert--error">{error}</div>}
      {loading && <div className="col-mapping-panel__loading">Loading…</div>}

      {!loading &&
        sections.map((section) => {
          const sectionRows = rows.filter((r) => r.section === section);
          return (
            <div key={section} className="col-mapping-panel__section">
              <div className="col-mapping-panel__section-header">{section}</div>
              <table className="col-mapping-panel__table">
                <thead>
                  <tr>
                    <th>Target Column</th>
                    <th>Source Column</th>
                    <th>Required</th>
                  </tr>
                </thead>
                <tbody>
                  {sectionRows.map((row) => (
                    <tr
                      key={row.target_col}
                      className={
                        row.required && !row.source_col
                          ? "col-mapping-panel__row--missing-required"
                          : ""
                      }
                    >
                      <td className="col-mapping-panel__target-col">
                        {row.label}
                        <span className="col-mapping-panel__col-name">
                          {row.target_col}
                        </span>
                      </td>
                      <td>
                        <MappingSelect
                          value={row.source_col ?? ""}
                          knownCols={knownSourceCols}
                          onChange={(v) => handleChange(row.target_col, v)}
                          disabled={saving}
                        />
                      </td>
                      <td className="col-mapping-panel__required">
                        {row.required ? "✱" : ""}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        })}
    </div>
  );
}

type SelectProps = {
  value: string;
  knownCols: string[];
  onChange: (v: string) => void;
  disabled?: boolean;
};

function MappingSelect({ value, knownCols, onChange, disabled }: SelectProps) {
  // Include the current value in the list even if it's not in knownCols
  const options = value && !knownCols.includes(value) ? [value, ...knownCols] : knownCols;

  return (
    <select
      className="col-mapping-panel__select"
      value={value}
      onChange={(e) => onChange(e.target.value)}
      disabled={disabled}
    >
      <option value="">(unmapped)</option>
      {options.map((col) => (
        <option key={col} value={col}>
          {col}
        </option>
      ))}
    </select>
  );
}
