/**
 * Lucide is the only icon family. Vuetify's internal icons ($close, $dropdown, $sortAsc, ...) are aliased to
 * Lucide components, and string icons (`<v-icon icon="radio-tower">`) resolve through the registry below, so
 * only the icons listed here are bundled.
 */
import {
  ArrowDown,
  ArrowLeft,
  ArrowRight,
  ArrowUp,
  Box,
  Calendar,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  ChevronsLeft,
  ChevronsRight,
  ChevronsUpDown,
  Circle,
  CircleAlert,
  CircleCheck,
  CircleDot,
  CircleX,
  Clock,
  Command,
  CornerDownLeft,
  Delete,
  Info,
  LoaderCircle,
  Maximize,
  Menu,
  Minimize,
  Minus,
  Paperclip,
  Pause,
  Pencil,
  Pipette,
  Play,
  Plus,
  Search,
  Square,
  SquareCheck,
  SquareMinus,
  Star,
  StarHalf,
  TriangleAlert,
  Upload,
  X,
} from '@lucide/vue'
import { defineComponent, h, type Component } from 'vue'
import type { IconAliases, IconSet } from 'vuetify'

export const aliases: IconAliases = {
  collapse: ChevronUp,
  complete: Check,
  cancel: CircleX,
  close: X,
  delete: CircleX,
  clear: CircleX,
  success: CircleCheck,
  info: Info,
  warning: TriangleAlert,
  error: CircleAlert,
  prev: ChevronLeft,
  next: ChevronRight,
  checkboxOn: SquareCheck,
  checkboxOff: Square,
  checkboxIndeterminate: SquareMinus,
  delimiter: Circle,
  sortAsc: ArrowUp,
  sortDesc: ArrowDown,
  expand: ChevronDown,
  menu: Menu,
  subgroup: ChevronDown,
  dropdown: ChevronDown,
  radioOn: CircleDot,
  radioOff: Circle,
  edit: Pencil,
  ratingEmpty: Star,
  ratingFull: Star,
  ratingHalf: StarHalf,
  loading: LoaderCircle,
  first: ChevronsLeft,
  last: ChevronsRight,
  unfold: ChevronsUpDown,
  file: Paperclip,
  plus: Plus,
  minus: Minus,
  calendar: Calendar,
  clock: Clock,
  treeviewCollapse: ChevronDown,
  treeviewExpand: ChevronRight,
  tableGroupCollapse: ChevronDown,
  tableGroupExpand: ChevronRight,
  eyeDropper: Pipette,
  upload: Upload,
  color: Pipette,
  command: Command,
  ctrl: ChevronUp,
  space: Minus,
  shift: ArrowUp,
  alt: Command,
  enter: CornerDownLeft,
  arrowup: ArrowUp,
  arrowdown: ArrowDown,
  arrowleft: ArrowLeft,
  arrowright: ArrowRight,
  backspace: Delete,
  play: Play,
  pause: Pause,
  fullscreen: Maximize,
  fullscreenExit: Minimize,
  volumeHigh: Box,
  volumeMedium: Box,
  volumeLow: Box,
  volumeOff: Box,
  search: Search,
}

const registry: Record<string, Component> = { search: Search, close: X, info: Info, check: Check }

/** String icon names (kebab-case) for the few places that pass names; components are preferred. */
export function registerIcons(icons: Record<string, Component>): void {
  Object.assign(registry, icons)
}

const LucideByName = defineComponent({
  name: 'LucideByName',
  props: { icon: { type: [String, Object, Function], required: true }, tag: { type: String, default: 'i' } },
  setup(props) {
    return () => {
      const icon = typeof props.icon === 'string' ? registry[props.icon] : (props.icon as Component)
      return h(props.tag, { class: 'v-icon__svg' }, icon ? [h(icon, { size: '100%', strokeWidth: 1.75 })] : [])
    }
  },
})

export const lucide: IconSet = { component: LucideByName as unknown as IconSet['component'] }
