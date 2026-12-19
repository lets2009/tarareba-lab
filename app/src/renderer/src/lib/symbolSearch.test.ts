import { normalize, searchSymbols, type SymbolEntry } from './symbolSearch'

const JP: SymbolEntry[] = [
  { c: '7203', n: 'トヨタ自動車', y: 'トヨタジドウシャ', i: '輸送用機器' },
  { c: '8015', n: '豊田通商', y: 'トヨタツウショウ', i: '卸売業' },
  { c: '7201', n: '日産自動車', y: 'ニッサンジドウシャ', i: '輸送用機器' },
  { c: '409A', n: 'オリオンビール', y: 'オリオンビール', i: '食料品' },
  { c: '1720', n: '東急建設', y: 'トウキュウケンセツ', i: '建設業' }
]

it('normalizes hiragana, half-width kana and case', () => {
  expect(normalize('とよた')).toBe('トヨタ')
  expect(normalize('ﾄﾖﾀ')).toBe('トヨタ')
  expect(normalize(' Ａｐｐｌｅ ')).toBe('apple')
})

it('finds by kanji, hiragana, katakana and half-width', () => {
  for (const q of ['トヨタ', 'とよた', 'ﾄﾖﾀ', 'トヨタ自動']) expect(searchSymbols(JP, q)[0].c).toBe('7203')
  expect(searchSymbols(JP, '豊田').map((x) => x.c)).toEqual(['8015'])
})

it('name prefix beats partial match', () => {
  expect(searchSymbols(JP, 'トウキュウ').map((x) => x.c)).toEqual(['1720'])
  expect(searchSymbols([...JP, { c: '9999', n: 'ABCトウキュウ' }], 'トウキュウ').map((x) => x.c)).toEqual(['1720', '9999'])
})

it('code exact beats code prefix beats name match', () => {
  expect(searchSymbols(JP, '7203')[0].c).toBe('7203')
  // コード前方一致も一覧の並び順（大きい会社から）
  expect(searchSymbols(JP, '72').map((x) => x.c)).toEqual(['7203', '7201'])
  expect(searchSymbols([{ c: 'NVA', n: 'Nova' }, { c: 'NVDA', n: 'NVIDIA' }].reverse(), 'nv')[0].c).toBe('NVDA')
  expect(searchSymbols(JP, '409a')[0].c).toBe('409A')
})

it('name matches keep list order (list is sorted by company size)', () => {
  expect(searchSymbols(JP, 'ジドウシャ').map((x) => x.c)).toEqual(['7203', '7201'])
  expect(searchSymbols(JP, 'トヨタ').map((x) => x.c)).toEqual(['7203', '8015'])
})

it('empty query gives nothing, limit applies', () => {
  expect(searchSymbols(JP, '  ')).toEqual([])
  expect(searchSymbols(JP, 'ト', 1)).toHaveLength(1)
})

it('bundled yomi has no 株式会社 left at either end (so name-prefix search works)', async () => {
  const jp = (await import('../data/symbols-jp.json')).default as SymbolEntry[]
  const left = jp.filter((x) => /^[カガ]イ?[ブプ](シキ|キシ|シ)イ?[ガカ]イシ[ャヤ]|[カガ]イ?[ブプ](シキ|キシ|シ)イ?[ガカ]イシ[ャヤ]$/.test(x.y ?? ''))
  expect(left.map((x) => `${x.c} ${x.y}`)).toEqual([])
  expect(searchSymbols(jp, 'ひがしほーるでぃんぐす')[0].c).toBe('9029')
})

it('small kana match their full-size forms (EDINET writes some yomi with full-size kana)', async () => {
  expect(normalize('きゃっしゅ')).toBe(normalize('キヤツシユ'))
  const jp = (await import('../data/symbols-jp.json')).default as SymbolEntry[]
  expect(searchSymbols(jp, 'にほんかんりゅう')[0].c).toBe('1771') // ヨミ: ニホンカンリユウコウギヨウ
  expect(searchSymbols(jp, 'みつびしゆーえふじぇい')[0].c).toBe('8306') // ヨミ: ミツビシユーエフジエイ…
  expect(searchSymbols(JP, 'とよたじどうしゃ')[0].c).toBe('7203') // 小書きで書かれたヨミも従来どおり
})
