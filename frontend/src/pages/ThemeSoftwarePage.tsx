import { useEffect, useMemo, useState } from "react";
import { fetchJson, postJson } from "../api/client";
import { useDashboardTheme } from "../dgs/ThemeContext";

type FlagRow = {
  id: string;
  fingerprint?: string | null;
  kind: "near_miss" | "new_candidate" | "software_missing" | string;
  status: string;
  vendor_id?: string | null;
  theme_hint?: string | null;
  theme_hint_normalized?: string | null;
  proposed_theme_name?: string | null;
  near_miss_theme_id?: string | null;
  near_miss_score?: number | null;
  near_misses?: unknown;
  media_hint?: string | null;
  os_hint?: string | null;
  theme_id?: string | null;
  chosen_theme_id?: string | null;
  chosen_software_id?: string | null;
  ims_id?: string | null;
  project_catalog_id?: string | null;
  source_path?: string | null;
  serials?: unknown;
  note?: string | null;
  created_at?: string | null;
  resolved_at?: string | null;
  resolved_by?: string | null;
};

export type ThemeSoftwareSummary = {
  open_count: number;
  by_kind?: {
    near_miss?: number;
    new_candidate?: number;
    software_missing?: number;
  };
};

type QueuePayload = {
  open_count: number;
  count: number;
  status: string;
  kind: string;
  flags: FlagRow[];
  note?: string;
  apply_catalog?: boolean;
};

const SELECT_CLS =
  "rounded-lg border border-white/10 bg-[#141922] px-2.5 py-1.5 text-sm text-[#f3f5f9] outline-none focus:border-[#6eb5ff]/40";

const KIND_LABEL: Record<string, string> = {
  near_miss: "Near miss",
  new_candidate: "New theme",
  software_missing: "Software missing",
};

