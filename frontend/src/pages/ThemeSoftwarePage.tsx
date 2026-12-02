import { useEffect, useMemo, useState } from "react";
import { fetchJson, postJson } from "../api/client";
import { useDashboardTheme } from "../dgs/ThemeContext";

type NearMiss = {
  theme_id: string;
  theme_name: string;
  vendor_id?: string | null;
  vendor_name?: string | null;
  score: number;
};

type FlagRow = {
  id: string;
  kind: string;
  status: string;
  vendor_id?: string | null;
  theme_hint?: string | null;
  proposed_theme_name?: string | null;
  near_miss_theme_id?: string | null;
  near_miss_score?: number | null;
  near_misses?: NearMiss[] | null;
  media_hint?: string | null;
  cabinet_hint?: string | null;
  source_kind?: string | null;
  source_path?: string | null;
  unverified_theme_id?: string | null;
  ims_id?: string | null;
  project_catalog_id?: string | null;
  serials?: unknown;
  note?: string | null;
  created_at?: string | null;
};

export type ThemeSoftwareSummary = {
  open_count: number;
  by_kind?: {
    near_miss?: number;
    new_candidate?: number;
    software_missing?: number;
  };
  theme_first?: boolean;
};

type QueuePayload = {
  open_count: number;
  count: number;
  flags: FlagRow[];
  note?: string;
};

const SELECT_CLS =
  "rounded-lg border border-white/10 bg-[#141922] px-2.5 py-1.5 text-sm text-[#f3f5f9] outline-none focus:border-[#6eb5ff]/40";

const BTN =
  "rounded-lg border border-white/15 bg-[#1a2030] px-3 py-1.5 text-sm text-[#f3f5f9] hover:border-[#6eb5ff]/40 disabled:opacity-40";
const BTN_PRIMARY =
  "rounded-lg border border-[#6eb5ff]/40 bg-[#6eb5ff]/15 px-3 py-1.5 text-sm text-[#f3f5f9] hover:bg-[#6eb5ff]/25 disabled:opacity-40";

function sourceLabel(f: FlagRow): string {
  if (f.source_kind === "workbench_temp") return "Workbench temp";
  if (f.source_kind === "project_open") return "Project OPEN";
  return f.source_kind || "—";
}

