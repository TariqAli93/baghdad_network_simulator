/** An area's datasets: `variants` lists the variants whose scene is built on this computer (scene.xml present). */
interface AreaVariants {
  primary_variant?: string | null
  variants: string[]
}

/** The area's default dataset, only once its scene is built; '' otherwise (the screens show their empty state). */
export function builtPrimary(area: AreaVariants | null | undefined): string {
  return area?.primary_variant && area.variants.includes(area.primary_variant) ? area.primary_variant : ''
}

/** The dataset has a built scene in this area, so its buildings can be drawn. */
export function hasScene(area: Pick<AreaVariants, 'variants'> | null | undefined, variant: string): boolean {
  return !!area && !!variant && area.variants.includes(variant)
}
