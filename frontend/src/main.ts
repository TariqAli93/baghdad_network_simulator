// Atlas uses the operating system's UI fonts (Segoe UI Variable and Segoe UI's Arabic on Windows; tokens.ts `fonts`):
// nothing is downloaded, so the studio stays offline and starts without font files. The @fontsource packages are no
// longer imported (Phase 7 gate B); whether they leave package.json is decided once the screens are rebuilt.
import '@/styles/main.css'

import { VueQueryPlugin } from '@tanstack/vue-query'
import { createPinia } from 'pinia'
import { createApp } from 'vue'

import App from '@/App.vue'
import { router } from '@/app/router'
import { i18n } from '@/i18n'
import { queryClient } from '@/plugins/query'
import { vuetify } from '@/plugins/vuetify'

createApp(App).use(createPinia()).use(router).use(i18n).use(vuetify).use(VueQueryPlugin, { queryClient }).mount('#app')
