<script setup lang="ts">
/** Direction A of the Phase 7 Simulation Studio prototype (placeholder until the direction is built). */
import { palettes } from '@/styles/tokens'

import { useDirectionMessages, useDirectionTheme } from '../kit'
import ar from './locales/ar.json'
import en from './locales/en.json'

defineProps<{ page: 'studio' | 'system' }>()
useDirectionTheme('a', palettes)
useDirectionMessages('protoA', { ar, en })
</script>

<template>
  <div class="tw:grid tw:h-dvh tw:place-items-center tw:bg-bg tw:text-ink">{{ $t('protoA.title') }}</div>
</template>
