export interface SymbolEntry {
  c: string // コード（日本株は4文字、米国株はティッカー）
  n: string // 名前
  y?: string // 読み・別名（カタカナ）
  i?: string // 業種
}

const SMALL_KANA: Record<string, string> = { ァ: 'ア', ィ: 'イ', ゥ: 'ウ', ェ: 'エ', ォ: 'オ', ッ: 'ツ', ャ: 'ヤ', ュ: 'ユ', ョ: 'ヨ', ヮ: 'ワ', ヵ: 'カ', ヶ: 'ケ' }

/** 検索用に正規化: 全角半角・ひらがな→カタカナ・小書き→大書き・英字小文字、空白と「・」を除く
 *  （EDINET のヨミは「キヤツシユ」のように小書き文字を大きく書く会社があるため、両方を大書きにそろえる） */
export function normalize(s: string): string {
  return (s ?? '')
    .normalize('NFKC')
    .replace(/[\u3041-\u3096]/g, (ch) => String.fromCharCode(ch.charCodeAt(0) + 0x60))
    .replace(/[ァィゥェォッャュョヮヵヶ]/g, (ch) => SMALL_KANA[ch])
    .toLowerCase()
    .replace(/[\s・･\-‐]/g, '')
}

const prepared = new WeakMap<SymbolEntry[], { e: SymbolEntry; c: string; keys: string[] }[]>()

function prep(list: SymbolEntry[]) {
  let p = prepared.get(list)
  if (!p) {
    p = list.map((e) => ({ e, c: e.c.toLowerCase(), keys: [normalize(e.n), ...(e.y ? e.y.split(/\s+/).map(normalize) : [])].filter(Boolean) }))
    prepared.set(list, p)
  }
  return p
}

/** コード完全一致 > コード前方一致 > 名前・読み前方一致 > 部分一致。同じ順位は一覧の並び順（大きい会社から）。 */
export function searchSymbols(list: SymbolEntry[], query: string, limit = 10): SymbolEntry[] {
  const q = normalize(query)
  if (!q) return []
  const hits: { rank: number; pos: number; e: SymbolEntry }[] = []
  for (const [pos, x] of prep(list).entries()) {
    let rank = -1
    if (x.c === q) rank = 0
    else if (x.c.startsWith(q)) rank = 1
    else if (x.keys.some((k) => k.startsWith(q))) rank = 2
    else if (x.keys.some((k) => k.includes(q))) rank = 3
    if (rank >= 0) hits.push({ rank, pos, e: x.e })
  }
  hits.sort((a, b) => a.rank - b.rank || a.pos - b.pos)
  return hits.slice(0, limit).map((h) => h.e)
}
