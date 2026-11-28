// local fonts only (offline), Latin and Arabic subsets
import '@fontsource/ibm-plex-sans/latin-400.css'
import '@fontsource/ibm-plex-sans/latin-500.css'
import '@fontsource/ibm-plex-sans/latin-600.css'
import '@fontsource/ibm-plex-sans-arabic/arabic-400.css'
import '@fontsource/ibm-plex-sans-arabic/arabic-500.css'
import '@fontsource/ibm-plex-sans-arabic/arabic-600.css'
import '@fontsource/ibm-plex-mono/latin-400.css'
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
