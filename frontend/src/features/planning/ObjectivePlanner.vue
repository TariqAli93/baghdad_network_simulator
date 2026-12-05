<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { useQueryClient } from "@tanstack/vue-query";
import {
  getListExperimentsQueryKey,
  saveExperimentAs,
} from "@/api/generated/experiments/experiments";
import { useProjectExperiments } from "@/features/projects/scope";
import { useI18n } from "vue-i18n";
import { request } from "@/api/http";
import {
  plannerFailure,
  plannerMissing,
  type PlannerFailure,
} from "@/features/planning/plan";
import { useDesign } from "@/features/studio/design";
import { useStudioLayout, type StageId } from "@/features/studio/stages";
import {
  clone,
  signature,
  useStudioStore,
  type StationRecord,
} from "@/features/studio/store";
import { useUiStore } from "@/stores/ui";

interface Metrics {
  coverage: number;
  sinr_p5_db: number | null;
  rate_median_bps: number;
  outdoor_cells: number;
}
interface Proposal {
  locked_ids: string[];
  selected: string[];
  stations: StationRecord[];
  estimated: Metrics;
  full: Metrics;
  violations: string[];
}
interface Answer {
  proposals: Proposal[];
  evaluations: number;
  full_evaluations: number;
  excluded: { station: string; reasons: string[] }[];
  constraints_note: string;
}
const { t, te } = useI18n();
const design = useDesign();
const layout = useStudioLayout();
const studio = useStudioStore();
const ui = useUiStore();
const qc = useQueryClient();
const experiments = useProjectExperiments();
const locked = ref<string[]>([]);
const staged = ref<StationRecord[]>([]);
const stagedPositions = ref<{ id: string; lon: number; lat: number }[]>([]);
const alternativeName = ref("");
const compareIds = ref<string[]>([]);
const comparison = ref<{
  comparable: boolean;
  plans: {
    id: string;
    name: string;
    stations: number;
    differences: string[];
    violations: string[] | null;
    metrics: Metrics | null;
    unavailable?: string;
  }[];
} | null>(null);
const preview = ref<Proposal | null>(null);
const savedSettings = ref<Record<string, unknown> | null>(null);
let generation = 0;
const opened = ref(false);
const objective = ref("coverage");
const minSites = ref(1);
const maxSites = ref(12);
const spacing = ref<number | null>(null);
const target = ref<number | null>(null);
const power = ref<number | null>(null);
const budget = ref(150);
const seed = ref(42);
const suitable = ref(true);
const limit = ref(24);
const carrierIds = ref<string[]>([]);
const weights = ref([1, 1, 1]);
const result = ref<Answer | null>(null);
const resultKey = ref("");
const busy = ref(false);
const error = ref("");
/** why the last search or preparation failed, in words (plan.ts plannerFailure) */
const failure = ref<PlannerFailure | null>(null);
const notice = ref("");
const active = ref<{ project: string; token: string } | null>(null);
const key = computed(() =>
  studio.config ? signature(studio.config) + ":" + ui.projectId : "",
);
/** the settings a search needs that are not set yet, said before the search (plan.ts plannerMissing) */
const missing = computed(() =>
  plannerMissing({
    project: !!ui.projectId,
    design: !!studio.config,
    spacing: spacing.value,
    target: target.value,
    minSites: minSites.value,
    maxSites: maxSites.value,
  }),
);
const valid = computed(() => !missing.value.length);
/** traces the design still needs: planning works from simulated results only */
const tracesMissing = computed(() => design.traces.value?.all?.missing ?? null);
/** the list separator of the interface language */
const sep = computed(() => (ui.lang === "ar" ? "، " : ", "));
/** a station's exclusion reason in words (the code itself when the text is unknown) */
const reasonText = (r: string) =>
  te(`studio.objective.reason.${r}`) ? t(`studio.objective.reason.${r}`) : r;
const violationText = (v: string) =>
  te(`studio.objective.violation.${v}`) ? t(`studio.objective.violation.${v}`) : v;
