import { tradesToCsv } from './csv'
import { RESULT } from './fixtures'

it('csv has header and one row per trade', () => {
  const lines = tradesToCsv(RESULT.trades as any).trim().split('\n')
  expect(lines[0]).toBe('銘柄,種別,売買,数量,約定日,約定価格,決済日,決済価格,損益')
  expect(lines).toHaveLength(3)
  expect(lines[1]).toBe('7203,,買い,100,2020-01-02,110,2020-01-03,120,1000')
  expect(lines[2]).toBe('7203,,売り,50,2020-01-03,120,,,')
})

it('csv escapes commas and quotes', () => {
  const t = [{ ...RESULT.trades[0], name: 'A,"B"' }]
  expect(tradesToCsv(t as any).split('\n')[1].startsWith('"A,""B"""')).toBe(true)
})