export default function ThemeSoftwarePage({
  summary = null,
  onResolved = () => {},
}: {
  summary?: ThemeSoftwareSummary | null;
  onResolved?: () => void;
}) {
  const t = useDashboardTheme();
  const [statusFilter, setStatusFilter] = useState<"open" | "all">("open");
  const [kindFilter, setKindFilter] = useState<
    "all" | "near_miss" | "new_candidate" | "software_missing"
  >("all");
  const [data, setData] = useState<QueuePayload | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [editName, setEditName] = useState("");
  const [chosenThemeId, setChosenThemeId] = useState("");
  const [vendorId, setVendorId] = useState("");
  const [saving, setSaving] = useState(false);
  const [saveErr, setSaveErr] = useState<string | null>(null);
  const [ownSummary, setOwnSummary] = useState<ThemeSoftwareSummary | null>(null);

  const rail = ownSummary ?? summary;

  const reload = (filter: "open" | "all", kind: typeof kindFilter) => {
    setLoading(true);
    setErr(null);
    fetchJson<QueuePayload>(
      `/api/theme-software-queue/queue?status=${filter}&kind=${kind}`,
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
    setEditName(selected?.proposed_theme_name || selected?.theme_hint || "");
    setChosenThemeId(selected?.near_miss_theme_id || "");
    setVendorId(selected?.vendor_id || "");
  }, [selectedId, selected?.proposed_theme_name, selected?.theme_hint, selected?.near_miss_theme_id, selected?.vendor_id]);

  const run = async (action: string) => {
    if (!selected) return;
    setSaving(true);
    setSaveErr(null);
    try {
      const body: Record<string, string | undefined> = {
        id: selected.id,
        action,
        note,
      };
      if (action === "edit" || action === "promote") {
        body.proposed_theme_name = editName;
      }
      if (action === "link" || action === "promote") {
        body.vendor_id = vendorId || undefined;
      }
      if (action === "link") {
        body.chosen_theme_id = chosenThemeId || undefined;
      }
      await postJson("/api/theme-software-queue/queue/resolve", body);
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

  const sync = async () => {
    setSyncing(true);
    setSaveErr(null);
    try {
      await postJson("/api/theme-software-queue/queue/sync", {});
      refreshSummary();
      reload(statusFilter, kindFilter);
      onResolved();
    } catch (e) {
      setSaveErr(e instanceof Error ? e.message : String(e));
    } finally {
      setSyncing(false);
    }
  };

  const forbidden = Boolean(err && err.startsWith("403"));
  const nearMisses = Array.isArray(selected?.near_misses) ? selected!.near_misses! : [];

  return (
    <div className="space-y-6">
      <section className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className={t.pageTitle}>Theme / Software</h2>
          <p className={t.pageSub}>
            {forbidden
              ? "No access to this queue."
              : err
                ? `Queue unavailable (${err}).`
                : loading
                  ? "Loading candidates…"
                  : data
                    ? `${data.open_count} open · theme first, then compliance attaches software`
                    : "Sync Workbench temps or project OPEN hints to fill the queue."}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <button type="button" className={BTN_PRIMARY} disabled={syncing} onClick={sync}>
            {syncing ? "Syncing…" : "Sync from Workbench / Projects"}
          </button>
          <label className={`inline-flex items-center gap-2 text-sm ${t.code}`}>
            <span className="font-medium">Kind</span>
            <select
              value={kindFilter}
              onChange={(e) => setKindFilter(e.target.value as typeof kindFilter)}
              className={SELECT_CLS}
            >
              <option value="all">All</option>
              <option value="near_miss">Near miss</option>
              <option value="new_candidate">New</option>
              <option value="software_missing">Software missing</option>
            </select>
          </label>
          <label className={`inline-flex items-center gap-2 text-sm ${t.code}`}>
            <span className="font-medium">Show</span>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as "open" | "all")}
              className={SELECT_CLS}
            >
              <option value="open">Open</option>
              <option value="all">Open + resolved</option>
            </select>
          </label>
        </div>
      </section>

      {rail && (
        <div className={`rounded-lg border border-white/10 bg-[#141922] px-3 py-2 text-sm ${t.code}`}>
          <span className="font-medium text-[#f3f5f9]">Open · </span>
          {rail.open_count} total
          {" · "}
          near miss {rail.by_kind?.near_miss ?? 0}
          {" · "}
          new {rail.by_kind?.new_candidate ?? 0}
          {" · "}
          software {rail.by_kind?.software_missing ?? 0}
        </div>
      )}

      {!forbidden && (
        <div className="grid gap-4 lg:grid-cols-[1.2fr_1fr]">
          <div className="overflow-auto rounded-xl border border-white/10">
            <table className="min-w-full text-left text-sm">
              <thead className="bg-[#141922] text-[#9aa3b2]">
                <tr>
                  <th className="px-3 py-2 font-medium">Title</th>
                  <th className="px-3 py-2 font-medium">Kind</th>
                  <th className="px-3 py-2 font-medium">Source</th>
                  <th className="px-3 py-2 font-medium">Near</th>
                </tr>
              </thead>
              <tbody>
                {(data?.flags ?? []).map((f) => {
                  const on = f.id === selectedId;
                  return (
                    <tr
                      key={f.id}
                      className={`cursor-pointer border-t border-white/5 ${
                        on ? "bg-[#6eb5ff]/10" : "hover:bg-white/5"
                      }`}
                      onClick={() => setSelectedId(f.id)}
                    >
                      <td className="px-3 py-2 text-[#f3f5f9]">
                        {f.proposed_theme_name || f.theme_hint || "—"}
                        {f.status !== "pending" ? (
                          <span className="ml-2 text-xs text-[#9aa3b2]">{f.status}</span>
                        ) : null}
                      </td>
                      <td className="px-3 py-2 font-mono text-xs text-[#c5cdd9]">{f.kind}</td>
                      <td className="px-3 py-2 text-xs text-[#c5cdd9]">{sourceLabel(f)}</td>
                      <td className="px-3 py-2 font-mono text-xs text-[#c5cdd9]">
                        {f.near_miss_theme_id
                          ? `${f.near_miss_theme_id}${
                              f.near_miss_score != null ? ` · ${f.near_miss_score.toFixed(2)}` : ""
                            }`
                          : "—"}
                      </td>
                    </tr>
                  );
                })}
                {!loading && (data?.flags?.length ?? 0) === 0 ? (
                  <tr>
                    <td className="px-3 py-6 text-[#9aa3b2]" colSpan={4}>
                      No candidates. Sync Workbench temps or leave OPEN project notes with theme=.
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>

          <div className="space-y-3 rounded-xl border border-white/10 bg-[#141922] p-4">
            {selected ? (
              <>
                <div>
                  <div className="text-xs uppercase tracking-wide text-[#9aa3b2]">Selected</div>
                  <div className="mt-1 text-lg text-[#f3f5f9]">
                    {selected.proposed_theme_name || selected.theme_hint}
                  </div>
                  <div className={`mt-1 text-xs ${t.code}`}>
                    {sourceLabel(selected)}
                    {selected.source_path ? ` · ${selected.source_path}` : ""}
                    {selected.ims_id ? ` · ${selected.ims_id}` : ""}
                    {selected.unverified_theme_id ? " · UV linked" : ""}
                  </div>
                </div>

                <label className="block space-y-1 text-sm">
                  <span className="text-[#9aa3b2]">Title (edit / promote)</span>
                  <input
                    value={editName}
                    onChange={(e) => setEditName(e.target.value)}
                    className={`w-full ${SELECT_CLS}`}
                  />
                </label>

                <label className="block space-y-1 text-sm">
                  <span className="text-[#9aa3b2]">Vendor id (required to promote)</span>
                  <input
                    value={vendorId}
                    onChange={(e) => setVendorId(e.target.value)}
                    placeholder="VT-…"
                    className={`w-full ${SELECT_CLS}`}
                  />
                </label>

                <label className="block space-y-1 text-sm">
                  <span className="text-[#9aa3b2]">Link to theme id</span>
                  <input
                    value={chosenThemeId}
                    onChange={(e) => setChosenThemeId(e.target.value)}
                    placeholder="TH-…"
                    className={`w-full ${SELECT_CLS}`}
                  />
                </label>

                {nearMisses.length > 0 ? (
                  <div className="space-y-1">
                    <div className="text-xs text-[#9aa3b2]">Near misses</div>
                    <ul className="max-h-36 space-y-1 overflow-auto text-sm">
                      {nearMisses.map((m) => (
                        <li key={m.theme_id}>
                          <button
                            type="button"
                            className="text-left text-[#6eb5ff] hover:underline"
                            onClick={() => {
                              setChosenThemeId(m.theme_id);
                              if (m.vendor_id) setVendorId(m.vendor_id);
                            }}
                          >
                            {m.theme_id} · {m.theme_name} ({m.score.toFixed(2)})
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                ) : null}

                <label className="block space-y-1 text-sm">
                  <span className="text-[#9aa3b2]">Note</span>
                  <textarea
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    rows={3}
                    className={`w-full ${SELECT_CLS}`}
                    placeholder="Required for every action"
                  />
                </label>

                {saveErr ? <p className="text-sm text-rose-300">{saveErr}</p> : null}

                <div className="flex flex-wrap gap-2">
                  <button
                    type="button"
                    className={BTN}
                    disabled={saving || selected.status !== "pending"}
                    onClick={() => run("edit")}
                  >
                    Edit title
                  </button>
                  <button
                    type="button"
                    className={BTN_PRIMARY}
                    disabled={saving || selected.status !== "pending"}
                    onClick={() => run("link")}
                  >
                    Link existing
                  </button>
                  <button
                    type="button"
                    className={BTN_PRIMARY}
                    disabled={saving || selected.status !== "pending"}
                    onClick={() => run("promote")}
                  >
                    Promote (create theme)
                  </button>
                  {selected.kind === "software_missing" ? (
                    <button
                      type="button"
                      className={BTN}
                      disabled={saving || selected.status !== "pending"}
                      onClick={() => run("defer_software")}
                    >
                      Defer software
                    </button>
                  ) : null}
                  <button
                    type="button"
                    className={BTN}
                    disabled={saving || selected.status !== "pending"}
                    onClick={() => run("reject")}
                  >
                    Reject
                  </button>
                </div>
                <p className={`text-xs ${t.code}`}>
                  Theme-first: Promote invents vendors.themes only. Compliance attaches software
                  and cabinet afterward.
                </p>
              </>
            ) : (
              <p className="text-sm text-[#9aa3b2]">Select a candidate.</p>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
