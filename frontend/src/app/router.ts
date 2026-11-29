import { createRouter, createWebHistory } from 'vue-router'

import { useUiStore } from '@/stores/ui'

declare module 'vue-router' {
  interface RouteMeta {
    /** rendered without the studio shell, with its own Vuetify theme (the Phase 7 prototypes) */
    bare?: boolean
  }
}

// Each screen is its own chunk: a screen's code (and MapLibre / ECharts) loads when it is first opened.
export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: () => (useUiStore().activeProject ? '/studio' : '/projects') },
    { path: '/projects', name: 'projects', component: () => import('@/features/projects/ProjectsPage.vue') },
    { path: '/study-area', name: 'studyArea', component: () => import('@/features/study-area/StudyAreaPage.vue') },
    { path: '/studio', name: 'studio', component: () => import('@/features/studio/StudioPage.vue') },
    { path: '/planning', name: 'planning', component: () => import('@/features/planning/PlanningPage.vue') },
    {
      path: '/analysis/:tab(comparison|validation)?',
      name: 'analysis',
      component: () => import('@/features/analysis/AnalysisPage.vue'),
    },
    { path: '/roadmap', name: 'roadmap', component: () => import('@/features/roadmap/RoadmapPage.vue') },
    { path: '/reports', name: 'reports', component: () => import('@/features/reports/ReportsPage.vue') },
    // Phase 7: the approved Atlas direction's Studio prototype (gate A), outside the production shell, kept as the
    // reference while gate B builds Atlas into the production screens (src/prototypes/kit.ts)
    {
      path: '/prototype/:direction(b)/:page(studio|system)?',
      name: 'prototype',
      meta: { bare: true },
      component: () => import('@/prototypes/PrototypeHost.vue'),
    },
    { path: '/:rest(.*)*', redirect: '/' },
  ],
})

// A screen's chunk can disappear when the application is rebuilt while a tab is open (or when the development
// server re-optimises dependencies): reload that route once instead of leaving a blank screen.
router.onError((error, to) => {
  const stale = /dynamically imported module|Importing a module script failed|error loading dynamically imported module/i
  if (!stale.test(String(error))) return
  try {
    if (sessionStorage.getItem('bns-studio.chunk-reload') === to.fullPath) return
    sessionStorage.setItem('bns-studio.chunk-reload', to.fullPath)
  } catch {
    /* storage unavailable: reload anyway */
  }
  window.location.assign(to.fullPath)
})
router.afterEach(() => {
  try {
    sessionStorage.removeItem('bns-studio.chunk-reload')
  } catch {
    /* ignore */
  }
})
