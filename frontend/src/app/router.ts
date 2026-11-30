import { createRouter, createWebHistory } from 'vue-router'

import { useUiStore } from '@/stores/ui'


// Each screen is its own chunk: a screen's code (and MapLibre / ECharts) loads when it is first opened.
export const router = createRouter({
  history: createWebHistory(),
  routes: [
    // Projects is the entry point: the studio opens on the open project's Studio, otherwise on the project register
    { path: '/', redirect: () => (useUiStore().projectId ? '/studio' : '/projects') },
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
// every screen but Projects works inside a project: without an open one it shows the register (Task 04), never a
// default project or study area
export const PROJECT_FREE = new Set(['projects'])
router.beforeEach((to) => {
  if (!PROJECT_FREE.has(String(to.name ?? '')) && !useUiStore().projectId) return { name: 'projects', query: { needProject: '1' } }
  return true
})
router.afterEach(() => {
  try {
    sessionStorage.removeItem('bns-studio.chunk-reload')
  } catch {
    /* ignore */
  }
})
