<script setup lang="ts">
import { watchEffect } from 'vue'
import { useI18n } from 'vue-i18n'
import { useLocale, useTheme } from 'vuetify'

import AppShell from '@/app/AppShell.vue'
import { isRtl } from '@/i18n'
import { useUiStore } from '@/stores/ui'

const ui = useUiStore()
const i18n = useI18n()
const vuetifyTheme = useTheme()
const vuetifyLocale = useLocale()

// language and theme drive the document, Vuetify and vue-i18n together
watchEffect(() => {
  i18n.locale.value = ui.lang
  vuetifyLocale.current.value = ui.lang
  document.documentElement.lang = ui.lang
  document.documentElement.dir = isRtl(ui.lang) ? 'rtl' : 'ltr'
  document.title = `${i18n.t('app.name')} — ${i18n.t('app.studio')}`
})
watchEffect(() => {
  vuetifyTheme.change(ui.theme)
  document.documentElement.dataset.theme = ui.theme
  document.documentElement.style.colorScheme = ui.theme
})
</script>

<template>
  <v-app>
    <AppShell />
  </v-app>
</template>
