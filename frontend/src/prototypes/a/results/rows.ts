/**
 * What the results bay shows, from the production results drawer (features/studio/ResultsDrawer.vue) without change:
 * the design's carriers (the shown one's evaluation and the other selected carriers' states, from /evaluate) or a
 * saved run's recorded carriers, the generations, the shown carrier's details, the classification with its
 * deviations, and the limitations. Every number is the backend's; this only selects and arranges them. Shared by the
 * bay and its folded edge strip.
 */
import { computed } from 'vue'
import { useI18n } from 'vue-i18n'

import type { NetworkSummary } from '@/api/generated/model'
import { useStudioData } from '@/features/studio/data'
import { missingFromGeneration, useDesign, type Design } from '@/features/studio/design'
import { useStudioStore } from '@/features/studio/store'
import { ghz } from '@/lib/format'
import { useUiStore } from '@/stores/ui'

export interface Row {
  id: string
  label: string
  frequency_hz: number
  bandwidth_hz: number
  color: string
  candidate: boolean
  /** a custom carrier: it shares its preset's colour, so charts draw it dashed */
  custom: boolean
  network: (NetworkSummary & { coverage_definition?: string | null; coverage_threshold?: number | null }) | null
  transmitting: string[]
  state: string
  missing?: number
}

/** `given`: the page's own design instance (the page that provides it cannot inject it) */
export function useResultRows(given?: Design) {
  const { t } = useI18n()
  const ui = useUiStore()
  const studio = useStudioStore()
  const d = useStudioData()
  const design = given ?? useDesign()
  const colors = computed(() => (d.presentation.data.value?.scenario_colors ?? {}) as Record<string, string>)
  const candidate6g = computed(() => new Set((design.validation.value?.carriers ?? []).filter((c) => c.candidate_6g).map((c) => c.carrier_id)))

  const designRows = computed<Row[]>(() => {
    const e = design.shown.value
    const others = (design.current.value?.other_carriers ?? {}) as Record<string, { state: string; summary?: NetworkSummary; missing?: number }>
    return studio.selectedCarriers.map((c) => {
      const own = e && e.carrier === c.id ? (e.summary as NetworkSummary) : (others[c.id]?.summary ?? null)
      const tr = design.traces.value?.carriers.find((x) => x.carrier_id === c.id)
      const state = e && e.carrier === c.id ? (design.current.value ? 'current' : 'stale') : (others[c.id]?.state ?? (tr && !tr.transmitting ? 'no_transmitter' : 'traces_missing'))
      return {
        id: c.id,
        label: c.label ?? c.id,
        frequency_hz: c.frequency_hz,
        bandwidth_hz: c.bandwidth_hz,
        color: colors.value[c.preset] ?? '#888',
        candidate: candidate6g.value.has(c.id),
        custom: c.custom === true,
        network: own,
        transmitting: (own?.transmitting_stations as string[] | undefined) ?? tr?.stations ?? [],
        state,
        missing: tr?.missing,
      }
    })
  })
  const runRows = computed<Row[]>(() =>
    (d.run.data.value?.carriers ?? []).filter((c) => c.network).map((c) => ({
      id: c.id,
      label: c.label ?? c.id,
      frequency_hz: c.frequency_hz,
      bandwidth_hz: c.bandwidth_hz,
      color: colors.value[c.preset ?? c.id] ?? '#888',
      candidate: c.generation === '6g' || c.status === 'candidate',
      custom: c.custom,
      network: c.network,
      transmitting: c.network?.transmitting_stations ?? c.transmitting_sites,
      state: 'current',
    })),
  )
  const rows = computed(() => (studio.view === 'run' ? runRows.value : designRows.value))
  const stateText = (r: Row) => (r.state === 'current' ? '' : r.state === 'stale' ? t('studio.results.stale') : r.state === 'no_transmitter' ? t('studio.result.noTransmitter') : t('studio.result.notSimulated', { n: r.missing ?? '?' }))
  const shownRow = computed(() => rows.value.find((r) => r.id === studio.carrier) ?? null)

  const classification = computed(() => (studio.view === 'run' ? (d.run.data.value?.classification ?? null) : (design.shown.value?.classification ?? design.validation.value?.classification ?? null)))
  const stale = computed(() => studio.view === 'design' && !design.current.value && !!design.shown.value)
  const scopeNote = computed(() => {
    if (studio.view !== 'design') return null
    const s = design.shown.value?.classification_scope as { carriers?: string[] } | undefined
    return s?.carriers?.length ? t('studio.result.scopeAll', { carriers: s.carriers.join(', ') }) : null
  })
  const source = computed(() => {
    if (studio.view === 'run') return null
    const e = design.shown.value
    if (!e) return null
    return e.source === 'cache' ? t('studio.result.cache') : t('studio.result.fromRun', { run: e.run_id ?? '' })
  })

  const carrierGenerations = computed(() =>
    studio.view === 'run'
      ? (d.run.data.value?.carriers ?? []).map((c) => ({ id: c.id, generation: c.generation ?? '' }))
      : (design.validation.value?.carriers ?? []).map((c) => ({ id: c.carrier_id, generation: c.generation })),
  )
  const generations = computed(() => {
    const list =
      studio.view === 'run'
        ? (d.run.data.value?.generations ?? []).map((g) => ({ generation: g.generation, carriers: g.carriers, coverage: g.coverage_fraction, sinr: g.sinr_db_median, rate: g.rate_p5_bps, shares: g.served_share_per_carrier ?? {}, by: 'carrier' as const }))
        : (design.shown.value?.generations ?? []).map((g) => {
            const s = g.summary as { coverage_fraction?: number; sinr_db_median?: number; rate_p5_bps?: number }
            return { generation: g.generation, carriers: g.carriers, coverage: s.coverage_fraction, sinr: s.sinr_db_median, rate: s.rate_p5_bps, shares: g.served_share_per_station ?? {}, by: 'station' as const }
          })
    return list.map((g) => ({ ...g, missing: missingFromGeneration(g.generation, g.carriers, carrierGenerations.value) }))
  })

  type Summary = NetworkSummary & { sectors?: number; served_share_per_site?: number[] | null }
  const details = computed(() => {
    const n = shownRow.value?.network as Summary | null | undefined
    if (!n) return null
    const ev = studio.view === 'design' ? design.shown.value : null
    const ids = ev?.station_ids ?? []
    const shares = (n.served_share_per_site ?? []).map((v, i) => ({ id: ids[i] ?? `#${i + 1}`, v })).filter((x) => x.v > 0)
    return {
      rxP5: n.rx_power_dbm_p5,
      noise: n.noise_dbm,
      unreached: n.unreached_fraction,
      sectors: n.sectors ?? null,
      traceSeconds: ev ? ev.trace_seconds : null,
      runTraceSeconds: studio.view === 'run' ? ((d.run.data.value?.timing as { trace_wall_seconds?: number } | null)?.trace_wall_seconds ?? null) : null,
      shares: ev ? shares : [],
      others: (n.other_carriers ?? []) as { carrier: string; overlap: number; stations: string[] }[],
    }
  })
  const carrierName = (id: string) => {
    const c = d.carriers.value.find((x) => x.id === id)
    return c ? `${ghz(c.frequency_hz)} GHz / ${(c.bandwidth_hz / 1e6).toFixed(0)} MHz` : id
  }
  const deviations = computed(() => {
    if (studio.view === 'design') {
      const texts = (design.shown.value?.deviation_texts ?? design.validation.value?.deviation_texts ?? []) as { text: string; ar: string; en: string }[]
      return texts.map((x) => ({ text: ui.lang === 'ar' ? x.ar : x.en, recorded: false }))
    }
    return (classification.value?.deviations ?? []).map((x) => ({ text: x, recorded: true }))
  })
  const limitations = computed(() => (studio.view === 'design' ? (design.validation.value?.limitations ?? []).map((l) => (ui.lang === 'ar' ? l.ar : l.en)) : []))

  return { rows, shownRow, stateText, classification, stale, scopeNote, source, generations, details, carrierName, deviations, limitations }
}