/** what to change for each reason that excluded a station */
const fixes = (rows: { reasons: string[] }[]) =>
  [...new Set(rows.flatMap((r) => r.reasons))].filter((r) =>
    te(`studio.objective.fix.${r}`),
  );
/** close the planner and open the stage where the problem is fixed */
function goTo(stage: StageId): void {
  opened.value = false;
  layout.stage = stage;
  layout.stageOpen = true;
}
function discard(): void {
  generation++;
  result.value = null;
  resultKey.value = "";
  preview.value = null;
  staged.value = [];
  stagedPositions.value = [];
  studio.planPreview = [];
}
watch(key, () => {
  discard();
  locked.value = [];
  comparison.value = null;
  compareIds.value = [];
  void cancel();
});
watch(opened, (v) => {
  if (!v) discard();
});
watch(opened, (v) => {
  if (v) carrierIds.value = studio.carrier ? [studio.carrier] : [];
});
async function prepare(): Promise<void> {
  const cfg = studio.config;
  const project = ui.projectId;
  const before = key.value;
  const attempt = ++generation;
  if (!cfg || !project || !carrierIds.value.length || busy.value) return;
  busy.value = true;
  error.value = "";
  failure.value = null;
  notice.value = "";
  try {
    const r = await request<{
      stations: StationRecord[];
      positions: { id: string; lon: number; lat: number }[];
    }>({
      url: "/api/v1/planning/objectives/candidates",
      method: "POST",
      data: {
        project_id: project,
        config: clone(cfg),
        carrier_ids: carrierIds.value,
        limit: limit.value,
        seed: seed.value,
      },
    });
    if (key.value !== before || attempt !== generation) return;
    result.value = null;
    preview.value = null;
    staged.value = r.stations;
    stagedPositions.value = r.positions;
    studio.planPreview = r.positions.map((x) => ({
      ...x,
      kind: "candidate" as const,
    }));
    notice.value = t("studio.hybrid.staged", { n: r.stations.length });
  } catch (e) {
    failure.value = plannerFailure(e);
  } finally {
    busy.value = false;
  }
}
async function run(): Promise<void> {
  const cfg = studio.config;
  const project = ui.projectId;
  const before = key.value;
  const attempt = ++generation;
  if (!cfg || !project || !valid.value || busy.value) return;
  busy.value = true;
  error.value = "";
  failure.value = null;
  result.value = null;
  preview.value = null;
  const token = globalThis.crypto.randomUUID();
  active.value = { project, token };
  const settings = {
    objective: objective.value,
    min_sites: minSites.value,
    max_sites: maxSites.value,
    spacing: spacing.value,
    target: target.value,
    max_power_dbm:
      power.value === null || String(power.value) === "" ? null : power.value,
    suitable_roofs: suitable.value,
    budget: budget.value,
    seed: seed.value,
    weights: [...weights.value],
    locked_ids: [...locked.value],
  };
  try {
    const out = await request<Answer>({
      url: "/api/v1/planning/objectives/search",
      method: "POST",
      data: {
        project_id: project,
        token,
        config: {
          ...clone(cfg),
          stations: [...clone(cfg.stations), ...clone(staged.value)],
        },
        ...settings,
      },
    });
    if (before !== key.value || attempt !== generation) return;
    result.value = out;
    resultKey.value = before;
    savedSettings.value = settings;
  } catch (e) {
    if (before === key.value) failure.value = plannerFailure(e);
  } finally {
    busy.value = false;
    active.value = null;
  }
}
async function cancel(): Promise<void> {
  const job = active.value;
  if (!job) return;
  generation++;
  result.value = null;
  preview.value = null;
  studio.planPreview = [];
  try {
    await request({
      url: "/api/v1/planning/objectives/cancel",
      method: "POST",
      params: { project_id: job.project, token: job.token },
    });
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  }
}
onBeforeUnmount(() => {
  discard();
  void cancel();
});
function showProposal(p: Proposal): void {
  if (key.value !== resultKey.value) return;
  preview.value = p;
  studio.planPreview = p.stations
    .filter((s) => s.enabled)
    .flatMap((s) => {
      const pos = stagedPositions.value.find((x) => x.id === s.station_id);
      const ll = studio.position(s);
      return pos
        ? [{ ...pos, kind: "candidate" as const }]
        : ll
          ? [
              {
                lon: ll[0],
                lat: ll[1],
                id: s.station_id,
                kind: "candidate" as const,
              },
            ]
          : [];
    });
}
function proposalConfig(p: Proposal) {
  const cfg = clone(studio.config!);
  cfg.stations = clone(p.stations);
  cfg.origin = {
    ...cfg.origin,
    objective_planning: {
      ...savedSettings.value,
      heuristic: true,
      source: "cached full grid",
    },
  };
  return cfg;
}
function apply(p: Proposal): void {
  if (
    key.value !== resultKey.value ||
    p.violations.length ||
    preview.value !== p ||
    busy.value
  )
    return;
  const cfg = proposalConfig(p);
  studio.edit((d) => {
    d.stations = cfg.stations;
    d.origin = cfg.origin;
  });
  discard();
  opened.value = false;
}
async function saveAlternative(p?: Proposal): Promise<void> {
  const cfg = studio.config;
  const project = ui.projectId;
  if (
    !cfg ||
    !project ||
    !alternativeName.value.trim() ||
    busy.value ||
    (p && (key.value !== resultKey.value || p.violations.length))
  )
    return;
  const copy = p
    ? proposalConfig(p)
    : {
        ...clone(cfg),
        stations: [...clone(cfg.stations), ...clone(staged.value)],
      };
  busy.value = true;
  error.value = "";
  try {
    await saveExperimentAs(cfg.experiment_id, {
      name: alternativeName.value.trim(),
      project_id: project,
      config: copy as never,
    });
    await qc.invalidateQueries({ queryKey: getListExperimentsQueryKey() });
    notice.value = t("studio.hybrid.saved");
    alternativeName.value = "";
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}
async function comparePlans(): Promise<void> {
  if (!ui.projectId || compareIds.value.length < 2 || busy.value) return;
  const before = key.value;
  const attempt = ++generation;
  busy.value = true;
  error.value = "";
  comparison.value = null;
  try {
    const out = await request<NonNullable<typeof comparison.value>>({
      url: "/api/v1/planning/compare-alternatives",
      method: "POST",
      data: {
        project_id: ui.projectId,
        experiment_ids: compareIds.value,
        constraints: valid.value
          ? {
              min_sites: minSites.value,
              max_sites: maxSites.value,
              spacing: spacing.value,
              target: target.value,
              suitable_roofs: suitable.value,
              max_power_dbm:
                power.value === null || String(power.value) === ""
                  ? null
                  : power.value,
            }
          : null,
      },
    });
    if (key.value === before && attempt === generation) comparison.value = out;
  } catch (e) {
    error.value = e instanceof Error ? e.message : String(e);
  } finally {
    busy.value = false;
  }
}
const percent = (v: number) => (v * 100).toFixed(1) + "%";
</script>

<template>
  <section class="at-sec">
    <h3 class="at-sec__title">{{ t("studio.objective.title") }}</h3>
    <p class="at-note">{{ t("studio.objective.sheetNote") }}</p>
    <p
      v-if="tracesMissing"
      class="at-note at-note--warn"
      data-testid="objective-needs-traces"
    >
      {{ t("studio.objective.needsTraces", { n: tracesMissing }) }}
      <button
        type="button"
        class="at-link"
        data-testid="objective-go-simulate"
        @click="goTo('simulate')"
      >
        {{ t("studio.objective.goSimulate") }}
      </button>
    </p>
    <button
      type="button"
      class="at-btn at-btn--secondary at-btn--sm"
      data-testid="objective-open"
      @click="opened = true"
    >
      {{ t("studio.objective.open") }}
    </button>
    <v-dialog v-model="opened" max-width="680" :persistent="busy">
      <div class="at-dialog objective">
        <h2>{{ t("studio.objective.title") }}</h2>
        <p class="at-note">{{ t("studio.objective.note") }}</p>
        <details>
          <summary>{{ t("studio.hybrid.lock") }}</summary>
          <p class="at-note">{{ t("studio.hybrid.lockNote") }}</p>
          <label
            v-for="s in studio.stations.filter((x) => x.enabled)"
            :key="s.station_id"
            ><span
              ><input
                v-model="locked"
                type="checkbox"
                :value="s.station_id"
                :disabled="busy"
              />
              {{ s.station_id }}</span
            ></label
          >
        </details>
        <details>
          <summary>{{ t("studio.objective.candidates") }}</summary>
          <label
            >{{ t("studio.objective.limit")
            }}<input v-model.number="limit" type="number" min="1" max="128"
          /></label>
          <label v-for="c in studio.selectedCarriers" :key="c.id"
            ><span
              ><input v-model="carrierIds" type="checkbox" :value="c.id" />
              {{ c.label ?? c.id }}</span
            ></label
          >
          <button
            class="at-btn at-btn--secondary"
            :disabled="busy || !carrierIds.length"
            @click="prepare"
          >
            {{ t("studio.objective.prepare") }}
          </button>
          <p v-if="notice" role="status">{{ notice }}</p>
          <p v-if="staged.length">
            {{
              staged.map((s) => s.station_id + " · " + s.building_id).join(", ")
            }}
          </p>
        </details>
        <label
          >{{ t("studio.hybrid.alternativeName")
          }}<input v-model="alternativeName" :disabled="busy"
        /></label>
        <button
          class="at-btn at-btn--secondary"
          :disabled="busy || !alternativeName.trim() || !studio.config"
          @click="saveAlternative()"
        >
          {{ t("studio.hybrid.saveCandidate") }}
        </button>
        <fieldset :disabled="busy">
          <label
            >{{ t("studio.objective.goal")
            }}<select v-model="objective">
              <option
                v-for="o in [
                  'coverage',
                  'sinr',
                  'rate',
                  'min_sites',
                  'balanced',
                ]"
                :key="o"
                :value="o"
              >
                {{ t("studio.objective." + o) }}
              </option>
            </select></label
          >
          <div class="obj-grid">
            <label
              >{{ t("studio.objective.min")
              }}<input
                v-model.number="minSites"
                type="number"
                min="1"
                max="128"
            /></label>
            <label
              >{{ t("studio.objective.max")
              }}<input
                v-model.number="maxSites"
                type="number"
                min="1"
                max="128"
            /></label>
            <label
              >{{ t("studio.objective.spacing") }} (m)<input
                v-model.number="spacing"
                type="number"
                min="0"
            /></label>
            <label
              >{{ t("studio.objective.target") }} (0–1)<input
                v-model.number="target"
                type="number"
                min="0.01"
                max="1"
                step="0.01"
            /></label>
            <label
              >{{ t("studio.objective.power") }} (dBm)<input
                v-model.number="power"
                type="number"
            /></label>
            <label
              >{{ t("studio.objective.budget")
              }}<input v-model.number="budget" type="number" min="1" max="2000"
            /></label>
            <label
              >{{ t("studio.objective.seed")
              }}<input v-model.number="seed" type="number" min="0"
            /></label>
          </div>
          <label
            ><span
              ><input v-model="suitable" type="checkbox" />
              {{ t("studio.objective.roofs") }}</span
            ></label
          >
          <div v-if="objective === 'balanced'" class="obj-grid">
            <label
              v-for="(label, i) in ['coverage', 'rate', 'min_sites']"
              :key="label"
              >{{ t("studio.objective." + label)
              }}<input
                v-model.number="weights[i]"
                type="number"
                min="0"
                step="0.1"
            /></label>
          </div>
        </fieldset>
        <div class="obj-actions">
          <button
            class="at-btn at-btn--primary"
            :disabled="!valid || busy"
            @click="run"
          >
            {{ t("studio.objective.search") }}
          </button>
          <button
            v-if="busy && active"
            class="at-btn at-btn--secondary"
            @click="cancel"
          >
            {{ t("studio.objective.cancel") }}
          </button>
          <button
            class="at-btn at-btn--quiet"
            :disabled="busy"
            @click="opened = false"
          >
            {{ t("common.cancel") }}
          </button>
        </div>
        <p
          v-if="missing.length && !busy"
          class="at-note at-note--warn"
          data-testid="objective-missing"
        >
          {{ t("studio.objective.needLabel") }}
          {{ missing.map((m) => t("studio.objective.need." + m)).join(sep) }}
        </p>
        <p v-if="busy" role="status">{{ t("studio.objective.running") }}</p>
        <p v-if="error" role="alert" class="at-note at-note--bad">
          {{ error }}
        </p>
        <div
          v-if="failure"
          role="alert"
          class="at-callout at-callout--warn objective__failure"
          data-testid="objective-failure"
          :data-key="failure.key"
        >
          <p>{{ t("studio.objective.fail." + failure.key, failure.values) }}</p>
          <p v-if="failure.detail" dir="auto">{{ failure.detail }}</p>
          <ul v-if="failure.excluded.length">
            <li v-for="e in failure.excluded" :key="e.station">
              <bdi dir="ltr">{{ e.station }}</bdi>:
              {{ e.reasons.map(reasonText).join(sep) }}
            </li>
          </ul>
          <p v-for="f in fixes(failure.excluded)" :key="f">
            {{ t("studio.objective.fix." + f) }}
          </p>
          <button
            v-if="failure.action"
            type="button"
            class="at-btn at-btn--secondary at-btn--sm"
            data-testid="objective-failure-go"
            @click="goTo(failure.action)"
          >
            {{
              t(
                failure.action === "simulate"
                  ? "studio.objective.goSimulate"
                  : "studio.objective.goStations",
              )
            }}
          </button>
        </div>
        <template v-if="result">
          <p>
            {{
              t("studio.objective.evaluations", {
                n: result.evaluations,
                full: result.full_evaluations,
              })
            }}
          </p>
          <p v-if="!result.proposals.length">
            {{ t("studio.objective.none") }}
          </p>
          <p v-for="e in result.excluded" :key="e.station">
            <bdi dir="ltr">{{ e.station }}</bdi>:
            {{ e.reasons.map(reasonText).join(sep) }}
          </p>
          <article
            v-for="(p, i) in result.proposals"
            :key="i"
            class="obj-result"
          >
            <strong>{{ p.selected.join(", ") }}</strong>
            <table>
              <thead>
                <tr>
                  <th></th>
                  <th>{{ t("studio.objective.estimate") }}</th>
                  <th>{{ t("studio.objective.full") }}</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>{{ t("studio.objective.coverage") }}</td>
                  <td>{{ percent(p.estimated.coverage) }}</td>
                  <td>{{ percent(p.full.coverage) }}</td>
                </tr>
                <tr>
                  <td>SINR P5 (dB)</td>
                  <td>{{ p.estimated.sinr_p5_db?.toFixed(1) ?? "—" }}</td>
                  <td>{{ p.full.sinr_p5_db?.toFixed(1) ?? "—" }}</td>
                </tr>
                <tr>
                  <td>{{ t("studio.objective.rate") }} (Mbps)</td>
                  <td>{{ (p.estimated.rate_median_bps / 1e6).toFixed(2) }}</td>
                  <td>{{ (p.full.rate_median_bps / 1e6).toFixed(2) }}</td>
                </tr>
              </tbody>
            </table>
            <p v-if="p.violations.length" role="alert">
              {{ t("studio.objective.violationLabel") }}
              {{ p.violations.map(violationText).join(sep) }}
            </p>
            <button
              class="at-btn at-btn--secondary"
              :disabled="busy || key !== resultKey"
              @click="showProposal(p)"
            >
              {{ t("studio.hybrid.preview") }}
            </button>
            <template v-if="preview === p">
              <p>
                {{ t("studio.hybrid.lock") }}:
                {{ p.locked_ids.join(", ") || "—" }}
              </p>
              <p>
                {{ t("studio.hybrid.added") }}:
                {{
                  p.stations
                    .filter(
                      (s) =>
                        s.enabled &&
                        !studio.stations.some(
                          (x) => x.station_id === s.station_id,
                        ),
                    )
                    .map((s) => s.station_id)
                    .join(", ") || "—"
                }}
              </p>
              <p>
                {{ t("studio.hybrid.disabled") }}:
                {{
                  studio.stations
                    .filter(
                      (s) => s.enabled && !p.selected.includes(s.station_id),
                    )
                    .map((s) => s.station_id)
                    .join(", ") || "—"
                }}
              </p>
              <button
                class="at-btn at-btn--primary"
                :disabled="busy || !!p.violations.length || key !== resultKey"
                @click="apply(p)"
              >
                {{ t("studio.objective.apply") }}
              </button>
              <button
                class="at-btn at-btn--secondary"
                :disabled="
                  busy || !!p.violations.length || !alternativeName.trim()
                "
                @click="saveAlternative(p)"
              >
                {{ t("studio.hybrid.save") }}
              </button>
              <button
                class="at-btn at-btn--quiet"
                :disabled="busy"
                @click="discard"
              >
                {{ t("studio.hybrid.reject") }}
              </button>
            </template>
          </article>
        </template>
        <details>
          <summary>{{ t("studio.hybrid.compare") }}</summary>
          <p class="at-note">{{ t("studio.hybrid.compareNote") }}</p>
          <label
            v-for="e in experiments.data.value ?? []"
            :key="e.experiment_id"
            ><span
              ><input
                v-model="compareIds"
                type="checkbox"
                :value="e.experiment_id"
                :disabled="busy"
              />
              {{ e.name }} · {{ e.area }} / {{ e.variant }}</span
            ></label
          >
          <button
            class="at-btn at-btn--secondary"
            :disabled="busy || compareIds.length < 2 || compareIds.length > 5"
            @click="comparePlans"
          >
            {{ t("studio.hybrid.compare") }}
          </button>
          <template v-if="comparison">
            <p v-if="!comparison.comparable" role="alert">
              {{ t("studio.hybrid.incompatible") }}
            </p>
            <article
              v-for="row in comparison.plans"
              :key="row.id"
              class="obj-result"
            >
              <strong>{{ row.name }} · {{ row.stations }}</strong>
              <p v-if="row.differences.length">
                {{ row.differences.join(", ") }}
              </p>
              <p v-if="row.unavailable">{{ row.unavailable }}</p>
              <p v-if="row.metrics">
                {{ percent(row.metrics.coverage) }} · SINR P5
                {{ row.metrics.sinr_p5_db?.toFixed(1) ?? "—" }} dB ·
                {{ (row.metrics.rate_median_bps / 1e6).toFixed(2) }} Mbps
              </p>
              <p>
                {{ t("studio.hybrid.constraints") }}:
                {{
                  row.violations === null
                    ? "—"
                    : row.violations.join(", ") || "✓"
                }}
              </p>
            </article>
          </template>
        </details>
      </div>
    </v-dialog>
  </section>
</template>
<style scoped>
.objective__failure {
  display: grid;
  gap: 6px;
}
.objective__failure p,
.objective__failure ul {
  margin: 0;
}
.objective__failure ul {
  padding-inline-start: 18px;
}
.objective {
  display: grid;
  gap: 12px;
  max-height: 86vh;
  overflow: auto;
}
.objective label {
  display: grid;
  gap: 4px;
  padding-block: 4px;
}
.objective input:not([type="checkbox"]),
.objective select {
  width: 100%;
  border: 1px solid rgb(var(--v-theme-border));
  padding: 6px;
  border-radius: 6px;
  color: inherit;
}
.obj-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}
.obj-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.obj-result {
  display: grid;
  gap: 8px;
  padding: 10px;
  border: 1px solid rgb(var(--v-theme-border));
  border-radius: 6px;
}
.obj-result td,
.obj-result th {
  padding: 4px;
  text-align: start;
}
</style>
