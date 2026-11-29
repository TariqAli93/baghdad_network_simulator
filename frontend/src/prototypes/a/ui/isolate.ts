/**
 * Left-to-right runs inside a sentence (Arabic texts worded from the backend's codes and values): quantities with their
 * unit ("41 m", "−10 dB", "3.55 GHz", "18.5 Mbit/s", "30/150/270°") and identifiers ("BS-02", "nr_3500.f3550b100",
 * "ITU-R P.676") become their own runs, so a number and its unit never split or reorder around Arabic words. The
 * frontend's counterpart of bns.i18n.isolate_quantities; formatting only, the text is never changed.
 */
const UNIT = '(?:dB\\/km|dBm|dBi|dB|GHz|MHz|kHz|Hz|Mbit\\/s|kbit\\/s|bit\\/s|mm\\/h|km|m²|m|s|%|°)'
const NUM = '[-−+]?\\d+(?:[.,]\\d+)*(?:\\s?[–:\\/-]\\s?\\d+(?:[.,]\\d+)*)*'
const ID = '[A-Za-z][A-Za-z0-9]*(?:[-_.][A-Za-z0-9]+)+'
const QTY = `${NUM}(?:\\s?${UNIT}(?![A-Za-z]))?`
// "tx_power_dbm = 95", "downtilt_deg = 8": a parameter and its value read as one run
const RUN = new RegExp(`((?:${ID}|[A-Za-z]+)\\s?=\\s?${QTY})|(${ID})|(${QTY})`, 'g')

export interface Run {
  text: string
  ltr: boolean
}

export function runs(text: string): Run[] {
  const out: Run[] = []
  let at = 0
  for (const m of text.matchAll(RUN)) {
    const i = m.index ?? 0
    if (i > at) out.push({ text: text.slice(at, i), ltr: false })
    out.push({ text: m[0], ltr: true })
    at = i + m[0].length
  }
  if (at < text.length) out.push({ text: text.slice(at), ltr: false })
  return out
}