export default function ThemeSoftwarePage({
  summary = null,
  onResolved = () => {},
}: {
  summary?: ThemeSoftwareSummary | null;
  onResolved?: () => void;
}) {
  const t = useDashboardTheme();
  const [statusFilter, setStatusFilter] = useState<"open" | "all" | "resolved">("open");
  const [kindFilter, setKindFilter] = useState<"all" | "near_miss" | "new_candidate" | "software_missing">(
    "all",
  );
  const [data, setData] = useState<QueuePayload | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [aliasThemeId, setAliasThemeId] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveErr, setSaveErr] = useState<string | null>(null);
  const [ownSummary, setOwnSummary] = useState<ThemeSoftwareSummary | null>(null);

  const rail = ownSummary ?? summary;

  const reload = (status: typeof statusFilter, kind: typeof kindFilter) => {
    setLoading(true);
    setErr(null);
    fetchJson<QueuePayload>(
      `/api/theme-software-queue/queue?status=${encodeURIComponent(status)}&kind=${encodeURIComponent(kind)}`,
    )
      .then((d) => {
        setData(d);
        setSelectedId((cur) => {
          if (cur && d.flags.some((f) => f.id === cur)) return cur;
          return d.flags[0]?.id ?? null;
        });
      })
      .catch((e: Error) => {
        setData(null);
        setErr(e.message);
      })
      .finally(() => setLoading(false));
  };

  const refreshSummary = () => {
    fetchJson<ThemeSoftwareSummary>("/api/theme-software-queue/summary")
      .then((d) => {
        setOwnSummary(d);
        window.dispatchEvent(
          new CustomEvent("dgs-theme-software-open", { detail: d.open_count }),
        );
      })
      .catch(() => {
        setOwnSummary(null);
        window.dispatchEvent(new CustomEvent("dgs-theme-software-open", { detail: 0 }));
      });
  };

  useEffect(() => {
    reload(statusFilter, kindFilter);
  }, [statusFilter, kindFilter]);

  useEffect(() => {
    refreshSummary();
  }, []);

  const selected = useMemo(
    () => data?.flags.find((f) => f.id === selectedId) ?? null,
    [data, selectedId],
  );

  useEffect(() => {
    setNote("");
    setSaveErr(null);
    setAliasThemeId(selected?.near_miss_theme_id || selected?.theme_id || "");
  }, [selectedId, selected?.near_miss_theme_id, selected?.theme_id]);

  const resolve = async (action: "alias" | "create" | "reject") => {
    if (!selected) return;
    setSaving(true);
    setSaveErr(null);
    try {
      await postJson("/api/theme-software-queue/queue/resolve", {
        id: selected.id,
        action,
        note,
        chosen_theme_id: action === "alias" ? aliasThemeId : undefined,
      });
      setNote("");
      onResolved();
      refreshSummary();
      reload(statusFilter, kindFilter);
    } catch (e) {
      setSaveErr(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  const forbidden = Boolean(err && (err.startsWith("403") || err.includes("No dgs_theme_software")));
  const byKind = rail?.by_kind;

  return (
    <div className="space-y-6">
      <section className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className={t.pageTitle}>Theme / Software</h2>
          <p className={t.pageSub}>
            {forbidden
              ? "No access to this validation queue."
              : err
                ? `Queue unavailable (${err}). Apply catalog_resolve_candidate DDL + rebuild the API.`
                : loading
                  ? "Loading unresolved theme/software candidates…"
                  : data
                    ? `${rail?.open_count ?? data.open_count} open · disposition only until planned ingest feeds this queue`
                    : "Validation inbox for theme/software mismatches."}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <label className={`inline-flex items-center gap-2 text-sm ${t.code}`}>
            <span className="font-medium">Kind</span>
            <select
              value={kindFilter}
              onChange={(e) => setKindFilter(e.target.value as typeof kindFilter)}
              className={SELECT_CLS}
            >
              <option value="all">All</option>
              <option value="near_miss">Near miss</option>
              <option value="new_candidate">New theme</option>
              <option value="software_missing">Software missing</option>
            </select>
          </label>
          <label className={`inline-flex items-center gap-2 text-sm ${t.code}`}>
            <span className="font-medium">Show</span>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as typeof statusFilter)}
              className={SELECT_CLS}
            >
              <option value="open">Open</option>
              <option value="resolved">Resolved</option>
              <option value="all">Open + resolved</option>
            </select>
          </label>
        </div>
      </section>

      {!forbidden && byKind && (
        <div className={`rounded-lg border border-white/10 bg-[#141922] px-3 py-2 text-sm ${t.code}`}>
          <span className="font-medium text-[#f3f5f9]">Open · </span>
          {byKind.near_miss ?? 0} near miss · {byKind.new_candidate ?? 0} new theme ·{" "}
          {byKind.software_missing ?? 0} software missing
        </div>
      )}

      {err && !forbidden ? (
        <div className="rounded-lg border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-sm text-rose-300">
          {err}
        </div>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1.4fr)_minmax(280px,0.9fr)]">
        <div className="overflow-hidden rounded-xl border border-white/10 bg-[#141922]">
          <div className="overflow-x-auto">
            <table className="min-w-full text-left text-sm">
              <thead className="border-b border-white/10 text-[#9aa3b2]">
                <tr>
                  <th className="px-3 py-2 font-medium">Kind</th>
                  <th className="px-3 py-2 font-medium">Theme hint</th>
                  <th className="px-3 py-2 font-medium">Media</th>
                  <th className="px-3 py-2 font-medium">IMS / Catalog</th>
                  <th className="px-3 py-2 font-medium">Status</th>
                </tr>
              </thead>
              <tbody>
                {!loading && (data?.flags.length ?? 0) === 0 ? (
                  <tr>
                    <td colSpan={5} className="px-3 py-8 text-center text-[#9aa3b2]">
                      No candidates yet. Planned OPEN ingest will enqueue mismatches here before
                      inventing catalog rows.
                    </td>
                  </tr>
                ) : null}
                {(data?.flags ?? []).map((row) => {
                  const on = row.id === selectedId;
                  return (
                    <tr
                      key={row.id}
                      onClick={() => setSelectedId(row.id)}
                      className={`cursor-pointer border-t border-white/5 ${
                        on ? "bg-[#6eb5ff]/10" : "hover:bg-white/5"
                      }`}
                    >
                      <td className="px-3 py-2 font-mono text-xs text-[#c5cdd9]">
                        {KIND_LABEL[row.kind] || row.kind}
                      </td>
                      <td className="px-3 py-2 text-[#f3f5f9]">
                        {row.theme_hint || row.proposed_theme_name || "—"}
                        {row.near_miss_theme_id ? (
                          <div className="text-xs text-[#9aa3b2]">
                            near {row.near_miss_theme_id}
                            {row.near_miss_score != null ? ` · ${row.near_miss_score.toFixed(2)}` : ""}
                          </div>
                        ) : null}
                      </td>
                      <td className="px-3 py-2 font-mono text-xs text-[#c5cdd9]">
                        {row.media_hint || "—"}
                      </td>
                      <td className="px-3 py-2 font-mono text-xs text-[#c5cdd9]">
                        {row.ims_id || "—"}
                        {row.project_catalog_id ? ` / ${row.project_catalog_id}` : ""}
                      </td>
                      <td className="px-3 py-2 text-xs text-[#9aa3b2]">{row.status}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>

        <div className="space-y-3 rounded-xl border border-white/10 bg-[#141922] p-4">
          <h3 className="text-sm font-medium text-[#f3f5f9]">Resolve</h3>
          {!selected ? (
            <p className={`text-sm ${t.code}`}>Select a candidate.</p>
          ) : (
            <>
              <dl className={`space-y-1 text-sm ${t.code}`}>
                <div>
                  <dt className="text-[#9aa3b2]">Proposed catalog name</dt>
                  <dd className="text-[#f3f5f9]">{selected.proposed_theme_name || "—"}</dd>
                </div>
                <div>
                  <dt className="text-[#9aa3b2]">Vendor</dt>
                  <dd className="font-mono text-xs">{selected.vendor_id || "—"}</dd>
                </div>
                <div>
                  <dt className="text-[#9aa3b2]">Source</dt>
                  <dd className="break-all text-xs">{selected.source_path || "—"}</dd>
                </div>
              </dl>

              {selected.status === "pending" ? (
                <>
                  <label className="block space-y-1 text-sm">
                    <span className="font-medium text-[#c5cdd9]">Alias theme id</span>
                    <input
                      value={aliasThemeId}
                      onChange={(e) => setAliasThemeId(e.target.value)}
                      placeholder="TH-#####"
                      className={`w-full ${SELECT_CLS}`}
                    />
                  </label>
                  <label className="block space-y-1 text-sm">
                    <span className="font-medium text-[#c5cdd9]">Note</span>
                    <textarea
                      value={note}
                      onChange={(e) => setNote(e.target.value)}
                      rows={3}
                      className={`w-full ${SELECT_CLS}`}
                      placeholder="Required — why alias / create / reject"
                    />
                  </label>
                  {saveErr ? (
                    <div className="rounded-lg border border-rose-500/25 bg-rose-500/10 px-3 py-2 text-sm text-rose-300">
                      {saveErr}
                    </div>
                  ) : null}
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => resolve("alias")}
                      className="rounded-lg border border-[#6eb5ff]/40 bg-[#6eb5ff]/15 px-3 py-1.5 text-sm text-[#f3f5f9] disabled:opacity-50"
                    >
                      Alias existing
                    </button>
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => resolve("create")}
                      className="rounded-lg border border-amber-400/40 bg-amber-400/10 px-3 py-1.5 text-sm text-[#f3f5f9] disabled:opacity-50"
                    >
                      Mark create
                    </button>
                    <button
                      type="button"
                      disabled={saving}
                      onClick={() => resolve("reject")}
                      className="rounded-lg border border-white/15 bg-white/5 px-3 py-1.5 text-sm text-[#c5cdd9] disabled:opacity-50"
                    >
                      Reject
                    </button>
                  </div>
                  <p className={`text-xs ${t.code}`}>
                    Disposition only — catalog invent + OPEN software_id patch are deferred until
                    ingest feeds this queue.
                  </p>
                </>
              ) : (
                <p className={`text-sm ${t.code}`}>
                  Resolved as <span className="text-[#f3f5f9]">{selected.status}</span>
                  {selected.resolved_by ? ` by ${selected.resolved_by}` : ""}.
                  {selected.note ? ` ${selected.note}` : ""}
                </p>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}
